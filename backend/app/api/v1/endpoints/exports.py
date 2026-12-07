"""
Phase 9 CSV & Excel (.xlsx) Export Endpoints:
  - POST /api/v1/exports/screener?fmt=xlsx|csv
  - POST /api/v1/exports/backtest?fmt=xlsx|csv
  - GET  /api/v1/exports/portfolio?fmt=xlsx|csv  (access-key protected!)
  - GET  /api/v1/exports/fundamentals/{ticker}?fmt=xlsx|csv
"""
from __future__ import annotations

from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.core.security import require_access_key
from backend.app.db.database import get_db
from backend.app.schemas.screener import ScreenerQueryRequest
from backend.app.services.export_service import build_csv_bytes, build_xlsx_bytes
from backend.app.services.fundamental_service import fundamental_service
from backend.app.services.portfolio_tracker_service import portfolio_tracker_service
from backend.app.services.screener_service import screener_service

router = APIRouter()

_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_CSV_MIME = "text/csv; charset=utf-8"


def _file_response(
    fmt: Literal["xlsx", "csv"],
    filename_base: str,
    sheets: list,
) -> Response:
    if fmt == "csv":
        content = build_csv_bytes(sheets, disclaimer=settings.LEGAL_DISCLAIMER)
        return Response(
            content=content,
            media_type=_CSV_MIME,
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.csv"'},
        )
    content = build_xlsx_bytes(sheets, disclaimer=settings.LEGAL_DISCLAIMER)
    return Response(
        content=content,
        media_type=_XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{filename_base}.xlsx"'},
    )


@router.post("/screener", summary="Export Screener Results (CSV or Excel)")
async def export_screener(
    req: ScreenerQueryRequest,
    fmt: Literal["xlsx", "csv"] = Query("xlsx"),
    db: AsyncSession = Depends(get_db),
):
    query_req = req.model_copy(update={"page": 1, "page_size": 100})
    try:
        res = await screener_service.query_screener(query_req, db, auto_refresh_if_stale=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    headers = [
        "Ticker", "Company", "Sector", "Currency", "Price", "1D %",
        "Signal Score (Completed)", "Live Provisional Score", "Score Basis",
        "RSI(14)", "vs SMA50 %", "vs SMA200 %", "Trailing P/E", "P/B",
        "ROE %", "D/E", "Div Yield %", "Fundamental Score", "Earnings Quality Warning",
    ]
    rows = [
        [
            r.ticker, r.company_name, r.sector or "", r.currency, r.price, r.change_pct_1d,
            r.signal_score, r.live_signal_score, r.score_basis,
            r.rsi_14, r.price_vs_sma50_pct, r.price_vs_sma200_pct, r.pe_ratio, r.pb_ratio,
            r.roe, r.debt_to_equity, r.dividend_yield, r.fundamental_score, r.earnings_quality_warning,
        ]
        for r in res.items
    ]
    return _file_response(fmt, f"screener_{req.universe}", [("Screener Results", headers, rows)])


class BacktestExportPayload(BaseModel):
    ticker: str = "BACKTEST"
    trades: List[dict] = Field(default_factory=list)
    monthly_returns: List[dict] = Field(default_factory=list)


@router.post("/backtest", summary="Export Backtest Trade Ledger & Monthly Returns (CSV or Excel)")
async def export_backtest(
    payload: BacktestExportPayload,
    fmt: Literal["xlsx", "csv"] = Query("xlsx"),
):
    t_headers = [
        "Entry Date", "Exit Date", "Entry Price", "Exit Price", "Shares",
        "Return %", "Net PnL", "Exit Reason", "Holding Days", "Costs Paid",
    ]
    t_rows = [
        [
            t.get("entry_date", ""), t.get("exit_date", ""), t.get("entry_price"),
            t.get("exit_price"), t.get("shares"), t.get("return_pct"),
            t.get("pnl"), t.get("exit_reason", ""), t.get("holding_days"), t.get("costs_paid"),
        ]
        for t in payload.trades
    ]
    m_headers = ["Year", "Month", "Return %"]
    m_rows = [
        [m.get("year"), m.get("month"), m.get("return_pct")]
        for m in payload.monthly_returns
    ]
    safe_t = "".join(c for c in payload.ticker.upper() if c.isalnum() or c in "._-") or "backtest"
    return _file_response(
        fmt,
        f"backtest_{safe_t}",
        [("Trade Ledger", t_headers, t_rows), ("Monthly Returns", m_headers, m_rows)],
    )


@router.get(
    "/portfolio",
    summary="Export Portfolio Holdings & Transactions (CSV or Excel)",
    dependencies=[Depends(require_access_key)],
)
async def export_portfolio_spreadsheet(
    fmt: Literal["xlsx", "csv"] = Query("xlsx"),
    base_currency: Optional[Literal["INR", "USD"]] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    summary = await portfolio_tracker_service.get_summary(db, base_currency=base_currency)

    h_headers = [
        "Ticker", "Currency", "Sector", "Quantity", "Avg Cost", "Invested",
        "Current Price", "Current Value", "Unrealized PnL", "Unrealized %",
        "Realized PnL", "Day Change", "XIRR %", "Notes",
    ]
    h_rows = [
        [
            h.ticker, h.currency, h.sector or "", h.quantity, h.avg_cost, h.invested_amount,
            h.current_price, h.current_value, h.unrealized_pnl, h.unrealized_pnl_pct,
            h.realized_pnl, h.day_change, h.xirr_pct, h.notes or "",
        ]
        for h in summary.holdings
    ]

    tx_headers = ["ID", "Ticker", "Type", "Date", "Quantity", "Price", "Fees", "Source", "Note"]
    tx_rows = [
        [tx.id, h.ticker, tx.tx_type, tx.tx_date, tx.quantity, tx.price, tx.fees, tx.source, tx.note or ""]
        for h in summary.holdings
        for tx in h.transactions
    ]
    return _file_response(
        fmt,
        "marketlens_portfolio",
        [("Holdings", h_headers, h_rows), ("Transactions", tx_headers, tx_rows)],
    )


@router.get("/fundamentals/{ticker}", summary="Export Fundamentals Ratios Table (CSV or Excel)")
async def export_fundamentals(
    ticker: str,
    fmt: Literal["xlsx", "csv"] = Query("xlsx"),
    db: AsyncSession = Depends(get_db),
):
    fund = await fundamental_service.get_fundamentals(ticker, db=db)
    headers = ["Key", "Ratio Name", "Category", "Value", "Unit", "Display Value", "Status", "Applicable", "Description"]
    rows = [
        [
            r.key, r.name, r.category, r.value, r.unit,
            r.display_value, r.status or "", r.is_applicable, r.description,
        ]
        for r in fund.ratios
    ]
    safe_t = "".join(c for c in fund.ticker if c.isalnum() or c in "._-") or "stock"
    return _file_response(fmt, f"fundamentals_{safe_t}", [("Fundamental Ratios", headers, rows)])
