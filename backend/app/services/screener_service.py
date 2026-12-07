"""
Phase 3 Screener Service.

Architecture:
  - Universe definitions loaded from backend/app/data/universes/*.json (each live-verified).
  - Snapshot job computes per-stock technical + fundamental records via batched yf.download
    and concurrency-capped data_service.get_financial_statements (reusing 24h cache),
    storing results in SQLite `screener_snapshots` + `screener_refresh_runs`.
  - Queries (`POST /api/v1/screener`) ONLY read the cached SQLite snapshot (zero live calls).
  - Strict whitelist filter evaluation: missing values NEVER match silently and are counted.
  - Natural-language screening via Gemini API (strict JSON filter schema only, never stock picks)
    with a deterministic keyword/regex fallback when GEMINI_API_KEY is unset.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import logging
import math
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np
import pandas as pd
import yfinance as yf
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.db.database import AsyncSessionLocal
from backend.app.db.models import ScreenerRefreshRun, ScreenerSnapshot
from backend.app.schemas.fundamental import (
    AnnualFinancialTrend,
    RatioItem,
    ValuationPercentile,
)
from backend.app.schemas.screener import (
    SCREENER_FIELD_SPECS,
    ScreenerFailureItem,
    ScreenerFilter,
    ScreenerNLResponse,
    ScreenerPreset,
    ScreenerQueryRequest,
    ScreenerQueryResponse,
    ScreenerStatusResponse,
    ScreenerStockRow,
    ScreenerUniverseInfo,
)
from backend.app.services.data_service import data_service
from backend.app.services.fundamental_service import FundamentalService
from backend.app.services.indicator_service import IndicatorService
from backend.app.services.market_hours import filter_completed_bars, is_exchange_open
from backend.app.services.trend_service import TrendService

logger = logging.getLogger(__name__)

_UNIVERSES_DIR = Path(__file__).parent.parent / "data" / "universes"
_PRICE_BATCH_SIZE = 25
_FUNDAMENTALS_CONCURRENCY = 5
_FUNDAMENTALS_MAX_RETRIES = 2

SCREENER_DISCLAIMER = (
    "Screener results are computed from a cached historical snapshot sourced via yfinance. "
    "Missing fields are excluded from matching filters rather than estimated. "
    "EDUCATIONAL AND ANALYTICAL TOOL ONLY — NOT INVESTMENT ADVICE OR A RECOMMENDATION TO BUY OR SELL."
)

# ── Transparent Presets ───────────────────────────────────────────────────────

SCREENER_PRESETS: List[ScreenerPreset] = [
    ScreenerPreset(
        id="oversold_quality",
        name="Oversold quality",
        description="Stocks with depressed short-term momentum (RSI < 40) combined with solid fundamental quality and ROE.",
        filters=[
            ScreenerFilter(field="rsi_14", operator="lt", value=40),
            ScreenerFilter(field="fundamental_score", operator="gt", value=55),
            ScreenerFilter(field="roe", operator="gt", value=12),
        ],
    ),
    ScreenerPreset(
        id="breakout_candidates",
        name="Breakout candidates",
        description="Stocks trading within 5% of their 52-week high, above the 50-day SMA, with elevated volume.",
        filters=[
            ScreenerFilter(field="pct_from_52w_high", operator="gt", value=-5),
            ScreenerFilter(field="volume_spike_ratio", operator="gt", value=1.2),
            ScreenerFilter(field="price_vs_sma50_pct", operator="gt", value=0),
        ],
    ),
    ScreenerPreset(
        id="undervalued_bullish",
        name="Undervalued + bullish trend",
        description="Reasonable trailing P/E paired with positive technical signal score and price above the 200-day SMA.",
        filters=[
            ScreenerFilter(field="pe_ratio", operator="between", min_value=1, max_value=25),
            ScreenerFilter(field="signal_score", operator="gt", value=15),
            ScreenerFilter(field="price_vs_sma200_pct", operator="gt", value=0),
        ],
    ),
    ScreenerPreset(
        id="high_dividend",
        name="High dividend",
        description="Dividend yield above 2% with positive, non-extreme trailing P/E.",
        filters=[
            ScreenerFilter(field="dividend_yield", operator="gt", value=2.0),
            ScreenerFilter(field="pe_ratio", operator="between", min_value=1, max_value=35),
        ],
    ),
    ScreenerPreset(
        id="low_debt_compounders",
        name="Low debt compounders",
        description="Low financial leverage (D/E < 0.5x, excluding financial-sector tickers where D/E is N/A), strong ROE, and double-digit revenue growth.",
        filters=[
            ScreenerFilter(field="debt_to_equity", operator="lt", value=0.5),
            ScreenerFilter(field="roe", operator="gt", value=15),
            ScreenerFilter(field="revenue_growth", operator="gt", value=10),
        ],
    ),
]


# ── Universe Loader ───────────────────────────────────────────────────────────

def load_all_universes() -> Dict[str, dict]:
    universes: Dict[str, dict] = {}
    if not _UNIVERSES_DIR.exists():
        return universes
    for path in sorted(_UNIVERSES_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            uid = data.get("id") or path.stem
            universes[uid] = data
        except Exception as exc:
            logger.error("Failed to load universe file %s: %s", path.name, exc)
    return universes


def load_universe(universe_id: str) -> Optional[dict]:
    return load_all_universes().get(universe_id)


# ── Pure Filter Evaluation, Sorting & Pagination ──────────────────────────────

def _matches_single_filter(row_val: Any, flt: ScreenerFilter) -> Optional[bool]:
    """
    Returns:
      - None if row_val is missing (None / NaN) — caller excludes and counts it!
      - True / False otherwise.
    """
    if row_val is None:
        return None
    if isinstance(row_val, float) and not math.isfinite(row_val):
        return None

    spec = SCREENER_FIELD_SPECS[flt.field]
    if spec["type"] == "string":
        s_val = str(row_val).strip().lower()
        target = str(flt.value).strip().lower()
        return s_val == target

    num_val = float(row_val)
    if flt.operator == "gt":
        return num_val > float(flt.value)
    if flt.operator == "lt":
        return num_val < float(flt.value)
    if flt.operator == "eq":
        return abs(num_val - float(flt.value)) < 1e-6
    if flt.operator == "between":
        return float(flt.min_value) <= num_val <= float(flt.max_value)
    return False


def evaluate_filters(
    rows: List[Dict[str, Any]],
    filters: List[ScreenerFilter],
) -> Tuple[List[Dict[str, Any]], int, Dict[str, int]]:
    """
    Applies all filters to snapshot rows.
    Missing values NEVER match a filter silently: if a row has None for ANY
    filtered field, it is excluded and counted in missing_data_excluded_count
    as well as per-field missing_by_field.
    """
    if not filters:
        return list(rows), 0, {}

    matched: List[Dict[str, Any]] = []
    missing_excluded = 0
    missing_by_field: Dict[str, int] = {}

    for row in rows:
        has_missing_for_filter = False
        all_passed = True

        for flt in filters:
            res = _matches_single_filter(row.get(flt.field), flt)
            if res is None:
                has_missing_for_filter = True
                missing_by_field[flt.field] = missing_by_field.get(flt.field, 0) + 1
                all_passed = False
            elif not res:
                all_passed = False

        if has_missing_for_filter:
            missing_excluded += 1
        elif all_passed:
            matched.append(row)

    return matched, missing_excluded, missing_by_field


def sort_and_paginate(
    rows: List[Dict[str, Any]],
    sort_by: str,
    sort_dir: str,
    page: int,
    page_size: int,
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Sorts rows putting None / missing values at the bottom regardless of sort direction,
    then slices the requested 1-indexed page.
    Returns (page_rows, total_pages).
    """
    reverse = sort_dir == "desc"

    present = [r for r in rows if r.get(sort_by) is not None]
    missing = [r for r in rows if r.get(sort_by) is None]

    def _sort_key(r: Dict[str, Any]):
        v = r.get(sort_by)
        if isinstance(v, str):
            return v.lower()
        return float(v)

    present.sort(key=_sort_key, reverse=reverse)
    ordered = present + missing

    total_matched = len(ordered)
    total_pages = max(1, math.ceil(total_matched / page_size)) if total_matched > 0 else 1
    start = (page - 1) * page_size
    end = start + page_size
    return ordered[start:end], total_pages


# ── Technical Metrics Computation from OHLCV DataFrame ────────────────────────

def compute_technical_metrics(
    df: pd.DataFrame,
    cross_lookback_days: int = 20,
) -> Dict[str, Any]:
    """
    Computes price, 1D change, Signal Score, RSI(14), SMA 50/200 distances,
    golden/death cross within the last N trading days, 52W high/low proximity,
    and 20-day volume spike ratio from a daily OHLCV DataFrame.
    """
    clean = df.dropna(subset=["Close"]).copy()
    if len(clean) < 2:
        raise ValueError("Insufficient OHLCV bars (<2) to compute technicals")

    close = clean["Close"].astype(float)
    high = clean["High"].astype(float) if "High" in clean.columns else close
    low = clean["Low"].astype(float) if "Low" in clean.columns else close
    vol = clean["Volume"].astype(float) if "Volume" in clean.columns else pd.Series(dtype=float)

    latest_price = float(close.iloc[-1])
    prev_price = float(close.iloc[-2])
    change_pct_1d = round(((latest_price - prev_price) / prev_price) * 100.0, 2) if prev_price > 0 else None

    # 52-week high/low proximity (using available ~1y bars)
    high_52w = float(high.max())
    low_52w = float(low.min())
    pct_from_52w_high = round(((latest_price - high_52w) / high_52w) * 100.0, 2) if high_52w > 0 else None
    pct_from_52w_low = round(((latest_price - low_52w) / low_52w) * 100.0, 2) if low_52w > 0 else None

    # Volume spike ratio (latest volume vs prior 20 sessions average)
    volume_spike_ratio: Optional[float] = None
    if not vol.empty and len(vol) >= 5:
        latest_vol = float(vol.iloc[-1])
        prior_window = vol.iloc[-21:-1] if len(vol) >= 21 else vol.iloc[:-1]
        avg_vol = float(prior_window.mean()) if not prior_window.empty else 0.0
        if avg_vol > 0 and math.isfinite(latest_vol):
            volume_spike_ratio = round(latest_vol / avg_vol, 2)

    # SMA 50 & SMA 200 distances + Golden/Death cross in last N days
    sma50_series = close.rolling(50).mean()
    sma200_series = close.rolling(200).mean()

    sma50_val = float(sma50_series.iloc[-1]) if len(close) >= 50 and pd.notna(sma50_series.iloc[-1]) else None
    sma200_val = float(sma200_series.iloc[-1]) if len(close) >= 200 and pd.notna(sma200_series.iloc[-1]) else None

    price_vs_sma50_pct = (
        round(((latest_price - sma50_val) / sma50_val) * 100.0, 2)
        if (sma50_val and sma50_val > 0) else None
    )
    price_vs_sma200_pct = (
        round(((latest_price - sma200_val) / sma200_val) * 100.0, 2)
        if (sma200_val and sma200_val > 0) else None
    )

    cross_signal = "none"
    cross_days_ago: Optional[int] = None
    if len(close) >= 201:
        n = len(close)
        lookback_start = max(200, n - cross_lookback_days)
        for idx in range(n - 1, lookback_start - 1, -1):
            s50_now, s200_now = sma50_series.iloc[idx], sma200_series.iloc[idx]
            s50_prev, s200_prev = sma50_series.iloc[idx - 1], sma200_series.iloc[idx - 1]
            if pd.isna(s50_now) or pd.isna(s200_now) or pd.isna(s50_prev) or pd.isna(s200_prev):
                continue
            if s50_prev <= s200_prev and s50_now > s200_now:
                cross_signal = "golden_cross"
                cross_days_ago = (n - 1) - idx
                break
            if s50_prev >= s200_prev and s50_now < s200_now:
                cross_signal = "death_cross"
                cross_days_ago = (n - 1) - idx
                break

    # RSI(14) & Signal Score via IndicatorService + TrendService
    rsi_14: Optional[float] = None
    signal_score: Optional[float] = None
    try:
        if len(clean) >= 35:
            ind_df = clean.copy()
            if "Date" not in ind_df.columns:
                ind_df = ind_df.reset_index()
                first_col = ind_df.columns[0]
                if first_col != "Date":
                    ind_df = ind_df.rename(columns={first_col: "Date"})
                ind_df["Date"] = pd.to_datetime(ind_df["Date"]).dt.strftime("%Y-%m-%d")
            snapshot = IndicatorService.get_summary_snapshot(ind_df)
            rsi_raw = snapshot.get("rsi_14")
            if rsi_raw is not None and math.isfinite(float(rsi_raw)):
                rsi_14 = round(float(rsi_raw), 2)
            patterns = TrendService.detect_candlestick_patterns(ind_df, lookback=10)
            sig = TrendService.calculate_signal_score(ind_df, snapshot, patterns)
            sig_raw = sig.get("score")
            if sig_raw is not None and math.isfinite(float(sig_raw)):
                signal_score = round(float(sig_raw), 1)
    except Exception as exc:
        logger.warning("Screener technical snapshot partial failure: %s", exc)

    return {
        "price": round(latest_price, 2),
        "change_pct_1d": change_pct_1d,
        "signal_score": signal_score,
        "rsi_14": rsi_14,
        "price_vs_sma50_pct": price_vs_sma50_pct,
        "price_vs_sma200_pct": price_vs_sma200_pct,
        "cross_signal": cross_signal,
        "cross_days_ago": cross_days_ago,
        "pct_from_52w_high": pct_from_52w_high,
        "pct_from_52w_low": pct_from_52w_low,
        "volume_spike_ratio": volume_spike_ratio,
    }


def _safe_finite_float(val: Any, mult: float = 1.0, div: float = 1.0, dp: int = 2) -> Optional[float]:
    if val is None:
        return None
    try:
        fv = float(val) * mult / div
        return round(fv, dp) if math.isfinite(fv) else None
    except (TypeError, ValueError):
        return None


def _compute_fundamental_fields_from_raw(
    ticker: str,
    raw: Dict[str, Any],
    price_df: Optional[pd.DataFrame],
) -> Dict[str, Any]:
    """
    Extracts canonical screener fundamental fields AND computes the 4-pillar
    Fundamental Score using the exact same FundamentalService logic without
    making any additional yfinance network calls.
    """
    info = raw.get("info") or {}
    financials = raw.get("financials") or {}
    balance_sheet = raw.get("balance_sheet") or {}
    cashflow = raw.get("cashflow") or {}

    company_name = info.get("shortName") or info.get("longName") or ticker
    sector = info.get("sector")
    industry = info.get("industry") or ""
    is_financial = FundamentalService.is_financial_sector(sector or "", industry)
    currency = info.get("currency") or ("INR" if ticker.upper().endswith((".NS", ".BO")) else "USD")

    pe_ratio = _safe_finite_float(info.get("trailingPE"))
    pb_ratio = _safe_finite_float(info.get("priceToBook"))
    roe = _safe_finite_float(info.get("returnOnEquity"), mult=100.0)
    debt_to_equity = None if is_financial else _safe_finite_float(info.get("debtToEquity"), div=100.0)
    market_cap = _safe_finite_float(info.get("marketCap"), dp=0)
    dividend_yield = FundamentalService.extract_dividend_yield_pct(info)
    revenue_growth = _safe_finite_float(info.get("revenueGrowth"), mult=100.0)
    profit_growth = _safe_finite_float(info.get("earningsGrowth"), mult=100.0)

    # Compute ROCE + ratios dict for FundamentalService.calculate_fundamental_score
    roce_val: Optional[float] = None
    if not is_financial and financials and balance_sheet:
        try:
            ebit_map = FundamentalService._extract_metric_from_statement(financials, ["Operating Income", "EBIT"])
            ta_map = FundamentalService._extract_metric_from_statement(balance_sheet, ["Total Assets"])
            cl_map = FundamentalService._extract_metric_from_statement(
                balance_sheet, ["Current Liabilities", "Total Current Liabilities"]
            )
            dates = sorted([d for d, v in ta_map.items() if v is not None], reverse=True)
            if dates:
                d0 = dates[0]
                ebit = ebit_map.get(d0)
                ta = ta_map.get(d0)
                cl = cl_map.get(d0, 0.0) or 0.0
                cap_emp = (ta - cl) if (ta and ta > cl) else None
                if ebit is not None and cap_emp and cap_emp > 0:
                    roce_val = _safe_finite_float((ebit / cap_emp) * 100.0)
        except Exception:
            roce_val = None

    npm = _safe_finite_float(info.get("profitMargins"), mult=100.0)
    opm = _safe_finite_float(info.get("operatingMargins"), mult=100.0)
    cr = None if is_financial else _safe_finite_float(info.get("currentRatio"))

    ic_val: Optional[float] = None
    if not is_financial and financials:
        try:
            ebit_map = FundamentalService._extract_metric_from_statement(financials, ["Operating Income", "EBIT"])
            int_map = FundamentalService._extract_metric_from_statement(
                financials, ["Interest Expense", "Interest Expense Non Operating"]
            )
            dates = sorted([d for d, v in ebit_map.items() if v is not None], reverse=True)
            if dates:
                d0 = dates[0]
                ebit = ebit_map.get(d0)
                raw_int = int_map.get(d0)
                if ebit is not None and raw_int is not None and abs(float(raw_int)) > 0:
                    ic_val = _safe_finite_float(ebit / abs(float(raw_int)))
        except Exception:
            ic_val = None

    def _ri(key: str, val: Optional[float], applicable: bool = True) -> RatioItem:
        return RatioItem(
            key=key,
            name=key,
            category="screener",
            value=val if applicable else None,
            display_value=str(val) if (applicable and val is not None) else "N/A",
            description="",
            status="available" if (applicable and val is not None) else ("not_applicable" if not applicable else "unavailable"),
            is_applicable=applicable,
        )

    ratios_dict: Dict[str, RatioItem] = {
        "trailing_pe": _ri("trailing_pe", pe_ratio),
        "price_to_book": _ri("price_to_book", pb_ratio),
        "roe": _ri("roe", roe),
        "roce": _ri("roce", roce_val, not is_financial),
        "net_profit_margin": _ri("net_profit_margin", npm),
        "operating_margin": _ri("operating_margin", opm),
        "debt_to_equity": _ri("debt_to_equity", debt_to_equity, not is_financial),
        "current_ratio": _ri("current_ratio", cr, not is_financial),
        "interest_coverage": _ri("interest_coverage", ic_val, not is_financial),
    }

    # Annual trends for growth pillar
    rev_a = FundamentalService._extract_metric_from_statement(financials, ["Total Revenue", "Operating Revenue", "Revenue"])
    ni_a = FundamentalService._extract_metric_from_statement(financials, ["Net Income", "Net Income Common Stockholders"])
    annual_sets = [set(m.keys()) for m in [rev_a, ni_a] if m]
    annual_dates = sorted(list(set().union(*annual_sets)), reverse=True)[:5] if annual_sets else []
    annual_trends = [
        AnnualFinancialTrend(
            year=p[:4] if len(p) >= 4 else p,
            revenue=rev_a.get(p),
            net_income=ni_a.get(p),
        )
        for p in annual_dates
    ]

    # Valuation percentile from batched 1y price series (no extra network call)
    val_caveat = "Approximated from 1-year daily price history and trailing EPS, not point-in-time historical P/E."
    val_pct = ValuationPercentile(current_pe=pe_ratio, caveat=val_caveat)
    trailing_eps = info.get("trailingEps")
    if price_df is not None and not price_df.empty and trailing_eps and trailing_eps > 0 and pe_ratio and pe_ratio > 0:
        try:
            closes = price_df["Close"].dropna().astype(float)
            hist_pes = (closes / float(trailing_eps)).values
            valid_pes = hist_pes[(hist_pes > 0) & (hist_pes < 300)]
            if len(valid_pes) >= 20:
                pct = float((np.sum(valid_pes < pe_ratio) / len(valid_pes)) * 100.0)
                val_pct = ValuationPercentile(
                    percentile=round(pct, 1),
                    current_pe=pe_ratio,
                    min_pe=round(float(np.min(valid_pes)), 2),
                    max_pe=round(float(np.max(valid_pes)), 2),
                    median_pe=round(float(np.median(valid_pes)), 2),
                    data_points=len(valid_pes),
                    caveat=val_caveat,
                )
        except Exception:
            pass

    fundamental_score: Optional[float] = None
    try:
        piotroski = FundamentalService.calculate_piotroski_f_score(
            financials, balance_sheet, cashflow, is_financial
        )
        altman = FundamentalService.calculate_altman_z_score(
            financials, balance_sheet, info, is_financial
        )
        fs = FundamentalService.calculate_fundamental_score(
            ratios=ratios_dict,
            piotroski=piotroski,
            altman=altman,
            val_pct=val_pct,
            annual_trends=annual_trends,
            is_financial=is_financial,
        )
        if fs and fs.total_score is not None and math.isfinite(float(fs.total_score)):
            fundamental_score = round(float(fs.total_score), 1)
    except Exception as exc:
        logger.warning("Screener fundamental_score failed for %s: %s", ticker, exc)

    eq_flag = FundamentalService.assess_earnings_quality(
        info=info,
        financials=financials,
        quarterly_financials=raw.get("quarterly_financials") or {},
    )

    return {
        "company_name": company_name,
        "sector": sector,
        "industry": industry or None,
        "currency": currency,
        "is_financial_sector": is_financial,
        "pe_ratio": pe_ratio,
        "pb_ratio": pb_ratio,
        "roe": roe,
        "debt_to_equity": debt_to_equity,
        "market_cap": market_cap,
        "dividend_yield": dividend_yield,
        "revenue_growth": revenue_growth,
        "profit_growth": profit_growth,
        "fundamental_score": fundamental_score,
        "earnings_quality_warning": eq_flag.has_warning,
        "earnings_quality_note": eq_flag.message or None,
    }


# ── Batched Price Downloader ──────────────────────────────────────────────────

def _download_prices_batch(tickers: List[str]) -> Dict[str, pd.DataFrame]:
    """
    Downloads 1Y daily OHLCV for a batch of tickers in a single yfinance call.
    Returns {ticker: DataFrame(Open, High, Low, Close, Volume)}.
    """
    result: Dict[str, pd.DataFrame] = {}
    if not tickers:
        return result
    try:
        raw = yf.download(
            tickers,
            period="1y",
            interval="1d",
            progress=False,
            auto_adjust=True,
            threads=True,
            multi_level_index=True,
        )
        if raw is None or raw.empty:
            return result

        if isinstance(raw.columns, pd.MultiIndex):
            level0 = set(raw.columns.get_level_values(0))
            level1 = set(raw.columns.get_level_values(1))
            for t in tickers:
                if t in level1:
                    sub = raw.xs(t, axis=1, level=1).dropna(subset=["Close"])
                    if not sub.empty:
                        result[t] = sub
                elif t in level0:
                    sub = raw[t].dropna(subset=["Close"])
                    if not sub.empty:
                        result[t] = sub
        elif len(tickers) == 1:
            sub = raw.dropna(subset=["Close"]) if "Close" in raw.columns else raw.dropna()
            if not sub.empty:
                result[tickers[0]] = sub
    except Exception as exc:
        logger.warning("Screener batch price download failed for %d tickers: %s", len(tickers), exc)
    return result


# ── Screener Service Singleton (DB + Background Job + NL Parser) ──────────────

class ScreenerService:
    def __init__(self) -> None:
        # Active asyncio tasks keyed by universe_id so refreshes don't duplicate
        self._active_tasks: Dict[str, asyncio.Task] = {}

    def _is_stale(self, updated_at: Optional[datetime.datetime]) -> bool:
        if updated_at is None:
            return True
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        age_hours = (now - updated_at).total_seconds() / 3600.0
        return age_hours >= settings.SCREENER_MAX_AGE_HOURS

    def is_refresh_running(self, universe_id: str) -> bool:
        task = self._active_tasks.get(universe_id)
        return task is not None and not task.done()

    async def list_universes_with_meta(self, db: AsyncSession) -> List[ScreenerUniverseInfo]:
        universes = load_all_universes()
        out: List[ScreenerUniverseInfo] = []
        for uid, spec in universes.items():
            stmt = select(
                func.count(ScreenerSnapshot.id),
                func.max(ScreenerSnapshot.updated_at),
            ).where(ScreenerSnapshot.universe_id == uid)
            res = await db.execute(stmt)
            snap_count, max_updated = res.one()
            out.append(
                ScreenerUniverseInfo(
                    id=uid,
                    name=spec.get("name", uid),
                    market=spec.get("market", "US"),
                    description=spec.get("description", ""),
                    count=int(spec.get("count", len(spec.get("tickers", [])))),
                    as_of=spec.get("as_of"),
                    constituent_note=spec.get("constituent_note"),
                    verified_at=spec.get("verified_at", ""),
                    snapshot_count=int(snap_count or 0),
                    snapshot_updated_at=max_updated.strftime("%Y-%m-%dT%H:%M:%SZ") if max_updated else None,
                    snapshot_stale=self._is_stale(max_updated),
                )
            )
        return out

    async def get_status(self, universe_id: str, db: AsyncSession) -> ScreenerStatusResponse:
        spec = load_universe(universe_id)
        if not spec:
            raise ValueError(f"Unknown universe '{universe_id}'")

        run_res = await db.execute(
            select(ScreenerRefreshRun).where(ScreenerRefreshRun.universe_id == universe_id)
        )
        run = run_res.scalar_one_or_none()

        snap_res = await db.execute(
            select(
                func.count(ScreenerSnapshot.id),
                func.max(ScreenerSnapshot.updated_at),
            ).where(ScreenerSnapshot.universe_id == universe_id)
        )
        snap_count, max_updated = snap_res.one()

        if not run:
            return ScreenerStatusResponse(
                universe=universe_id,
                universe_name=spec.get("name", universe_id),
                status="running" if self.is_refresh_running(universe_id) else "idle",
                total_tickers=len(spec.get("tickers", [])),
                snapshot_count=int(snap_count or 0),
                snapshot_updated_at=max_updated.strftime("%Y-%m-%dT%H:%M:%SZ") if max_updated else None,
                snapshot_stale=self._is_stale(max_updated),
            )

        total = run.total_tickers or len(spec.get("tickers", []))
        processed = run.processed_tickers or 0
        progress = round((processed / total) * 100.0, 1) if total > 0 else 0.0

        # If server restarted mid-run and no task is running, don't leave status stuck at "running"
        status_val = run.status
        if status_val == "running" and not self.is_refresh_running(universe_id):
            status_val = "failed"

        return ScreenerStatusResponse(
            universe=universe_id,
            universe_name=spec.get("name", universe_id),
            status=status_val,
            started_at=run.started_at.strftime("%Y-%m-%dT%H:%M:%SZ") if run.started_at else None,
            completed_at=run.completed_at.strftime("%Y-%m-%dT%H:%M:%SZ") if run.completed_at else None,
            total_tickers=total,
            processed_tickers=processed,
            succeeded_tickers=run.succeeded_tickers or 0,
            failed_tickers=run.failed_tickers or 0,
            progress_pct=progress,
            duration_seconds=run.duration_seconds,
            snapshot_count=int(snap_count or 0),
            snapshot_updated_at=max_updated.strftime("%Y-%m-%dT%H:%M:%SZ") if max_updated else None,
            snapshot_stale=self._is_stale(max_updated),
            failures=[ScreenerFailureItem(**f) for f in (run.failures or [])],
        )

    async def start_refresh(self, universe_id: str, db: AsyncSession) -> ScreenerStatusResponse:
        spec = load_universe(universe_id)
        if not spec:
            raise ValueError(f"Unknown universe '{universe_id}'")

        if self.is_refresh_running(universe_id):
            return await self.get_status(universe_id, db)

        tickers = list(spec.get("tickers", []))
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

        run_res = await db.execute(
            select(ScreenerRefreshRun).where(ScreenerRefreshRun.universe_id == universe_id)
        )
        run = run_res.scalar_one_or_none()
        if run is None:
            run = ScreenerRefreshRun(
                universe_id=universe_id,
                status="running",
                started_at=now,
                completed_at=None,
                total_tickers=len(tickers),
                processed_tickers=0,
                succeeded_tickers=0,
                failed_tickers=0,
                failures=[],
                duration_seconds=None,
            )
            db.add(run)
        else:
            run.status = "running"
            run.started_at = now
            run.completed_at = None
            run.total_tickers = len(tickers)
            run.processed_tickers = 0
            run.succeeded_tickers = 0
            run.failed_tickers = 0
            run.failures = []
            run.duration_seconds = None
        await db.commit()

        task = asyncio.create_task(self._run_refresh_job(universe_id))
        self._active_tasks[universe_id] = task
        return await self.get_status(universe_id, db)

    async def _fetch_fundamentals_with_retry(
        self,
        ticker: str,
        sem: asyncio.Semaphore,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        async with sem:
            last_err = ""
            for attempt in range(_FUNDAMENTALS_MAX_RETRIES + 1):
                try:
                    raw = await data_service.get_financial_statements(ticker)
                    if raw and isinstance(raw.get("info"), dict) and raw["info"]:
                        return raw, None
                    last_err = "Empty fundamentals info returned by yfinance"
                except Exception as exc:
                    last_err = str(exc)
                if attempt < _FUNDAMENTALS_MAX_RETRIES:
                    await asyncio.sleep(0.5 * (attempt + 1))
            return None, last_err or "Fundamentals fetch failed"

    async def run_refresh_sync(
        self,
        universe_id: str,
        session_factory=AsyncSessionLocal,
    ) -> ScreenerStatusResponse:
        """
        Executes a full snapshot refresh for *universe_id*.
        Isolated per-ticker error handling guarantees one failed ticker never fails the job.
        """
        spec = load_universe(universe_id)
        if not spec:
            raise ValueError(f"Unknown universe '{universe_id}'")

        tickers: List[str] = list(spec.get("tickers", []))
        market = spec.get("market", "US")
        t0 = time.monotonic()
        started_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

        # Ensure ScreenerRefreshRun row exists and is marked running
        async with session_factory() as db:
            run_res = await db.execute(
                select(ScreenerRefreshRun).where(ScreenerRefreshRun.universe_id == universe_id)
            )
            run = run_res.scalar_one_or_none()
            if run is None:
                run = ScreenerRefreshRun(
                    universe_id=universe_id,
                    status="running",
                    started_at=started_at,
                    total_tickers=len(tickers),
                    processed_tickers=0,
                    succeeded_tickers=0,
                    failed_tickers=0,
                    failures=[],
                )
                db.add(run)
            else:
                run.status = "running"
                run.started_at = started_at
                run.completed_at = None
                run.total_tickers = len(tickers)
                run.processed_tickers = 0
                run.succeeded_tickers = 0
                run.failed_tickers = 0
                run.failures = []
                run.duration_seconds = None
            await db.commit()

        # 1. Batched OHLCV download for all tickers
        loop = asyncio.get_event_loop()
        price_dfs: Dict[str, pd.DataFrame] = {}
        for i in range(0, len(tickers), _PRICE_BATCH_SIZE):
            batch = tickers[i : i + _PRICE_BATCH_SIZE]
            batch_res = await loop.run_in_executor(None, _download_prices_batch, batch)
            price_dfs.update(batch_res)

        # 2. Fetch fundamentals concurrently with cap + retries, compute per-ticker row
        sem = asyncio.Semaphore(_FUNDAMENTALS_CONCURRENCY)
        failures: List[Dict[str, str]] = []
        rows_to_store: List[Dict[str, Any]] = []
        processed = 0
        succeeded = 0

        async def _process_one(ticker: str) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, str]]]:
            df = price_dfs.get(ticker)
            if df is None or len(df) < 2:
                return None, {"ticker": ticker, "reason": "No price history returned by yfinance"}

            try:
                completed_df, was_provisional = filter_completed_bars(df, ticker)
                if completed_df is None or len(completed_df) < 2:
                    completed_df = df
                tech = compute_technical_metrics(
                    completed_df, cross_lookback_days=settings.SCREENER_CROSS_LOOKBACK_DAYS
                )
                live_tech = (
                    compute_technical_metrics(df, cross_lookback_days=settings.SCREENER_CROSS_LOOKBACK_DAYS)
                    if was_provisional
                    else tech
                )
                # Keep latest price/1D%/52W/volume on live bar, while Signal Score / RSI / SMAs use completed bars
                tech["price"] = live_tech.get("price")
                tech["change_pct_1d"] = live_tech.get("change_pct_1d")
                tech["pct_from_52w_high"] = live_tech.get("pct_from_52w_high")
                tech["pct_from_52w_low"] = live_tech.get("pct_from_52w_low")
                tech["volume_spike_ratio"] = live_tech.get("volume_spike_ratio")
                tech["score_basis"] = "completed"
                tech["live_signal_score"] = live_tech.get("signal_score") if was_provisional else None
            except Exception as exc:
                return None, {"ticker": ticker, "reason": f"Technical calculation failed: {exc}"}

            raw_fund, fund_err = await self._fetch_fundamentals_with_retry(ticker, sem)
            if raw_fund is not None:
                fund = _compute_fundamental_fields_from_raw(ticker, raw_fund, df)
            else:
                # Keep price/technical row even if fundamentals transiently failed, and record reason
                failures.append({"ticker": ticker, "reason": f"Fundamentals unavailable (price/technicals stored): {fund_err}"})
                fund = {
                    "company_name": ticker,
                    "sector": None,
                    "industry": None,
                    "currency": "INR" if ticker.upper().endswith((".NS", ".BO")) else "USD",
                    "is_financial_sector": False,
                    "pe_ratio": None,
                    "pb_ratio": None,
                    "roe": None,
                    "debt_to_equity": None,
                    "market_cap": None,
                    "dividend_yield": None,
                    "revenue_growth": None,
                    "profit_growth": None,
                    "fundamental_score": None,
                }

            now_dt = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
            row_dict = {
                "universe_id": universe_id,
                "ticker": ticker,
                "market": market,
                **fund,
                **tech,
                "updated_at": now_dt,
            }
            return row_dict, None

        # Run in chunks of 10 so progress updates smoothly in SQLite
        for i in range(0, len(tickers), 10):
            chunk = tickers[i : i + 10]
            results = await asyncio.gather(*[_process_one(t) for t in chunk], return_exceptions=True)
            for idx, item in enumerate(results):
                processed += 1
                if isinstance(item, Exception):
                    failures.append({"ticker": chunk[idx], "reason": f"Unexpected error: {item}"})
                else:
                    row_dict, fail_item = item
                    if fail_item is not None:
                        failures.append(fail_item)
                    elif row_dict is not None:
                        rows_to_store.append(row_dict)
                        succeeded += 1

            async with session_factory() as db:
                run_res = await db.execute(
                    select(ScreenerRefreshRun).where(ScreenerRefreshRun.universe_id == universe_id)
                )
                run = run_res.scalar_one_or_none()
                if run:
                    run.processed_tickers = processed
                    run.succeeded_tickers = succeeded
                    run.failed_tickers = len(failures)
                    run.failures = failures
                    await db.commit()

        # 3. Persist snapshot rows cleanly (replace universe snapshot atomically)
        completed_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        duration = round(time.monotonic() - t0, 2)

        async with session_factory() as db:
            await db.execute(
                delete(ScreenerSnapshot).where(ScreenerSnapshot.universe_id == universe_id)
            )
            for r in rows_to_store:
                db.add(ScreenerSnapshot(**r))

            run_res = await db.execute(
                select(ScreenerRefreshRun).where(ScreenerRefreshRun.universe_id == universe_id)
            )
            run = run_res.scalar_one_or_none()
            if run:
                run.status = "completed"
                run.completed_at = completed_at
                run.processed_tickers = processed
                run.succeeded_tickers = succeeded
                run.failed_tickers = len(failures)
                run.failures = failures
                run.duration_seconds = duration
            await db.commit()
            return await self.get_status(universe_id, db)

    async def _run_refresh_job(self, universe_id: str) -> None:
        try:
            await self.run_refresh_sync(universe_id)
        except Exception as exc:
            logger.error("Screener refresh job failed for %s: %s", universe_id, exc, exc_info=True)
            async with AsyncSessionLocal() as db:
                run_res = await db.execute(
                    select(ScreenerRefreshRun).where(ScreenerRefreshRun.universe_id == universe_id)
                )
                run = run_res.scalar_one_or_none()
                if run:
                    run.status = "failed"
                    run.completed_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
                    run.failures = list(run.failures or []) + [{"ticker": "*", "reason": str(exc)}]
                    await db.commit()

    # ── Screener Snapshot Query (Zero Live Network Calls) ─────────────────────

    async def query_screener(
        self,
        req: ScreenerQueryRequest,
        db: AsyncSession,
        auto_refresh_if_stale: bool = True,
    ) -> ScreenerQueryResponse:
        spec = load_universe(req.universe)
        if not spec:
            raise ValueError(f"Unknown universe '{req.universe}'")

        stmt = select(ScreenerSnapshot).where(ScreenerSnapshot.universe_id == req.universe)
        result = await db.execute(stmt)
        orm_rows = result.scalars().all()

        max_updated: Optional[datetime.datetime] = (
            max((r.updated_at for r in orm_rows if r.updated_at is not None), default=None)
            if orm_rows else None
        )
        is_stale = self._is_stale(max_updated)

        # Auto-refresh in background if snapshot is missing or older than configured age
        if auto_refresh_if_stale and is_stale and not self.is_refresh_running(req.universe):
            try:
                await self.start_refresh(req.universe, db)
            except Exception as exc:
                logger.warning("Auto-refresh trigger failed for %s: %s", req.universe, exc)

        row_dicts: List[Dict[str, Any]] = [
            {
                "ticker": r.ticker,
                "company_name": r.company_name or r.ticker,
                "sector": r.sector,
                "industry": r.industry,
                "market": r.market,
                "currency": r.currency,
                "is_financial_sector": bool(r.is_financial_sector),
                "price": r.price,
                "change_pct_1d": r.change_pct_1d,
                "signal_score": r.signal_score,
                "live_signal_score": getattr(r, "live_signal_score", None),
                "score_basis": getattr(r, "score_basis", "completed") or "completed",
                "rsi_14": r.rsi_14,
                "price_vs_sma50_pct": r.price_vs_sma50_pct,
                "price_vs_sma200_pct": r.price_vs_sma200_pct,
                "cross_signal": r.cross_signal,
                "cross_days_ago": r.cross_days_ago,
                "pct_from_52w_high": r.pct_from_52w_high,
                "pct_from_52w_low": r.pct_from_52w_low,
                "volume_spike_ratio": r.volume_spike_ratio,
                "pe_ratio": r.pe_ratio,
                "pb_ratio": r.pb_ratio,
                "roe": r.roe,
                "debt_to_equity": r.debt_to_equity,
                "market_cap": r.market_cap,
                "dividend_yield": r.dividend_yield,
                "revenue_growth": r.revenue_growth,
                "profit_growth": r.profit_growth,
                "fundamental_score": r.fundamental_score,
                "earnings_quality_warning": bool(getattr(r, "earnings_quality_warning", False)),
                "earnings_quality_note": getattr(r, "earnings_quality_note", None),
                "is_provisional": bool(getattr(r, "live_signal_score", None) is not None or (is_exchange_open(r.ticker, now_utc=r.updated_at)[0] if r.updated_at else False)),
                "as_of": r.updated_at.strftime("%Y-%m-%dT%H:%M:%SZ") if r.updated_at else None,
                "updated_at": r.updated_at.strftime("%Y-%m-%dT%H:%M:%SZ") if r.updated_at else "",
            }
            for r in orm_rows
        ]

        matched, missing_excluded, missing_by_field = evaluate_filters(row_dicts, req.filters)
        page_rows, total_pages = sort_and_paginate(
            matched, req.sort_by, req.sort_dir, req.page, req.page_size
        )

        return ScreenerQueryResponse(
            universe=req.universe,
            universe_name=spec.get("name", req.universe),
            universe_size=int(spec.get("count", len(spec.get("tickers", [])))),
            as_of=spec.get("as_of"),
            constituent_note=spec.get("constituent_note"),
            snapshot_updated_at=max_updated.strftime("%Y-%m-%dT%H:%M:%SZ") if max_updated else None,
            snapshot_stale=is_stale,
            score_basis="completed",
            refresh_in_progress=self.is_refresh_running(req.universe),
            total_scanned=len(row_dicts),
            total_matched=len(matched),
            missing_data_excluded_count=missing_excluded,
            missing_by_field=missing_by_field,
            page=req.page,
            page_size=req.page_size,
            total_pages=total_pages,
            applied_filters=req.filters,
            items=[ScreenerStockRow(**r) for r in page_rows],
            disclaimer=SCREENER_DISCLAIMER,
        )

    # ── Natural-Language Query Parser (Gemini + Deterministic Fallback) ───────

    @staticmethod
    def deterministic_nl_parse(query: str) -> Tuple[List[ScreenerFilter], List[str]]:
        """
        Deterministic keyword + numeric regex parser used when GEMINI_API_KEY
        is not configured (or if Gemini fails).
        Returns (validated_filters, notes/unrecognized_warnings).
        """
        q = query.strip().lower()
        filters: List[ScreenerFilter] = []
        used_fields: set = set()

        def _add(flt: ScreenerFilter) -> None:
            key = (flt.field, flt.operator)
            if key not in used_fields:
                filters.append(flt)
                used_fields.add(key)

        # 1. Explicit numeric patterns (highest priority)
        # e.g. "pe between 10 and 25", "rsi between 20 and 40"
        between_aliases = {
            r"p/?e(?:\s+ratio)?": "pe_ratio",
            r"p/?b(?:\s+ratio)?": "pb_ratio",
            r"rsi(?:\s*14)?": "rsi_14",
            r"roe": "roe",
            r"d/?e|debt(?:\s*to\s*equity)?": "debt_to_equity",
            r"dividend(?:\s+yield)?": "dividend_yield",
            r"signal\s*score": "signal_score",
            r"fundamental\s*score": "fundamental_score",
            r"revenue\s*growth": "revenue_growth",
            r"profit\s*growth|earnings\s*growth": "profit_growth",
        }
        for pat, field in between_aliases.items():
            m = re.search(
                rf"(?:{pat})\s+between\s+(-?\d+(?:\.\d+)?)\s+(?:and|to|-)\s+(-?\d+(?:\.\d+)?)",
                q,
            )
            if m:
                lo, hi = float(m.group(1)), float(m.group(2))
                if lo > hi:
                    lo, hi = hi, lo
                _add(ScreenerFilter(field=field, operator="between", min_value=lo, max_value=hi))

            m_lt = re.search(
                rf"(?:{pat})\s*(?:<|<=|below|under|less\s+than)\s*(-?\d+(?:\.\d+)?)%?",
                q,
            )
            if m_lt:
                _add(ScreenerFilter(field=field, operator="lt", value=float(m_lt.group(1))))

            m_gt = re.search(
                rf"(?:{pat})\s*(?:>|>=|above|over|greater\s+than|more\s+than)\s*(-?\d+(?:\.\d+)?)%?",
                q,
            )
            if m_gt:
                _add(ScreenerFilter(field=field, operator="gt", value=float(m_gt.group(1))))

        # 2. Common qualitative phrases
        if "oversold" in q and ("rsi_14", "lt") not in used_fields:
            _add(ScreenerFilter(field="rsi_14", operator="lt", value=35))
        if "overbought" in q and ("rsi_14", "gt") not in used_fields:
            _add(ScreenerFilter(field="rsi_14", operator="gt", value=70))

        if any(p in q for p in ("debt free", "debt-free", "zero debt")) and ("debt_to_equity", "lt") not in used_fields:
            _add(ScreenerFilter(field="debt_to_equity", operator="lt", value=0.1))
        elif any(p in q for p in ("low debt", "low leverage", "conservative debt")) and ("debt_to_equity", "lt") not in used_fields:
            _add(ScreenerFilter(field="debt_to_equity", operator="lt", value=0.5))

        if any(p in q for p in ("high roe", "strong roe")) and ("roe", "gt") not in used_fields:
            _add(ScreenerFilter(field="roe", operator="gt", value=15))

        if any(p in q for p in ("low pe", "low p/e", "undervalued", "cheap", "value stock")) and not any(
            f.field == "pe_ratio" for f in filters
        ):
            _add(ScreenerFilter(field="pe_ratio", operator="between", min_value=1, max_value=22))

        if any(p in q for p in ("high dividend", "dividend stock", "income stock", "good dividend")) and ("dividend_yield", "gt") not in used_fields:
            _add(ScreenerFilter(field="dividend_yield", operator="gt", value=2.0))

        if "golden cross" in q:
            _add(ScreenerFilter(field="cross_signal", operator="eq", value="golden_cross"))
        elif "death cross" in q:
            _add(ScreenerFilter(field="cross_signal", operator="eq", value="death_cross"))

        if any(p in q for p in ("breakout", "52 week high", "52-week high", "52w high", "near high")):
            if ("pct_from_52w_high", "gt") not in used_fields:
                _add(ScreenerFilter(field="pct_from_52w_high", operator="gt", value=-5))
            if "breakout" in q and ("volume_spike_ratio", "gt") not in used_fields:
                _add(ScreenerFilter(field="volume_spike_ratio", operator="gt", value=1.2))

        if any(p in q for p in ("volume spike", "high volume", "unusual volume")) and ("volume_spike_ratio", "gt") not in used_fields:
            _add(ScreenerFilter(field="volume_spike_ratio", operator="gt", value=1.5))

        if any(p in q for p in ("bullish", "uptrend", "momentum")) and ("signal_score", "gt") not in used_fields:
            _add(ScreenerFilter(field="signal_score", operator="gt", value=15))
        elif any(p in q for p in ("bearish", "downtrend")) and ("signal_score", "lt") not in used_fields:
            _add(ScreenerFilter(field="signal_score", operator="lt", value=-15))

        if any(p in q for p in ("high growth", "fast growing", "compounder")) and ("revenue_growth", "gt") not in used_fields:
            _add(ScreenerFilter(field="revenue_growth", operator="gt", value=12))

        if any(p in q for p in ("high quality", "quality stock", "strong fundamentals")) and ("fundamental_score", "gt") not in used_fields:
            _add(ScreenerFilter(field="fundamental_score", operator="gt", value=60))

        if any(p in q for p in ("above 200", "above sma 200", "above sma200")):
            _add(ScreenerFilter(field="price_vs_sma200_pct", operator="gt", value=0))
        elif any(p in q for p in ("below 200", "below sma 200", "below sma200")):
            _add(ScreenerFilter(field="price_vs_sma200_pct", operator="lt", value=0))

        if any(p in q for p in ("above 50", "above sma 50", "above sma50")):
            _add(ScreenerFilter(field="price_vs_sma50_pct", operator="gt", value=0))
        elif any(p in q for p in ("below 50", "below sma 50", "below sma50")):
            _add(ScreenerFilter(field="price_vs_sma50_pct", operator="lt", value=0))

        # Sector keywords
        sector_keywords = {
            "technology": "Technology",
            "tech ": "Technology",
            "it sector": "Technology",
            "financial": "Financial Services",
            "bank": "Financial Services",
            "healthcare": "Healthcare",
            "pharma": "Healthcare",
            "energy": "Energy",
            "fmcg": "Consumer Defensive",
            "consumer defensive": "Consumer Defensive",
            "auto": "Consumer Cyclical",
            "industrial": "Industrials",
            "real estate": "Real Estate",
            "utilities": "Utilities",
            "telecom": "Communication Services",
        }
        padded = f" {q} "
        for kw, sec in sector_keywords.items():
            if kw in padded:
                _add(ScreenerFilter(field="sector", operator="eq", value=sec))
                break

        rejected: List[str] = []
        if not filters:
            rejected.append(
                "No supported filter phrases recognized. Try phrases like 'low debt, high ROE, PE under 20', 'oversold quality', or 'high dividend'."
            )
        return filters, rejected

    async def parse_nl_query(self, query: str) -> ScreenerNLResponse:
        """
        Converts a natural-language screening prompt into validated ScreenerFilter JSON.
        Uses Gemini when GEMINI_API_KEY is set; otherwise falls back to deterministic parser.
        NEVER outputs stock picks — only strictly whitelisted filter specs.
        """
        if settings.GEMINI_API_KEY:
            try:
                gemini_filters, rejected = await self._call_gemini_filter_parser(query)
                return ScreenerNLResponse(
                    query=query,
                    filters=gemini_filters,
                    parser_mode="gemini",
                    parser_note=(
                        "Parsed via Gemini into whitelisted screener filters. "
                        "Review and edit the filters below before running the screen."
                    ),
                    rejected_clauses=rejected,
                )
            except Exception as exc:
                logger.warning("Gemini NL screener parser failed, using deterministic fallback: %s", exc)

        filters, rejected = self.deterministic_nl_parse(query)
        return ScreenerNLResponse(
            query=query,
            filters=filters,
            parser_mode="fallback",
            parser_note=(
                "Deterministic keyword parser fallback was used (no GEMINI_API_KEY configured). "
                "Review and adjust the parsed filters below before running."
            ),
            rejected_clauses=rejected,
        )

    async def _call_gemini_filter_parser(self, query: str) -> Tuple[List[ScreenerFilter], List[str]]:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-1.5-flash:generateContent?key={settings.GEMINI_API_KEY}"
        )
        allowed_fields_desc = json.dumps(
            {k: {"type": v["type"], "unit": v["unit"], "operators": v["allowed_operators"], "options": v.get("options")}
             for k, v in SCREENER_FIELD_SPECS.items()},
            indent=2,
        )
        prompt = (
            "You convert natural-language stock screening queries into JSON filter objects ONLY.\n"
            "STRICT RULES:\n"
            "1. Output ONLY JSON with shape: {\"filters\": [{\"field\": \"...\", \"operator\": \"gt|lt|between|eq\", \"value\": ..., \"min_value\": ..., \"max_value\": ...}]}\n"
            "2. NEVER recommend, name, or pick any stocks or tickers.\n"
            "3. ONLY use fields and operators from this whitelist:\n"
            f"{allowed_fields_desc}\n"
            "4. For 'between', set min_value and max_value and omit value. For gt/lt/eq, set value.\n"
            f"USER QUERY: {query}\n"
        )
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"response_mime_type": "application/json", "temperature": 0.0},
                },
            )
            resp.raise_for_status()
            payload = resp.json()
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text)

        raw_filters = parsed.get("filters", []) if isinstance(parsed, dict) else []
        validated: List[ScreenerFilter] = []
        rejected: List[str] = []
        for item in raw_filters:
            if not isinstance(item, dict):
                rejected.append(f"Invalid non-object filter item: {item!r}")
                continue
            try:
                validated.append(ScreenerFilter(**item))
            except Exception as exc:
                rejected.append(f"Rejected filter {item.get('field', '?')}: {exc}")
        return validated, rejected


screener_service = ScreenerService()
