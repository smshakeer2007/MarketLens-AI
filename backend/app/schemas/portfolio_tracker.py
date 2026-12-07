"""
Phase 5 Portfolio Tracker Pydantic schemas.

One canonical field name per concept across backend DB, API, and frontend TypeScript.
"""
from __future__ import annotations

import datetime
import re
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


TICKER_RE = re.compile(r"^[A-Z0-9^][A-Z0-9&.\-]{0,19}$")
TxType = Literal["buy", "sell"]
CurrencyCode = Literal["INR", "USD"]


# ── Transactions & Holdings ───────────────────────────────────────────────────

class TransactionCreateRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=20)
    tx_type: TxType
    tx_date: datetime.date
    quantity: float = Field(..., gt=0)
    price: float = Field(..., gt=0)
    fees: float = Field(default=0.0, ge=0)
    currency: Optional[CurrencyCode] = None
    note: Optional[str] = Field(default=None, max_length=500)
    holding_notes: Optional[str] = Field(default=None, max_length=500)

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, v: str) -> str:
        clean = v.strip().upper()
        if not TICKER_RE.match(clean):
            raise ValueError(f"Invalid ticker symbol '{v}'.")
        return clean

    @field_validator("tx_date")
    @classmethod
    def validate_not_future(cls, v: datetime.date) -> datetime.date:
        if v > datetime.date.today():
            raise ValueError(f"Transaction date ({v.isoformat()}) cannot be in the future.")
        return v


class PortfolioTransactionResponse(BaseModel):
    id: int
    holding_id: int
    tx_type: TxType
    tx_date: str
    quantity: float
    price: float
    fees: float
    note: Optional[str] = None
    source: str


class PortfolioLotResponse(BaseModel):
    tx_id: Optional[int] = None
    tx_date: str
    original_quantity: float
    remaining_quantity: float
    buy_price: float
    fees: float
    unit_cost: float
    source: str


class PortfolioHoldingResponse(BaseModel):
    id: int
    ticker: str
    currency: str
    sector: str = "Unknown"
    notes: Optional[str] = None
    quantity: float
    average_cost: float
    invested_amount: float
    current_price: Optional[float] = None
    previous_close: Optional[float] = None
    current_value: Optional[float] = None
    unrealized_pnl: Optional[float] = None
    unrealized_pnl_pct: Optional[float] = None
    realized_pnl: float = 0.0
    day_change: Optional[float] = None
    day_change_pct: Optional[float] = None
    weight_pct: Optional[float] = None
    xirr_pct: Optional[float] = None
    xirr_note: str = ""
    has_estimated_dates: bool = False
    open_lots: List[PortfolioLotResponse] = Field(default_factory=list)
    transactions: List[PortfolioTransactionResponse] = Field(default_factory=list)


class CurrencySummary(BaseModel):
    currency: str
    holdings_count: int
    invested_amount: float
    current_value: Optional[float] = None
    unrealized_pnl: Optional[float] = None
    unrealized_pnl_pct: Optional[float] = None
    realized_pnl: float = 0.0
    day_change: Optional[float] = None
    day_change_pct: Optional[float] = None
    xirr_pct: Optional[float] = None
    xirr_note: str = ""
    has_estimated_dates: bool = False


class CombinedCurrencySummary(CurrencySummary):
    fx_pair: str = "USD/INR"
    fx_rate: float
    fx_timestamp: str
    xirr_is_approximate: bool = False


class PortfolioSummaryResponse(BaseModel):
    as_of: str
    totals_by_currency: List[CurrencySummary]
    combined: Optional[CombinedCurrencySummary] = None
    fx_note: str = ""
    holdings: List[PortfolioHoldingResponse]
    disclaimer: str


# ── Portfolio Risk ────────────────────────────────────────────────────────────

class ExcludedHoldingItem(BaseModel):
    ticker: str
    reason: str


class PortfolioRiskResponse(BaseModel):
    lookback: str
    base_currency: str = "INR"
    fx_applied: bool = False
    fx_note: str = ""
    benchmark: str
    risk_free_rate_pct: float
    included_tickers: List[str]
    excluded_holdings: List[ExcludedHoldingItem] = Field(default_factory=list)
    data_points: int
    annualized_return_pct: Optional[float] = None
    annualized_volatility_pct: Optional[float] = None
    max_drawdown_pct: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    beta: Optional[float] = None
    var_95_1d_pct: Optional[float] = None
    var_99_1d_pct: Optional[float] = None
    correlation_matrix: Dict[str, Dict[str, float]] = Field(default_factory=dict)
    methodology_note: str
    note: str = ""
    disclaimer: str


# ── Allocation & Concentration ────────────────────────────────────────────────

class HoldingAllocationItem(BaseModel):
    ticker: str
    sector: str
    value: float
    weight_pct: float


class SectorAllocationItem(BaseModel):
    sector: str
    value: float
    weight_pct: float


class ConcentrationWarning(BaseModel):
    kind: Literal["single_stock", "sector"]
    target: str
    weight_pct: float
    threshold_pct: float
    message: str


class PortfolioAllocationResponse(BaseModel):
    valuation_currency: str
    fx_rate_used: Optional[float] = None
    fx_note: str = ""
    stock_threshold_pct: float
    sector_threshold_pct: float
    by_holding: List[HoldingAllocationItem]
    by_sector: List[SectorAllocationItem]
    warnings: List[ConcentrationWarning]
    disclaimer: str


# ── Educational Optimizer ─────────────────────────────────────────────────────

class OptimizerPortfolioPoint(BaseModel):
    expected_return_pct: float
    volatility_pct: float
    sharpe_ratio: float
    weights: Dict[str, float]


class FrontierPoint(BaseModel):
    expected_return_pct: float
    volatility_pct: float
    sharpe_ratio: float


class LookbackSensitivityItem(BaseModel):
    lookback: str
    available: bool
    data_points: int = 0
    min_variance_weights: Dict[str, float] = Field(default_factory=dict)
    max_sharpe_weights: Dict[str, float] = Field(default_factory=dict)
    note: str = ""


class PortfolioOptimizeResponse(BaseModel):
    lookback: str
    base_currency: str = "INR"
    fx_applied: bool = False
    fx_note: str = ""
    tickers: List[str]
    excluded_holdings: List[ExcludedHoldingItem] = Field(default_factory=list)
    data_points: int
    risk_free_rate_pct: float
    max_weight_pct: float
    cap_adjusted_note: str = ""
    current_portfolio: OptimizerPortfolioPoint
    min_variance: OptimizerPortfolioPoint
    max_sharpe: OptimizerPortfolioPoint
    efficient_frontier: List[FrontierPoint]
    lookback_sensitivity: List[LookbackSensitivityItem] = Field(default_factory=list)
    warning: str
    disclaimer: str


# ── Broker CSV Import (Preview -> Commit) ─────────────────────────────────────

class CsvPreviewRequest(BaseModel):
    csv_text: str = Field(..., min_length=1)
    column_mapping: Optional[Dict[str, Optional[str]]] = None
    default_exchange: Literal["NS", "BO", "NONE"] = "NS"


class CsvPreviewRow(BaseModel):
    row_number: int
    raw_symbol: str
    ticker: str
    currency: str
    quantity: Optional[float] = None
    avg_cost: Optional[float] = None
    fees: float = 0.0
    note: str = ""
    is_valid: bool
    errors: List[str] = Field(default_factory=list)
    is_duplicate: bool = False
    duplicate_reason: str = ""


class CsvPreviewResponse(BaseModel):
    detected_format: str
    headers: List[str]
    column_mapping: Dict[str, Optional[str]]
    total_rows: int
    valid_rows: int
    invalid_rows: int
    duplicate_rows: int
    rows: List[CsvPreviewRow]
    xirr_warning: str


class CsvCommitRow(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=20)
    currency: CurrencyCode = "INR"
    quantity: float = Field(..., gt=0)
    avg_cost: float = Field(..., gt=0)
    fees: float = Field(default=0.0, ge=0)
    note: Optional[str] = None

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, v: str) -> str:
        clean = v.strip().upper()
        if not TICKER_RE.match(clean):
            raise ValueError(f"Invalid ticker '{v}'.")
        return clean


class CsvCommitRequest(BaseModel):
    import_date: datetime.date
    rows: List[CsvCommitRow] = Field(..., min_length=1)
    skip_duplicates: bool = True

    @field_validator("import_date")
    @classmethod
    def validate_not_future(cls, v: datetime.date) -> datetime.date:
        if v > datetime.date.today():
            raise ValueError("Import purchase date cannot be in the future.")
        return v


class CsvCommitResponse(BaseModel):
    imported_count: int
    skipped_duplicates: int
    created_holdings: int
    xirr_warning: str


# ── JSON Backup Export / Import ───────────────────────────────────────────────

class BackupTransaction(BaseModel):
    tx_type: TxType
    tx_date: datetime.date
    quantity: float = Field(..., gt=0)
    price: float = Field(..., gt=0)
    fees: float = Field(default=0.0, ge=0)
    note: Optional[str] = None
    source: str = "manual"

    @field_validator("tx_date")
    @classmethod
    def validate_not_future(cls, v: datetime.date) -> datetime.date:
        if v > datetime.date.today():
            raise ValueError(f"Backup transaction date ({v.isoformat()}) cannot be in the future.")
        return v


class BackupHolding(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=20)
    currency: CurrencyCode = "USD"
    notes: Optional[str] = None
    transactions: List[BackupTransaction] = Field(default_factory=list)

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, v: str) -> str:
        clean = v.strip().upper()
        if not TICKER_RE.match(clean):
            raise ValueError(f"Invalid ticker '{v}'.")
        return clean


class PortfolioExportPayload(BaseModel):
    schema_version: str = "1.0"
    exported_at: str
    holdings: List[BackupHolding]


class PortfolioImportRequest(BaseModel):
    mode: Literal["replace", "merge"] = "merge"
    confirm_replace: bool = False
    holdings: List[BackupHolding]


class PortfolioImportResponse(BaseModel):
    mode: str
    holdings_processed: int
    transactions_imported: int
    duplicates_skipped: int
