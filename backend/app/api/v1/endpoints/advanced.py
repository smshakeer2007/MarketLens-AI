"""
Phase 6 Advanced Analysis API Endpoints:
  - GET /api/v1/stocks/{ticker}/advanced-indicators
  - GET /api/v1/stocks/{ticker}/multi-timeframe
  - GET /api/v1/stocks/{ticker}/seasonality
  - GET /api/v1/market-context
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.db.database import get_db
from backend.app.schemas.advanced import (
    AdvancedIndicatorsResponse,
    MarketContextResponse,
    MultiTimeframeResponse,
    SeasonalityResponse,
)
from backend.app.services.advanced_analysis_service import advanced_analysis_service

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/stocks/{ticker}/advanced-indicators", response_model=AdvancedIndicatorsResponse)
async def get_advanced_indicators(
    ticker: str,
    range: str = Query("1y", description="Chart range: 1m, 3m, 6m, ytd, 1y, 5y, max"),
    atr_period: int = Query(10, ge=2, le=50, description="Supertrend ATR period"),
    multiplier: float = Query(3.0, ge=0.5, le=10.0, description="Supertrend ATR multiplier"),
    sar_step: float = Query(0.02, ge=0.005, le=0.2, description="Parabolic SAR acceleration step"),
    sar_max_step: float = Query(0.20, ge=0.05, le=1.0, description="Parabolic SAR max acceleration"),
    anchor_date: Optional[str] = Query(None, description="Anchored VWAP start date (YYYY-MM-DD)"),
    swing_window: int = Query(120, ge=20, le=500, description="Fibonacci swing high/low window in trading bars"),
    db: AsyncSession = Depends(get_db),
):
    """Additive chart indicators: Supertrend, Parabolic SAR, Ichimoku Cloud, OBV, Anchored/Rolling VWAP, Fibonacci, Support/Resistance."""
    try:
        return await advanced_analysis_service.get_advanced_indicators(
            ticker=ticker,
            range_val=range,
            db=db,
            atr_period=atr_period,
            multiplier=multiplier,
            sar_step=sar_step,
            sar_max_step=sar_max_step,
            anchor_date=anchor_date,
            swing_window=swing_window,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Advanced indicators error for %s: %s", ticker, exc)
        raise HTTPException(status_code=400, detail=f"Failed to compute advanced indicators for '{ticker}': {exc}")


@router.get("/stocks/{ticker}/multi-timeframe", response_model=MultiTimeframeResponse)
async def get_multi_timeframe(
    ticker: str,
    db: AsyncSession = Depends(get_db),
):
    """Daily, Weekly (W-FRI), and Monthly (ME) trend & Signal Score alignment resampled from cached daily bars."""
    try:
        return await advanced_analysis_service.get_multi_timeframe(ticker=ticker, db=db)
    except Exception as exc:
        logger.error("Multi-timeframe error for %s: %s", ticker, exc)
        raise HTTPException(status_code=400, detail=f"Failed to compute multi-timeframe summary for '{ticker}': {exc}")


@router.get("/stocks/{ticker}/seasonality", response_model=SeasonalityResponse)
async def get_seasonality(
    ticker: str,
    min_samples: int = Query(5, ge=1, le=50, description="Minimum observations required per calendar cell"),
    db: AsyncSession = Depends(get_db),
):
    """Historical calendar-month and weekday return/win-rate seasonality from longest available history."""
    try:
        return await advanced_analysis_service.get_seasonality(
            ticker=ticker, min_samples=min_samples, db=db
        )
    except Exception as exc:
        logger.error("Seasonality error for %s: %s", ticker, exc)
        raise HTTPException(status_code=400, detail=f"Failed to compute seasonality for '{ticker}': {exc}")


@router.get("/market-context", response_model=MarketContextResponse)
async def get_market_context(
    refresh: bool = Query(False, description="Bypass 15-minute cache"),
):
    """Broad Indian & US market regime context: India VIX, NIFTY 50, Bank NIFTY, CBOE VIX, S&P 500."""
    try:
        return await advanced_analysis_service.get_market_context(force_refresh=refresh)
    except Exception as exc:
        logger.error("Market context error: %s", exc)
        raise HTTPException(status_code=500, detail=f"Failed to fetch market context: {exc}")
