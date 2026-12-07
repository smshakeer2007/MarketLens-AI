"""
Relative-strength service.

Computes a normalised relative-strength (RS) series for a stock vs:
  - its benchmark  (SPY for US, ^NSEI for Indian tickers)
  - its sector index (from sector_indices.json), if one maps to its sector

RS is rebased to 100 at the start of the period.
RS_t = (stock_close_t / stock_close_0) / (bench_close_t / bench_close_0) * 100

A short textual summary is derived *only* from the computed numbers:
 - 3-month RS change relative to 100 → "outperforming" / "underperforming" / "in line with"
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yfinance as yf
import pandas as pd

logger = logging.getLogger(__name__)

_SECTOR_INDEX_PATH = Path(__file__).parent.parent / "data" / "sector_indices.json"


def _load_sector_maps() -> Tuple[Dict[str, str], Dict[str, str]]:
    """Returns ({sector -> india_ticker}, {sector -> us_ticker}) from sector_indices.json."""
    india_map: Dict[str, str] = {}
    us_map: Dict[str, str] = {}
    try:
        with open(_SECTOR_INDEX_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        for entry in data.get("india", []):
            sector = entry.get("sector", "")
            if sector and sector not in india_map:
                india_map[sector] = entry["ticker"]
        for entry in data.get("us", []):
            sector = entry.get("sector", "")
            if sector and sector not in us_map:
                us_map[sector] = entry["ticker"]
    except Exception as exc:
        logger.error("RS service: could not load sector_indices.json: %s", exc)
    return india_map, us_map


_SECTOR_TO_INDEX_INDIA, _SECTOR_TO_INDEX_US = _load_sector_maps()

_INDIAN_SUFFIXES = (".NS", ".BO")
_US_BENCHMARK = "SPY"
_INDIA_BENCHMARK = "^NSEI"


def _get_benchmark(ticker: str) -> str:
    t = ticker.upper()
    if t.endswith(_INDIAN_SUFFIXES) or t in ("^NSEI", "^BSESN"):
        return _INDIA_BENCHMARK
    return _US_BENCHMARK


def _fetch_aligned_closes(
    tickers: List[str], period: str
) -> Dict[str, pd.Series]:
    """
    Downloads daily closes for all tickers in one call and aligns on dates.
    Missing tickers / dates are forward-filled then dropped if still NaN.
    """
    try:
        raw = yf.download(
            tickers,
            period=period,
            interval="1d",
            progress=False,
            auto_adjust=True,
            multi_level_index=True,
        )
        if raw is None or raw.empty:
            return {}

        # Extract Close prices uniformly whether MultiIndex or flat DataFrame
        if isinstance(raw.columns, pd.MultiIndex):
            closes = raw["Close"]
            if isinstance(closes, pd.Series):
                closes = closes.to_frame(name=tickers[0])
        elif len(tickers) == 1:
            col = "Close" if "Close" in raw.columns else raw.columns[0]
            return {tickers[0]: raw[col].dropna()}
        else:
            closes = raw

        result = {}
        for t in tickers:
            if t in closes.columns:
                s = closes[t].dropna()
                if not s.empty:
                    result[t] = s
        return result
    except Exception as exc:
        logger.warning("RS fetch failed for %s: %s", tickers, exc)
        return {}


def _build_rs_series(
    stock_closes: pd.Series, bench_closes: pd.Series
) -> Tuple[List[dict], float]:
    """
    Aligns the two series on the intersection of dates, rebase both to
    their own day-0 value, then compute ratio * 100.

    Returns (points_list, latest_rs_value).
    """
    idx = stock_closes.index.intersection(bench_closes.index)
    if len(idx) < 2:
        return [], 100.0

    s = stock_closes.loc[idx]
    b = bench_closes.loc[idx]
    s0, b0 = float(s.iloc[0]), float(b.iloc[0])
    if s0 == 0 or b0 == 0:
        return [], 100.0

    rs = (s / s0) / (b / b0) * 100.0
    points = [
        {"date": str(d.date()), "rs": round(float(v), 4)}
        for d, v in zip(rs.index, rs.values)
        if not pd.isna(v)
    ]
    latest = points[-1]["rs"] if points else 100.0
    return points, latest


def _grounded_summary(rs_3m_points: List[dict], ticker: str, bench: str) -> str:
    """
    Derives a short plain-text summary from the 3-month RS series.
    Uses only computed numbers — no fabrication.
    """
    if len(rs_3m_points) < 2:
        return "Insufficient data to compute a 3-month relative-strength summary."

    start_val = rs_3m_points[0]["rs"]
    end_val = rs_3m_points[-1]["rs"]
    change = end_val - start_val

    if abs(change) <= 2.0:
        direction = "in line with"
    elif change > 0:
        direction = "outperforming"
    else:
        direction = "underperforming"

    return (
        f"Over the past 3 months, {ticker} has been {direction} {bench} on a "
        f"price-relative basis (RS moved from {start_val:.1f} to {end_val:.1f}, "
        f"a change of {change:+.1f} points rebased to 100). "
        f"Relative strength above 100 indicates the stock has gained more (or lost less) "
        f"than the benchmark over the measurement window."
    )


def _compute_rs_for_ticker(
    ticker: str,
    sector: Optional[str],
    period: str = "1y",
) -> dict:
    """
    Blocking computation. Fetches stock + benchmark (+ optional sector index)
    and returns the RS payload.
    """
    bench = _get_benchmark(ticker)
    is_indian = ticker.upper().endswith(_INDIAN_SUFFIXES) or ticker.upper() in ("^NSEI", "^BSESN")
    sector_map = _SECTOR_TO_INDEX_INDIA if is_indian else _SECTOR_TO_INDEX_US
    sector_idx: Optional[str] = sector_map.get(sector) if sector else None

    # Collect all tickers to fetch in one round-trip
    to_fetch = list({ticker, bench, *([] if sector_idx is None else [sector_idx])})

    closes = _fetch_aligned_closes(to_fetch, period)

    if ticker not in closes or bench not in closes:
        return {
            "ticker": ticker,
            "benchmark": bench,
            "sector_index": sector_idx,
            "period": period,
            "rs_vs_benchmark": [],
            "rs_vs_sector": [],
            "latest_rs_vs_benchmark": None,
            "latest_rs_vs_sector": None,
            "summary": "Price data unavailable for the requested ticker or benchmark.",
            "last_refreshed": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    rs_bench, latest_bench = _build_rs_series(closes[ticker], closes[bench])

    rs_sector: List[dict] = []
    latest_sector: Optional[float] = None
    if sector_idx and sector_idx in closes:
        rs_sector, latest_sector = _build_rs_series(closes[ticker], closes[sector_idx])

    # Build 3-month sub-series for the summary (last ~63 trading days)
    bench_3m = rs_bench[-63:] if len(rs_bench) >= 63 else rs_bench
    summary = _grounded_summary(bench_3m, ticker, bench)

    return {
        "ticker": ticker,
        "benchmark": bench,
        "sector_index": sector_idx,
        "period": period,
        "rs_vs_benchmark": rs_bench,
        "rs_vs_sector": rs_sector,
        "latest_rs_vs_benchmark": round(latest_bench, 2) if rs_bench else None,
        "latest_rs_vs_sector": round(latest_sector, 2) if latest_sector is not None else None,
        "summary": summary,
        "last_refreshed": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


async def get_relative_strength(
    ticker: str,
    sector: Optional[str] = None,
    period: str = "1y",
) -> dict:
    """Async wrapper around the blocking computation."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None, _compute_rs_for_ticker, ticker, sector, period
    )
