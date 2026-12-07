"""
Schemas for Phase 2: peers, sector heatmap, relative strength,
and fundamentals comparison table.
"""
from __future__ import annotations

from typing import Dict, List, Optional
from pydantic import BaseModel


# ── Peer map ──────────────────────────────────────────────────────────────────

class PeerListResponse(BaseModel):
    ticker: str
    sector: Optional[str] = None
    industry: Optional[str] = None
    peers: List[str]
    source: str = "curated"          # "curated" | "user_added" | "none"
    note: str = ""


# ── Sector heatmap ───────────────────────────────────────────────────────────

class SectorReturnPeriods(BaseModel):
    """Percentage return for each time window; None when data is unavailable."""
    one_month:   Optional[float] = None   # field name: "1M"
    three_month: Optional[float] = None   # field name: "3M"
    six_month:   Optional[float] = None   # field name: "6M"
    one_year:    Optional[float] = None   # field name: "1Y"


class SectorHeatmapRow(BaseModel):
    ticker: str
    label: str
    sector: str
    returns: Dict[str, Optional[float]]   # keys: "1M", "3M", "6M", "1Y"
    has_data: bool


class SectorHeatmapResponse(BaseModel):
    india: List[SectorHeatmapRow]
    us: List[SectorHeatmapRow]
    last_refreshed: str
    disclaimer: str


# ── Relative strength ─────────────────────────────────────────────────────────

class RSPoint(BaseModel):
    date: str
    rs: float


class RelativeStrengthResponse(BaseModel):
    ticker: str
    benchmark: str
    sector_index: Optional[str] = None
    period: str
    rs_vs_benchmark: List[RSPoint]
    rs_vs_sector: List[RSPoint]
    latest_rs_vs_benchmark: Optional[float] = None
    latest_rs_vs_sector: Optional[float] = None
    summary: str
    last_refreshed: str


# ── Fundamentals comparison table ─────────────────────────────────────────────

class FundamentalCompCell(BaseModel):
    value: Optional[float] = None
    display: str = "N/A"              # formatted string shown in UI
    status: str = "available"         # "good" | "neutral" | "poor" | "not_applicable" | "unavailable"
    note: str = ""                    # e.g. "Not applicable (financial sector)"


class FundamentalCompRow(BaseModel):
    ticker: str
    company_name: str
    sector: Optional[str] = None
    is_financial_sector: bool = False
    # Valuation
    trailing_pe:    FundamentalCompCell = FundamentalCompCell()
    forward_pe:     FundamentalCompCell = FundamentalCompCell()
    pb_ratio:       FundamentalCompCell = FundamentalCompCell()
    ev_ebitda:      FundamentalCompCell = FundamentalCompCell()
    # Profitability
    roe:            FundamentalCompCell = FundamentalCompCell()
    roce:           FundamentalCompCell = FundamentalCompCell()
    net_margin:     FundamentalCompCell = FundamentalCompCell()
    gross_margin:   FundamentalCompCell = FundamentalCompCell()
    # Growth (YoY)
    revenue_growth: FundamentalCompCell = FundamentalCompCell()
    eps_growth:     FundamentalCompCell = FundamentalCompCell()
    # Leverage / Solvency
    de_ratio:       FundamentalCompCell = FundamentalCompCell()
    current_ratio:  FundamentalCompCell = FundamentalCompCell()
    # Scores
    piotroski_score: FundamentalCompCell = FundamentalCompCell()
    fundamental_score: FundamentalCompCell = FundamentalCompCell()
    # Timestamps / meta
    last_refreshed: str = ""
    data_source: str = "yfinance"


class FundamentalsCompareResponse(BaseModel):
    tickers: List[str]
    rows: List[FundamentalCompRow]
    last_refreshed: str
    disclaimer: str
