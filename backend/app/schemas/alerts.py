"""
Phase 4 Alerts Pydantic schemas & strict parameter validation.

One canonical field name per concept across backend DB, API, and frontend TypeScript.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


AlertType = Literal[
    "price_above",
    "price_below",
    "signal_score_cross",
    "rsi_cross",
    "golden_death_cross",
    "sma_cross",
    "week52_high_touch",
    "week52_low_touch",
    "earnings_dividend_within_days",
]

AlertStatus = Literal["active", "paused", "triggered"]

TICKER_PATTERN = re.compile(r"^[A-Z0-9^][A-Z0-9&.\-]{0,19}$")


def validate_alert_params(alert_type: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Strictly validates and normalizes alert parameters by alert_type."""
    if not isinstance(params, dict):
        raise ValueError("params must be an object.")

    if alert_type in ("price_above", "price_below"):
        if "threshold" not in params or params["threshold"] is None:
            raise ValueError(f"{alert_type} requires numeric 'threshold'.")
        try:
            thr = float(params["threshold"])
        except (TypeError, ValueError):
            raise ValueError("threshold must be a finite number.")
        if thr <= 0:
            raise ValueError("price threshold must be > 0.")
        return {"threshold": round(thr, 4)}

    if alert_type == "signal_score_cross":
        if "threshold" not in params or params["threshold"] is None:
            raise ValueError("signal_score_cross requires 'threshold' (-100 to 100).")
        try:
            thr = float(params["threshold"])
        except (TypeError, ValueError):
            raise ValueError("threshold must be numeric.")
        if thr < -100 or thr > 100:
            raise ValueError("signal_score threshold must be between -100 and 100.")
        direction = str(params.get("direction", "up")).lower()
        if direction not in ("up", "down"):
            raise ValueError("direction must be 'up' or 'down'.")
        return {"threshold": round(thr, 2), "direction": direction}

    if alert_type == "rsi_cross":
        if "level" not in params or params["level"] is None:
            raise ValueError("rsi_cross requires 'level' (1 to 99).")
        try:
            lvl = float(params["level"])
        except (TypeError, ValueError):
            raise ValueError("level must be numeric.")
        if lvl < 1 or lvl > 99:
            raise ValueError("RSI level must be between 1 and 99.")
        direction = str(params.get("direction", "down" if lvl <= 50 else "up")).lower()
        if direction not in ("up", "down"):
            raise ValueError("direction must be 'up' or 'down'.")
        return {"level": round(lvl, 2), "direction": direction}

    if alert_type == "golden_death_cross":
        cross_type = str(params.get("cross_type", "golden_cross")).lower()
        if cross_type not in ("golden_cross", "death_cross"):
            raise ValueError("cross_type must be 'golden_cross' or 'death_cross'.")
        return {"cross_type": cross_type}

    if alert_type == "sma_cross":
        try:
            period = int(params.get("sma_period", 50))
        except (TypeError, ValueError):
            raise ValueError("sma_period must be 50 or 200.")
        if period not in (50, 200):
            raise ValueError("sma_period must be 50 or 200.")
        direction = str(params.get("direction", "up")).lower()
        if direction not in ("up", "down"):
            raise ValueError("direction must be 'up' or 'down'.")
        return {"sma_period": period, "direction": direction}

    if alert_type in ("week52_high_touch", "week52_low_touch"):
        raw_tol = params.get("tolerance_pct", 1.0)
        try:
            tol = float(raw_tol)
        except (TypeError, ValueError):
            raise ValueError("tolerance_pct must be numeric.")
        if tol < 0 or tol > 15:
            raise ValueError("tolerance_pct must be between 0 and 15.")
        return {"tolerance_pct": round(tol, 2)}

    if alert_type == "earnings_dividend_within_days":
        event_kind = str(params.get("event_kind", "earnings")).lower()
        if event_kind not in ("earnings", "dividend"):
            raise ValueError("event_kind must be 'earnings' or 'dividend'.")
        try:
            days = int(params.get("days", 7))
        except (TypeError, ValueError):
            raise ValueError("days must be an integer between 1 and 60.")
        if days < 1 or days > 60:
            raise ValueError("days must be between 1 and 60.")
        return {"event_kind": event_kind, "days": days}

    raise ValueError(f"Unsupported alert_type '{alert_type}'.")


class AlertCreateRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=20)
    alert_type: AlertType
    params: Dict[str, Any] = Field(default_factory=dict)
    cooldown_minutes: int = Field(default=60, ge=0, le=10080)
    one_shot: bool = Field(default=True)
    note: Optional[str] = Field(default=None, max_length=500)

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, v: str) -> str:
        clean = v.strip().upper()
        if not TICKER_PATTERN.match(clean):
            raise ValueError(f"Invalid ticker symbol '{v}'.")
        return clean

    @model_validator(mode="after")
    def validate_params(self) -> "AlertCreateRequest":
        self.params = validate_alert_params(self.alert_type, self.params)
        return self


class AlertUpdateRequest(BaseModel):
    status: Optional[Literal["active", "paused"]] = None
    params: Optional[Dict[str, Any]] = None
    cooldown_minutes: Optional[int] = Field(default=None, ge=0, le=10080)
    one_shot: Optional[bool] = None
    note: Optional[str] = Field(default=None, max_length=500)


class AlertResponse(BaseModel):
    id: int
    ticker: str
    alert_type: AlertType
    params: Dict[str, Any]
    status: AlertStatus
    cooldown_minutes: int
    one_shot: bool
    last_state: Optional[Dict[str, Any]] = None
    note: Optional[str] = None
    created_at: str
    last_checked_at: Optional[str] = None
    last_triggered_at: Optional[str] = None


class AlertEventResponse(BaseModel):
    id: int
    alert_id: int
    ticker: str
    alert_type: str
    triggered_at: str
    message: str
    trigger_values: Dict[str, Any]
    read: bool
    delivery_status: Dict[str, Any] = Field(default_factory=dict)


class AlertEventListResponse(BaseModel):
    items: List[AlertEventResponse]
    total: int
    unread_count: int
    page: int
    page_size: int
    total_pages: int


class AlertCheckNowRequest(BaseModel):
    ignore_market_hours: bool = Field(
        default=True,
        description="Bypass market-hours gating for manual check-now verification.",
    )


class AlertTickerError(BaseModel):
    ticker: str
    reason: str


class AlertCheckNowResponse(BaseModel):
    checked_at: str
    alerts_checked: int
    events_created: int
    skipped_closed_markets: List[str] = Field(default_factory=list)
    errors: List[AlertTickerError] = Field(default_factory=list)
    events: List[AlertEventResponse] = Field(default_factory=list)


class DeliveryChannelStatus(BaseModel):
    in_app: bool = True
    telegram_configured: bool = False
    email_configured: bool = False


class AlertSchedulerStatusResponse(BaseModel):
    scheduler_enabled: bool
    scheduler_running: bool
    check_interval_minutes: int
    last_cycle_at: Optional[str] = None
    next_cycle_at: Optional[str] = None
    last_cycle_alerts_checked: int = 0
    last_cycle_events_created: int = 0
    last_cycle_errors: List[AlertTickerError] = Field(default_factory=list)
    active_alerts_count: int = 0
    unread_events_count: int = 0
    channels: DeliveryChannelStatus
    market_hours_note: str
    disclaimer: str
