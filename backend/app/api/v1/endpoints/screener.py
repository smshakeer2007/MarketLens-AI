"""
Phase 3 Screener REST API endpoints.

All screening queries execute against the cached SQLite snapshot only.
"""
from __future__ import annotations

import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.security import require_access_key
from backend.app.db.database import get_db
from backend.app.schemas.screener import (
    SCREENER_FIELD_SPECS,
    ScreenerFieldSpec,
    ScreenerNLRequest,
    ScreenerNLResponse,
    ScreenerPreset,
    ScreenerQueryRequest,
    ScreenerQueryResponse,
    ScreenerRefreshRequest,
    ScreenerStatusResponse,
    ScreenerUniverseInfo,
)
from backend.app.services.screener_service import (
    SCREENER_PRESETS,
    load_universe,
    screener_service,
)

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/universes", response_model=List[ScreenerUniverseInfo])
async def get_screener_universes(db: AsyncSession = Depends(get_db)):
    """Lists all verified screening universes with real sizes and snapshot freshness."""
    return await screener_service.list_universes_with_meta(db)


@router.get("/presets", response_model=List[ScreenerPreset])
async def get_screener_presets():
    """Returns transparent built-in screening presets with their exact filter specs."""
    return SCREENER_PRESETS


@router.get("/fields", response_model=List[ScreenerFieldSpec])
async def get_screener_fields():
    """Returns the canonical whitelist of filterable fields and allowed operators."""
    return [ScreenerFieldSpec(**spec) for spec in SCREENER_FIELD_SPECS.values()]


@router.post("/refresh", response_model=ScreenerStatusResponse, dependencies=[Depends(require_access_key)])
async def refresh_screener_snapshot(
    req: ScreenerRefreshRequest,
    db: AsyncSession = Depends(get_db),
):
    """Starts an asynchronous snapshot refresh job for the specified universe (protected by access key when set)."""
    if not load_universe(req.universe):
        raise HTTPException(status_code=404, detail=f"Unknown universe '{req.universe}'")
    if screener_service.is_refresh_running(req.universe):
        raise HTTPException(status_code=409, detail=f"A refresh job for '{req.universe}' is already running.")
    try:
        return await screener_service.start_refresh(req.universe, db)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to start screener refresh for %s: %s", req.universe, exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to start refresh: {exc}")


@router.get("/status", response_model=ScreenerStatusResponse)
async def get_screener_status(
    universe: str = Query("nifty50", description="Universe ID"),
    db: AsyncSession = Depends(get_db),
):
    """Returns progress, last refresh timestamp, and per-ticker failure reasons for a universe."""
    if not load_universe(universe):
        raise HTTPException(status_code=404, detail=f"Unknown universe '{universe}'")
    return await screener_service.get_status(universe, db)


@router.post("/parse-nl", response_model=ScreenerNLResponse)
async def parse_natural_language_query(req: ScreenerNLRequest):
    """
    Converts a natural-language query into validated ScreenerFilter JSON.
    Uses Gemini when GEMINI_API_KEY is configured, otherwise deterministic keyword fallback.
    """
    return await screener_service.parse_nl_query(req.query)


@router.post("", response_model=ScreenerQueryResponse)
async def run_screener_query(
    req: ScreenerQueryRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Queries the cached SQLite snapshot for the requested universe using strictly
    validated whitelisted filters, sorting, and pagination. Never calls yfinance live.
    """
    if not load_universe(req.universe):
        raise HTTPException(status_code=404, detail=f"Unknown universe '{req.universe}'")
    try:
        return await screener_service.query_screener(req, db, auto_refresh_if_stale=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Screener query failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Screener query failed: {exc}")
