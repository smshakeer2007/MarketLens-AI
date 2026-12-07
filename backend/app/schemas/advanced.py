"""
Phase 6 Advanced Analysis Pydantic Schemas.
Canonical field names shared 1:1 with frontend/src/types/advanced.ts.
"""
from __future__ import annotations

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


# ── 1. Advanced Chart Indicators ──────────────────────────────────────────────

class SupertrendPoint(BaseModel):
    time: str
    value: Optional[float] = None
    direction: int  # +1 bullish (uptrend), -1 bearish (downtrend)
    upper_band: Optional[float] = None
    lower_band: Optional[float] = None


class SupertrendResponse(BaseModel):
    atr_period: int
    multiplier: float
    current_direction: Literal["bullish", "bearish", "unknown"]
    series: List[SupertrendPoint] = Field(default_factory=list)


class SarPoint(BaseModel):
    time: str
    value: float
    trend: int  # +1 bullish (dot below price), -1 bearish (dot above price)


class ParabolicSarResponse(BaseModel):
    step: float
    max_step: float
    current_trend: Literal["bullish", "bearish", "unknown"]
    series: List[SarPoint] = Field(default_factory=list)


class IchimokuPoint(BaseModel):
    time: str
    tenkan_sen: Optional[float] = None
    kijun_sen: Optional[float] = None
    senkou_span_a: Optional[float] = None
    senkou_span_b: Optional[float] = None
    chikou_span: Optional[float] = None
    is_future: bool = False


class IchimokuResponse(BaseModel):
    tenkan_period: int = 9
    kijun_period: int = 26
    senkou_b_period: int = 52
    displacement: int = 26
    cloud_state: Literal["above_cloud", "inside_cloud", "below_cloud", "insufficient_data"]
    series: List[IchimokuPoint] = Field(default_factory=list)


class ObvPoint(BaseModel):
    time: str
    value: float


class VwapPoint(BaseModel):
    time: str
    value: Optional[float] = None


class VwapResponse(BaseModel):
    anchor_date: str
    anchor_label: str
    anchored_vwap: List[VwapPoint] = Field(default_factory=list)
    rolling_vwap_20: List[VwapPoint] = Field(default_factory=list)
    rolling_vwap_50: List[VwapPoint] = Field(default_factory=list)
    note: str


class FibonacciLevel(BaseModel):
    ratio_pct: float
    price: float


class FibonacciResponse(BaseModel):
    available: bool
    direction: Literal["uptrend", "downtrend", "unavailable"]
    swing_window_bars: int
    swing_high_date: Optional[str] = None
    swing_high_price: Optional[float] = None
    swing_low_date: Optional[str] = None
    swing_low_price: Optional[float] = None
    levels: List[FibonacciLevel] = Field(default_factory=list)
    note: str = ""


class SupportResistanceZone(BaseModel):
    kind: Literal["support", "resistance"]
    low_price: float
    high_price: float
    mid_price: float
    touch_count: int
    last_touch_date: str
    distance_pct: float


class SupportResistanceResponse(BaseModel):
    pivot_window: int
    tolerance_pct: float
    current_price: Optional[float] = None
    zones: List[SupportResistanceZone] = Field(default_factory=list)
    heuristic_note: str


class AdvancedIndicatorsResponse(BaseModel):
    ticker: str
    range: str
    interval: str
    data_points: int
    supertrend: SupertrendResponse
    parabolic_sar: ParabolicSarResponse
    ichimoku: IchimokuResponse
    obv: List[ObvPoint] = Field(default_factory=list)
    vwap: VwapResponse
    fibonacci: FibonacciResponse
    support_resistance: SupportResistanceResponse
    disclaimer: str


# ── 2. Multi-Timeframe Summary ────────────────────────────────────────────────

class TimeframeSummary(BaseModel):
    timeframe: Literal["daily", "weekly", "monthly"]
    label: str
    available: bool
    bars_count: int
    last_bar_date: Optional[str] = None
    close: Optional[float] = None
    trend_state: str
    rsi_14: Optional[float] = None
    macd_state: str
    price_vs_sma50_pct: Optional[float] = None
    price_vs_sma200_pct: Optional[float] = None
    signal_score: Optional[float] = None
    signal_label: str = "Not enough history"
    is_provisional: bool = False
    as_of: Optional[str] = None
    note: str = ""


class MultiTimeframeResponse(BaseModel):
    ticker: str
    source_bars_daily: int
    timeframes: List[TimeframeSummary] = Field(default_factory=list)
    agreement_summary: str
    bullish_count: int
    bearish_count: int
    available_count: int
    methodology_note: str


# ── 3. Seasonality ────────────────────────────────────────────────────────────

class SeasonalityBucket(BaseModel):
    key: int
    label: str
    avg_return_pct: Optional[float] = None
    median_return_pct: Optional[float] = None
    win_rate_pct: Optional[float] = None
    sample_count: int
    sufficient_samples: bool


class SeasonalityResponse(BaseModel):
    ticker: str
    history_start: Optional[str] = None
    history_end: Optional[str] = None
    years_covered: float = 0.0
    min_samples: int = 5
    monthly: List[SeasonalityBucket] = Field(default_factory=list)
    weekday: List[SeasonalityBucket] = Field(default_factory=list)
    disclaimer: str


# ── 4. Market Context ─────────────────────────────────────────────────────────

class MarketContextItem(BaseModel):
    symbol: str
    name: str
    market: Literal["india", "us"]
    kind: Literal["volatility", "index"]
    available: bool
    last_date: Optional[str] = None
    level: Optional[float] = None
    change_1d_pct: Optional[float] = None
    change_1m_pct: Optional[float] = None
    vs_sma50_pct: Optional[float] = None
    vs_sma200_pct: Optional[float] = None
    vix_1y_percentile: Optional[float] = None
    vix_regime_label: Optional[str] = None


class MarketContextResponse(BaseModel):
    last_refreshed: str
    items: List[MarketContextItem] = Field(default_factory=list)
    note: str
