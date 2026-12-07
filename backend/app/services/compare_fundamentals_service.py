"""
Fundamentals comparison service.

Fetches financial statement data for multiple tickers concurrently
(bounded at 5 concurrent requests) and assembles a comparison table row
per ticker.  Reuses the same data_service 24-hour cache, so repeated calls
to the fundamentals endpoint and the compare endpoint are free.

Does NOT re-run the full Piotroski / Altman pipeline for every peer –
those are expensive.  For the comparison table we extract the lightweight
"info" fields that yfinance provides instantly from the in-memory cache.
"""
from __future__ import annotations

import asyncio
import logging
import math
from datetime import datetime, timezone
from typing import List, Optional

from backend.app.schemas.phase2 import (
    FundamentalsCompareResponse,
    FundamentalCompRow,
    FundamentalCompCell,
)
from backend.app.services.fundamental_service import FundamentalService
from backend.app.services.data_service import data_service

logger = logging.getLogger(__name__)

# Limit concurrent yfinance network calls
_SEM = asyncio.Semaphore(5)


# ── Cell constructors ─────────────────────────────────────────────────────────

def _fmt_pct(v: Optional[float], dp: int = 2) -> str:
    return f"{v:.{dp}f}%" if v is not None else "N/A"

def _fmt_x(v: Optional[float], dp: int = 2) -> str:
    return f"{v:.{dp}f}x" if v is not None else "N/A"

def _cell(value: Optional[float], display: str, status: str = "available", note: str = "") -> FundamentalCompCell:
    if value is None:
        return FundamentalCompCell(value=None, display="N/A", status="unavailable", note=note or "Not available")
    return FundamentalCompCell(value=value, display=display, status=status, note=note)

def _na_cell(note: str = "Not available from current data source") -> FundamentalCompCell:
    return FundamentalCompCell(value=None, display="N/A", status="unavailable", note=note)

def _na_financial(metric: str) -> FundamentalCompCell:
    return FundamentalCompCell(
        value=None, display="N/A", status="not_applicable",
        note=f"Not applicable (financial sector): {metric}",
    )


# ── Row builder ───────────────────────────────────────────────────────────────

async def _fetch_one_row(ticker: str) -> FundamentalCompRow:
    async with _SEM:
        try:
            raw = await data_service.get_financial_statements(ticker)
        except Exception as exc:
            logger.warning("compare_fundamentals: failed for %s: %s", ticker, exc)
            return FundamentalCompRow(
                ticker=ticker,
                company_name=ticker,
                last_refreshed=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )

    info = raw.get("info", {})
    company_name = info.get("longName") or info.get("shortName") or ticker
    sector: Optional[str] = info.get("sector")
    industry: str = info.get("industry", "")
    is_financial = FundamentalService.is_financial_sector(sector or "", industry)

    def _pct_field(key: str) -> Optional[float]:
        v = info.get(key)
        if v is None:
            return None
        try:
            fv = float(v)
            return round(fv * 100, 2) if math.isfinite(fv) else None
        except (TypeError, ValueError):
            return None

    def _float_field(key: str, divisor: float = 1.0) -> Optional[float]:
        v = info.get(key)
        if v is None:
            return None
        try:
            fv = float(v) / divisor
            return round(fv, 2) if math.isfinite(fv) else None
        except (TypeError, ValueError):
            return None

    tpe = _float_field("trailingPE")
    fpe = _float_field("forwardPE")
    pb  = _float_field("priceToBook")
    ev_ebitda = _float_field("enterpriseToEbitda")

    roe = _pct_field("returnOnEquity")
    npm = _pct_field("profitMargins")
    gpm = _pct_field("grossMargins")
    rev_growth = _pct_field("revenueGrowth")
    eps_growth = _pct_field("earningsGrowth")

    # yfinance reports debtToEquity as a percentage (e.g. 152.4 -> 1.52x)
    de  = _float_field("debtToEquity", divisor=100.0)
    cr  = _float_field("currentRatio")

    # Statements for Piotroski & ROCE
    financials   = raw.get("financials", {})
    balance_sheet = raw.get("balance_sheet", {})
    cashflow     = raw.get("cashflow", {})

    # ROCE = EBIT / (Total Assets - Current Liabilities) for non-financial firms
    roce_val: Optional[float] = None
    if not is_financial and financials and balance_sheet:
        try:
            ebit_map = FundamentalService._extract_metric_from_statement(
                financials, ["Operating Income", "EBIT"]
            )
            ta_map = FundamentalService._extract_metric_from_statement(
                balance_sheet, ["Total Assets"]
            )
            cl_map = FundamentalService._extract_metric_from_statement(
                balance_sheet, ["Current Liabilities", "Total Current Liabilities"]
            )
            dates = sorted([d for d, v in ta_map.items() if v is not None], reverse=True)
            if dates:
                d0 = dates[0]
                ebit = ebit_map.get(d0)
                ta = ta_map.get(d0)
                cl = cl_map.get(d0, 0.0) or 0.0
                cap_employed = (ta - cl) if (ta and ta > cl) else None
                if ebit is not None and cap_employed and cap_employed > 0:
                    cand = round((ebit / cap_employed) * 100.0, 2)
                    if math.isfinite(cand):
                        roce_val = cand
        except Exception:
            roce_val = None

    try:
        p = FundamentalService.calculate_piotroski_f_score(
            financials, balance_sheet, cashflow, is_financial
        )
        if not p.is_applicable:
            piotro_cell = _na_financial("Piotroski F-Score")
        elif p.score is None:
            piotro_cell = _na_cell("Insufficient annual statement history")
        else:
            piotro_cell = FundamentalCompCell(
                value=float(p.score),
                display=f"{p.score}/9",
                status="available",
                note="",
            )
    except Exception:
        piotro_cell = _na_cell()

    # Fundamental score: build a minimal version using just the info ratios
    # (avoids re-running the full pipeline with annual trends)
    fs_cell = _na_cell("Full score available on the stock detail page")

    return FundamentalCompRow(
        ticker=ticker,
        company_name=company_name,
        sector=sector,
        is_financial_sector=is_financial,
        trailing_pe=_cell(tpe, _fmt_x(tpe)),
        forward_pe=_cell(fpe, _fmt_x(fpe)),
        pb_ratio=_cell(pb, _fmt_x(pb)),
        ev_ebitda=(
            _na_financial("EV/EBITDA") if is_financial
            else _cell(ev_ebitda, _fmt_x(ev_ebitda))
        ),
        roe=_cell(roe, _fmt_pct(roe)),
        roce=(
            _na_financial("ROCE") if is_financial
            else _cell(roce_val, _fmt_pct(roce_val))
        ),
        net_margin=_cell(npm, _fmt_pct(npm)),
        gross_margin=(
            _na_financial("Gross Margin") if is_financial
            else _cell(gpm, _fmt_pct(gpm))
        ),
        revenue_growth=_cell(rev_growth, _fmt_pct(rev_growth)),
        eps_growth=_cell(eps_growth, _fmt_pct(eps_growth)),
        de_ratio=(
            _na_financial("D/E ratio") if is_financial
            else _cell(de, _fmt_x(de))
        ),
        current_ratio=(
            _na_financial("Current Ratio") if is_financial
            else _cell(cr, _fmt_x(cr))
        ),
        piotroski_score=piotro_cell,
        fundamental_score=fs_cell,
        last_refreshed=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


async def compare_fundamentals(tickers: List[str]) -> FundamentalsCompareResponse:
    rows = await asyncio.gather(*[_fetch_one_row(t) for t in tickers])
    return FundamentalsCompareResponse(
        tickers=tickers,
        rows=list(rows),
        last_refreshed=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        disclaimer=(
            "Fundamental comparison data is sourced via yfinance from public financial filings. "
            "Values may differ from exchange-reported figures due to data-provider rounding and reporting lags. "
            "Financial-sector metrics marked N/A use a sector-appropriate subset. "
            "EDUCATIONAL TOOL ONLY — NOT INVESTMENT ADVICE."
        ),
    )
