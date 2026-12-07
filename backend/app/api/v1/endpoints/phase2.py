"""
Phase 2 API endpoints: peers, sector heatmap, relative strength,
and fundamentals comparison table.
"""
from __future__ import annotations

import logging
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query

from backend.app.services.peer_service import get_peers
from backend.app.services.sector_service import get_sector_heatmap
from backend.app.services.rs_service import get_relative_strength
from backend.app.services.compare_fundamentals_service import compare_fundamentals
from backend.app.schemas.phase2 import (
    PeerListResponse,
    SectorHeatmapResponse,
    RelativeStrengthResponse,
    FundamentalsCompareResponse,
    RSPoint,
)

router = APIRouter()
logger = logging.getLogger(__name__)


# ── 1. Peer list ──────────────────────────────────────────────────────────────

@router.get("/peers/{ticker}", response_model=PeerListResponse, tags=["Phase 2 — Peers"])
async def get_peer_list(
    ticker: str,
    sector: Optional[str] = Query(None, description="Sector from stock info"),
    industry: Optional[str] = Query(None, description="Industry from stock info"),
):
    """
    Returns the curated peer list for a given ticker, sector, and industry.
    Uses the peer_map.json config; never guesses or invents peers.
    Returns an empty list when no curated match exists.
    """
    peers = get_peers(ticker=ticker, sector=sector, industry=industry)
    has_peers = bool(peers)
    return PeerListResponse(
        ticker=ticker.upper(),
        sector=sector,
        industry=industry,
        peers=peers,
        source="curated" if has_peers else "none",
        note="" if has_peers else "No curated peers available for this ticker's sector/industry.",
    )


# ── 2. Sector heatmap ─────────────────────────────────────────────────────────

@router.get("/sectors/heatmap", response_model=SectorHeatmapResponse, tags=["Phase 2 — Sector Heatmap"])
async def sector_heatmap():
    """
    Returns 1M/3M/6M/1Y performance for Indian sector indices and US sector ETFs.
    Missing data surfaces as null — not silently dropped.
    """
    try:
        result = await get_sector_heatmap()
        return result
    except Exception as exc:
        logger.error("sector_heatmap: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Sector heatmap failed: {exc}")


# ── 3. Relative strength ──────────────────────────────────────────────────────

@router.get(
    "/stocks/{ticker}/relative-strength",
    response_model=RelativeStrengthResponse,
    tags=["Phase 2 — Relative Strength"],
)
async def relative_strength(
    ticker: str,
    sector: Optional[str] = Query(None, description="Sector for sector-index RS"),
    period: str = Query("1y", description="Period: 6mo, 1y, 2y"),
):
    """
    Returns rebased relative-strength series (stock / benchmark, rebased to 100)
    vs SPY (US) or ^NSEI (Indian), and optionally vs the mapped sector index.
    Includes a grounded plain-text 3-month summary.
    """
    allowed_periods = {"6mo", "1y", "2y"}
    if period not in allowed_periods:
        raise HTTPException(status_code=400, detail=f"period must be one of {allowed_periods}")
    try:
        raw = await get_relative_strength(ticker=ticker, sector=sector, period=period)
        return RelativeStrengthResponse(
            ticker=raw["ticker"],
            benchmark=raw["benchmark"],
            sector_index=raw.get("sector_index"),
            period=raw["period"],
            rs_vs_benchmark=[RSPoint(**p) for p in raw["rs_vs_benchmark"]],
            rs_vs_sector=[RSPoint(**p) for p in raw["rs_vs_sector"]],
            latest_rs_vs_benchmark=raw.get("latest_rs_vs_benchmark"),
            latest_rs_vs_sector=raw.get("latest_rs_vs_sector"),
            summary=raw["summary"],
            last_refreshed=raw["last_refreshed"],
        )
    except Exception as exc:
        logger.error("relative_strength %s: %s", ticker, exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Relative strength computation failed: {exc}")


# ── 4. Fundamentals comparison ────────────────────────────────────────────────

@router.post(
    "/compare/fundamentals",
    response_model=FundamentalsCompareResponse,
    tags=["Phase 2 — Fundamentals Comparison"],
)
async def compare_fundamentals_endpoint(tickers: List[str]):
    """
    Fetches and compares key fundamental metrics for 2–8 tickers concurrently.
    Financial-sector metrics are marked N/A.  Missing fields surface as N/A.
    """
    if len(tickers) < 2:
        raise HTTPException(status_code=400, detail="At least 2 tickers required.")
    if len(tickers) > 8:
        raise HTTPException(status_code=400, detail="Maximum 8 tickers per comparison.")
    try:
        return await compare_fundamentals(tickers)
    except Exception as exc:
        logger.error("compare_fundamentals: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Comparison failed: {exc}")
