"""
Phase 5 Portfolio Tracker REST API endpoints (protected by optional APP_ACCESS_KEY).
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.db.database import get_db
from backend.app.schemas.portfolio_tracker import (
    CsvCommitRequest,
    CsvCommitResponse,
    CsvPreviewRequest,
    CsvPreviewResponse,
    PortfolioAllocationResponse,
    PortfolioExportPayload,
    PortfolioImportRequest,
    PortfolioImportResponse,
    PortfolioOptimizeResponse,
    PortfolioRiskResponse,
    PortfolioSummaryResponse,
    PortfolioTransactionResponse,
    TransactionCreateRequest,
)
from backend.app.services.portfolio_tracker_service import portfolio_tracker_service

router = APIRouter()


@router.get("", response_model=PortfolioSummaryResponse)
async def get_portfolio_summary(
    base_currency: Optional[Literal["INR", "USD"]] = Query(
        default=None,
        description="Optional combined currency view (INR or USD) converted using live USD/INR (INR=X).",
    ),
    db: AsyncSession = Depends(get_db),
):
    """Returns per-currency portfolio summary, optional FX-converted combined view, and FIFO holdings."""
    return await portfolio_tracker_service.get_summary(db, base_currency=base_currency)


@router.post("/transactions", response_model=PortfolioTransactionResponse, status_code=201)
async def add_portfolio_transaction(
    req: TransactionCreateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Records a buy or sell transaction with strict FIFO oversell validation."""
    try:
        return await portfolio_tracker_service.add_transaction(req, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/transactions/{tx_id}")
async def delete_portfolio_transaction(tx_id: int, db: AsyncSession = Depends(get_db)):
    """Deletes a transaction if doing so keeps remaining FIFO sell balances valid."""
    try:
        deleted = await portfolio_tracker_service.delete_transaction(tx_id, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Transaction {tx_id} not found.")
    return {"deleted": True, "id": tx_id}


@router.delete("/holdings/{holding_id}")
async def delete_portfolio_holding(holding_id: int, db: AsyncSession = Depends(get_db)):
    """Deletes a holding and all of its transactions."""
    deleted = await portfolio_tracker_service.delete_holding(holding_id, db)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Holding {holding_id} not found.")
    return {"deleted": True, "id": holding_id}


@router.get("/risk", response_model=PortfolioRiskResponse)
async def get_portfolio_risk(
    lookback: Literal["6mo", "1y", "3y"] = Query("1y"),
    base_currency: Optional[Literal["INR", "USD"]] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Computes current-weight historical risk metrics in a single FX-converted base currency."""
    try:
        return await portfolio_tracker_service.get_risk(
            db, lookback=lookback, base_currency=base_currency
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/allocation", response_model=PortfolioAllocationResponse)
async def get_portfolio_allocation(
    stock_threshold: float = Query(25.0, ge=1.0, le=100.0),
    sector_threshold: float = Query(40.0, ge=1.0, le=100.0),
    base_currency: Optional[Literal["INR", "USD"]] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Returns holding & sector allocations with configurable descriptive concentration warnings."""
    return await portfolio_tracker_service.get_allocation(
        db,
        stock_threshold_pct=stock_threshold,
        sector_threshold_pct=sector_threshold,
        base_currency=base_currency,
    )


@router.get("/optimize", response_model=PortfolioOptimizeResponse)
async def optimize_portfolio(
    lookback: Literal["6mo", "1y", "3y"] = Query("1y"),
    max_weight: float = Query(0.30, ge=0.05, le=1.0),
    base_currency: Optional[Literal["INR", "USD"]] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """Educational long-only min-variance, max-Sharpe, efficient frontier & 6M/1Y/3Y sensitivity."""
    try:
        return await portfolio_tracker_service.get_optimization(
            db, lookback=lookback, max_weight=max_weight, base_currency=base_currency
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/import/preview", response_model=CsvPreviewResponse)
async def preview_broker_csv(
    req: CsvPreviewRequest,
    db: AsyncSession = Depends(get_db),
):
    """Parses a broker holdings CSV in memory, auto-detects columns, validates rows, and flags duplicates."""
    from backend.app.core.config import settings
    if len((req.csv_text or "").encode("utf-8")) > settings.MAX_CSV_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"CSV upload exceeds maximum size ({settings.MAX_CSV_UPLOAD_BYTES // 1024} KB).",
        )
    try:
        return await portfolio_tracker_service.preview_csv(req, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/import/commit", response_model=CsvCommitResponse)
async def commit_broker_csv(
    req: CsvCommitRequest,
    db: AsyncSession = Depends(get_db),
):
    """Commits reviewed CSV preview rows as buy transactions dated by the user-selected import date."""
    try:
        return await portfolio_tracker_service.commit_csv(req, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/export", response_model=PortfolioExportPayload)
async def export_portfolio_backup(db: AsyncSession = Depends(get_db)):
    """Exports all holdings and transactions as a portable JSON backup."""
    return await portfolio_tracker_service.export_backup(db)


@router.post("/import", response_model=PortfolioImportResponse)
async def import_portfolio_backup(
    req: PortfolioImportRequest,
    db: AsyncSession = Depends(get_db),
):
    """Validates and restores a JSON portfolio backup in replace or merge mode."""
    try:
        return await portfolio_tracker_service.import_backup(req, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
