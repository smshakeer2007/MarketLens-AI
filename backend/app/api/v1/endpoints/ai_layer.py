"""
Phase 8 AI Layer API Endpoints:
  - GET  /api/v1/stocks/{ticker}/facts
  - POST /api/v1/stocks/{ticker}/chat
  - GET  /api/v1/stocks/{ticker}/bull-bear?paraphrase=false
  - GET  /api/v1/stocks/{ticker}/sentiment-trend
  - GET  /api/v1/glossary
"""
from __future__ import annotations

import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.db.database import get_db
from backend.app.schemas.ai_layer import (
    BullBearResponse,
    ChatRequest,
    ChatResponse,
    FactsBundleResponse,
    GlossaryEntry,
    NewsSentimentTrendResponse,
)
from backend.app.services.ai_chat_service import (
    RateLimitExceededError,
    ai_chat_service,
    load_glossary,
)
from backend.app.services.bull_bear_service import get_bull_bear
from backend.app.services.facts_bundle_service import facts_bundle_service
from backend.app.services.news_trend_service import get_sentiment_trend

logger = logging.getLogger(__name__)

router = APIRouter()


def _extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


@router.get("/stocks/{ticker}/facts", response_model=FactsBundleResponse)
async def get_stock_facts_bundle(
    ticker: str,
    refresh: bool = Query(False, description="Bypass 5-minute cache and recompute"),
    db: AsyncSession = Depends(get_db),
):
    """Return the canonical grounded JSON facts bundle assembled from existing computed services."""
    try:
        return await facts_bundle_service.get_facts_bundle(ticker, db=db, force_refresh=refresh)
    except Exception as exc:
        logger.error("Failed to build facts bundle for %s: %s", ticker, exc)
        raise HTTPException(status_code=500, detail=f"Failed to build facts bundle: {exc}")


@router.post("/stocks/{ticker}/chat", response_model=ChatResponse)
async def post_stock_chat(
    ticker: str,
    payload: ChatRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Ask a question about a stock, strictly grounded in its computed facts bundle.
    Server-side Gemini when GEMINI_API_KEY is configured, deterministic router fallback otherwise.
    """
    client_ip = _extract_client_ip(request)
    try:
        return await ai_chat_service.chat_about_stock(ticker, payload, client_ip=client_ip, db=db)
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )
    except Exception as exc:
        logger.error("Stock chat error for %s: %s", ticker, type(exc).__name__)
        raise HTTPException(status_code=500, detail="Unable to answer question right now.")


@router.get("/stocks/{ticker}/bull-bear", response_model=BullBearResponse)
async def get_stock_bull_bear(
    ticker: str,
    paraphrase: bool = Query(False, description="Optional Gemini rephrasing of existing deterministic bullets"),
    db: AsyncSession = Depends(get_db),
):
    """Deterministic Bull vs Bear breakdown from explicit rules (with optional validated paraphrase)."""
    try:
        return await get_bull_bear(ticker, paraphrase=paraphrase, db=db)
    except Exception as exc:
        logger.error("Bull/Bear computation failed for %s: %s", ticker, exc)
        raise HTTPException(status_code=500, detail=f"Bull vs Bear failed: {exc}")


@router.get("/stocks/{ticker}/sentiment-trend", response_model=NewsSentimentTrendResponse)
async def get_stock_sentiment_trend(
    ticker: str,
    days: int = Query(90, ge=7, le=365, description="Maximum days of stored sentiment history"),
    db: AsyncSession = Depends(get_db),
):
    """Return real daily news sentiment snapshots collected over time (never backfilled)."""
    try:
        return await get_sentiment_trend(db, ticker, limit_days=days)
    except Exception as exc:
        logger.error("Sentiment trend query failed for %s: %s", ticker, exc)
        raise HTTPException(status_code=500, detail=f"Sentiment trend failed: {exc}")


@router.get("/glossary", response_model=List[GlossaryEntry])
async def get_glossary():
    """Return the central indicator, Signal Score, and fundamental ratio glossary."""
    return load_glossary()
