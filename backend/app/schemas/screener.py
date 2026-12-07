"""
Phase 3 Screener Pydantic schemas & strict filter whitelist.

One canonical field name per concept across DB, backend API, and frontend TS.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union
from pydantic import BaseModel, Field, field_validator, model_validator


FilterOperator = Literal["gt", "lt", "between", "eq"]
SortDirection = Literal["asc", "desc"]


# Canonical field registry: single source of truth for validation & UI builder
SCREENER_FIELD_SPECS: Dict[str, Dict[str, Any]] = {
    "price": {
        "field": "price", "label": "Price", "type": "number", "unit": "",
        "category": "price", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "change_pct_1d": {
        "field": "change_pct_1d", "label": "1D Change %", "type": "number", "unit": "%",
        "category": "price", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "signal_score": {
        "field": "signal_score", "label": "Signal Score", "type": "number", "unit": "",
        "category": "technical", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "rsi_14": {
        "field": "rsi_14", "label": "RSI (14)", "type": "number", "unit": "",
        "category": "technical", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "price_vs_sma50_pct": {
        "field": "price_vs_sma50_pct", "label": "Price vs SMA 50", "type": "number", "unit": "%",
        "category": "technical", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "price_vs_sma200_pct": {
        "field": "price_vs_sma200_pct", "label": "Price vs SMA 200", "type": "number", "unit": "%",
        "category": "technical", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "cross_signal": {
        "field": "cross_signal", "label": "50/200 Cross (20d)", "type": "string", "unit": "",
        "category": "technical", "allowed_operators": ["eq"],
        "options": ["golden_cross", "death_cross", "none"],
    },
    "pct_from_52w_high": {
        "field": "pct_from_52w_high", "label": "% from 52W High", "type": "number", "unit": "%",
        "category": "technical", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "pct_from_52w_low": {
        "field": "pct_from_52w_low", "label": "% from 52W Low", "type": "number", "unit": "%",
        "category": "technical", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "volume_spike_ratio": {
        "field": "volume_spike_ratio", "label": "Volume Spike Ratio", "type": "number", "unit": "x",
        "category": "technical", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "pe_ratio": {
        "field": "pe_ratio", "label": "Trailing P/E", "type": "number", "unit": "x",
        "category": "fundamental", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "pb_ratio": {
        "field": "pb_ratio", "label": "Price / Book", "type": "number", "unit": "x",
        "category": "fundamental", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "roe": {
        "field": "roe", "label": "ROE", "type": "number", "unit": "%",
        "category": "fundamental", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "debt_to_equity": {
        "field": "debt_to_equity", "label": "Debt / Equity", "type": "number", "unit": "x",
        "category": "fundamental", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "market_cap": {
        "field": "market_cap", "label": "Market Cap", "type": "number", "unit": "",
        "category": "fundamental", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "dividend_yield": {
        "field": "dividend_yield", "label": "Dividend Yield", "type": "number", "unit": "%",
        "category": "fundamental", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "revenue_growth": {
        "field": "revenue_growth", "label": "Revenue Growth", "type": "number", "unit": "%",
        "category": "fundamental", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "profit_growth": {
        "field": "profit_growth", "label": "Profit Growth", "type": "number", "unit": "%",
        "category": "fundamental", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "fundamental_score": {
        "field": "fundamental_score", "label": "Fundamental Score", "type": "number", "unit": "",
        "category": "fundamental", "allowed_operators": ["gt", "lt", "between", "eq"],
    },
    "sector": {
        "field": "sector", "label": "Sector", "type": "string", "unit": "",
        "category": "profile", "allowed_operators": ["eq"],
    },
}

ALLOWED_SORT_FIELDS = frozenset(list(SCREENER_FIELD_SPECS.keys()) + ["ticker", "company_name"])


class ScreenerFieldSpec(BaseModel):
    field: str
    label: str
    type: Literal["number", "string"]
    unit: str = ""
    category: str
    allowed_operators: List[FilterOperator]
    options: Optional[List[str]] = None


class ScreenerFilter(BaseModel):
    field: str
    operator: FilterOperator
    value: Optional[Union[float, str]] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None

    @field_validator("field")
    @classmethod
    def validate_field_whitelist(cls, v: str) -> str:
        if v not in SCREENER_FIELD_SPECS:
            allowed = ", ".join(sorted(SCREENER_FIELD_SPECS.keys()))
            raise ValueError(f"Unknown screener field '{v}'. Allowed fields: {allowed}")
        return v

    @model_validator(mode="after")
    def validate_operator_and_values(self) -> "ScreenerFilter":
        spec = SCREENER_FIELD_SPECS[self.field]
        if self.operator not in spec["allowed_operators"]:
            raise ValueError(
                f"Operator '{self.operator}' is not allowed for field '{self.field}'. "
                f"Allowed: {spec['allowed_operators']}"
            )

        if self.operator == "between":
            if self.min_value is None or self.max_value is None:
                raise ValueError(f"Operator 'between' on '{self.field}' requires both min_value and max_value.")
            if self.min_value > self.max_value:
                raise ValueError(f"min_value ({self.min_value}) must be <= max_value ({self.max_value}).")
        else:
            if self.value is None or (isinstance(self.value, str) and not self.value.strip()):
                raise ValueError(f"Operator '{self.operator}' on '{self.field}' requires a non-empty value.")
            if spec["type"] == "number":
                if isinstance(self.value, bool):
                    raise ValueError(f"Numeric field '{self.field}' cannot accept a boolean.")
                try:
                    self.value = float(self.value)
                except (TypeError, ValueError):
                    raise ValueError(f"Field '{self.field}' requires a numeric value, got {self.value!r}.")
            else:
                self.value = str(self.value).strip()
                if "options" in spec and self.value not in spec["options"]:
                    raise ValueError(
                        f"Invalid value '{self.value}' for '{self.field}'. Allowed: {spec['options']}"
                    )
        return self


class ScreenerQueryRequest(BaseModel):
    universe: str = Field(default="nifty50", description="Universe ID (e.g., nifty50, nifty_next50, india_mid_small, us_largecap)")
    filters: List[ScreenerFilter] = Field(default_factory=list)
    sort_by: str = Field(default="fundamental_score")
    sort_dir: SortDirection = Field(default="desc")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)

    @field_validator("sort_by")
    @classmethod
    def validate_sort_field(cls, v: str) -> str:
        if v not in ALLOWED_SORT_FIELDS:
            raise ValueError(f"Unsupported sort_by field '{v}'.")
        return v


class ScreenerStockRow(BaseModel):
    ticker: str
    company_name: str
    sector: Optional[str] = None
    industry: Optional[str] = None
    market: str
    currency: str
    is_financial_sector: bool = False

    price: Optional[float] = None
    change_pct_1d: Optional[float] = None
    signal_score: Optional[float] = None
    live_signal_score: Optional[float] = None
    score_basis: str = "completed"
    rsi_14: Optional[float] = None
    price_vs_sma50_pct: Optional[float] = None
    price_vs_sma200_pct: Optional[float] = None
    cross_signal: Optional[str] = None
    cross_days_ago: Optional[int] = None
    pct_from_52w_high: Optional[float] = None
    pct_from_52w_low: Optional[float] = None
    volume_spike_ratio: Optional[float] = None

    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    roe: Optional[float] = None
    debt_to_equity: Optional[float] = None
    market_cap: Optional[float] = None
    dividend_yield: Optional[float] = None
    revenue_growth: Optional[float] = None
    profit_growth: Optional[float] = None
    fundamental_score: Optional[float] = None
    earnings_quality_warning: bool = False
    earnings_quality_note: Optional[str] = None
    is_provisional: bool = False
    as_of: Optional[str] = None

    updated_at: str


class ScreenerQueryResponse(BaseModel):
    universe: str
    universe_name: str
    universe_size: int
    as_of: Optional[str] = None
    constituent_note: Optional[str] = None
    snapshot_updated_at: Optional[str] = None
    snapshot_stale: bool = False
    score_basis: str = "completed"
    refresh_in_progress: bool = False
    total_scanned: int
    total_matched: int
    missing_data_excluded_count: int
    missing_by_field: Dict[str, int] = Field(default_factory=dict)
    page: int
    page_size: int
    total_pages: int
    applied_filters: List[ScreenerFilter]
    items: List[ScreenerStockRow]
    disclaimer: str


class ScreenerPreset(BaseModel):
    id: str
    name: str
    description: str
    filters: List[ScreenerFilter]


class ScreenerUniverseInfo(BaseModel):
    id: str
    name: str
    market: str
    description: str
    count: int
    as_of: Optional[str] = None
    constituent_note: Optional[str] = None
    verified_at: str
    snapshot_count: int = 0
    snapshot_updated_at: Optional[str] = None
    snapshot_stale: bool = True


class ScreenerRefreshRequest(BaseModel):
    universe: str = Field(default="nifty50")


class ScreenerFailureItem(BaseModel):
    ticker: str
    reason: str


class ScreenerStatusResponse(BaseModel):
    universe: str
    universe_name: str
    status: Literal["idle", "running", "completed", "failed"]
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    total_tickers: int = 0
    processed_tickers: int = 0
    succeeded_tickers: int = 0
    failed_tickers: int = 0
    progress_pct: float = 0.0
    duration_seconds: Optional[float] = None
    snapshot_count: int = 0
    snapshot_updated_at: Optional[str] = None
    snapshot_stale: bool = True
    failures: List[ScreenerFailureItem] = Field(default_factory=list)


class ScreenerNLRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)


class ScreenerNLResponse(BaseModel):
    query: str
    filters: List[ScreenerFilter]
    parser_mode: Literal["gemini", "fallback"]
    parser_note: str
    rejected_clauses: List[str] = Field(default_factory=list)
