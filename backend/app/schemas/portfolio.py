from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional, Literal
from datetime import datetime

class CompareRequest(BaseModel):
    tickers: List[str] = Field(..., min_length=2, max_length=5, description="List of 2 to 5 stock ticker symbols")
    range: str = Field("1y", description="Historical range: 1m, 3m, 6m, 1y, 2y, 5y")

class StockMetric(BaseModel):
    ticker: str
    name: str
    current_price: float
    change_percent: float
    total_return_pct: float
    annualized_volatility_pct: float
    sharpe_ratio: float
    risk_free_rate_used: Optional[float] = None
    max_drawdown_pct: float
    beta: float
    var_95_pct: float
    signal_score: float
    signal_category: str

class CorrelationPair(BaseModel):
    stock_a: str
    stock_b: str
    correlation: float

class CompareResponse(BaseModel):
    tickers: List[str]
    benchmark: str
    benchmark_risk_free_rate: Optional[float] = None
    normalized_series: List[Dict[str, Any]]
    metrics: List[StockMetric]
    correlation_matrix: Dict[str, Dict[str, float]]
    correlation_pairs: List[CorrelationPair]

class BacktestRequest(BaseModel):
    ticker: str = Field(..., description="Stock ticker symbol (e.g. AAPL, RELIANCE.NS)")
    strategy: str = Field("signal_score", description="Strategy type: signal_score or sma_cross")
    range: str = Field("2y", description="Historical range: 6m, 1y, 2y, 3y, 5y, max")
    initial_capital: float = Field(10000.0, ge=100.0, description="Initial investment capital")
    buy_threshold: float = Field(20.0, description="Signal score threshold to initiate long position")
    sell_threshold: float = Field(-10.0, description="Signal score threshold to exit long position")
    commission_pct: float = Field(0.001, ge=0.0, le=0.05, description="Slippage and commission per trade (0.001 = 0.1%)")
    cost_model: str = Field("standard", description="Cost model: 'standard' (flat commission) or 'india_realistic' (STT + Stamp Duty + GST + SEBI + DP charges)")
    # Phase 7: Execution realism, risk exits & position sizing
    fill_rule: Literal["next_open", "same_close"] = Field(
        "next_open",
        description="Fill timing: 'next_open' (default, signal at day T close executes at day T+1 open) or 'same_close' (legacy optimistic mode)"
    )
    stop_loss_type: Literal["none", "pct", "atr"] = Field("none", description="Stop-loss mode: none, pct, or atr")
    stop_loss_value: Optional[float] = Field(None, gt=0.0, le=100.0, description="Stop-loss distance (% or ATR multiple)")
    take_profit_type: Literal["none", "pct", "atr"] = Field("none", description="Take-profit mode: none, pct, or atr")
    take_profit_value: Optional[float] = Field(None, gt=0.0, le=500.0, description="Take-profit distance (% or ATR multiple)")
    trailing_stop_type: Literal["none", "pct", "atr"] = Field("none", description="Trailing stop mode: none, pct, or atr")
    trailing_stop_value: Optional[float] = Field(None, gt=0.0, le=100.0, description="Trailing stop distance (% or ATR multiple)")
    sizing_mode: Literal["all_in", "fixed_fraction", "atr_risk"] = Field(
        "all_in",
        description="Position sizing: 'all_in', 'fixed_fraction', or 'atr_risk' (volatility-targeted)"
    )
    fixed_fraction_pct: float = Field(100.0, ge=1.0, le=100.0, description="Percent of cash allocated per trade in fixed_fraction mode")
    risk_per_trade_pct: float = Field(1.0, ge=0.1, le=20.0, description="Percent of equity risked per trade in atr_risk mode")
    atr_risk_multiple: float = Field(2.0, ge=0.5, le=10.0, description="Fallback ATR stop distance multiplier for atr_risk sizing if stop_loss is off")
    whole_shares: bool = Field(False, description="Enforce whole-share rounding (always enabled for fixed_fraction and atr_risk)")


class MonthlyReturnRow(BaseModel):
    year: int
    months: Dict[str, Optional[float]] = Field(default_factory=dict)  # "Jan".."Dec" -> % or None
    ytd_pct: Optional[float] = None


class TradeLog(BaseModel):
    trade_num: int
    signal_date: Optional[str] = None
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    shares: float
    pnl: float
    return_pct: float
    holding_days: int
    exit_reason: str
    commission_paid: Optional[float] = 0.0
    stop_price: Optional[float] = None
    target_price: Optional[float] = None
    gap_filled: bool = False


class EquityPoint(BaseModel):
    date: str
    strategy_equity: float
    buy_and_hold_equity: float
    benchmark_equity: Optional[float] = None
    drawdown_pct: float = 0.0
    buy_and_hold_drawdown_pct: float = 0.0
    close: float
    signal_score: Optional[float] = None
    in_position: bool


class BacktestSummary(BaseModel):
    initial_capital: float
    final_strategy_value: float
    final_buy_and_hold_value: float
    strategy_return_pct: float
    buy_and_hold_return_pct: float
    strategy_cagr_pct: float
    buy_and_hold_cagr_pct: float
    strategy_max_drawdown_pct: float
    buy_and_hold_max_drawdown_pct: float
    strategy_sharpe_ratio: float
    buy_and_hold_sharpe_ratio: float
    strategy_annualized_volatility_pct: float
    benchmark_name: Optional[str] = None
    benchmark_return_pct: Optional[float] = None
    benchmark_cagr_pct: Optional[float] = None
    benchmark_sharpe_ratio: Optional[float] = None
    benchmark_max_drawdown_pct: Optional[float] = None
    risk_free_rate_used: Optional[float] = None
    cost_model_used: Optional[str] = "standard"
    total_commissions_paid: Optional[float] = 0.0
    gross_strategy_return_pct: float = 0.0
    cost_impact_pct: float = 0.0
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate_pct: float
    profit_factor: float
    avg_trade_return_pct: float
    # Phase 7 extended statistics & realism metadata
    fill_rule: str = "next_open"
    price_adjustment_note: str = "Split- and dividend-adjusted daily OHLCV prices (yfinance auto_adjust=True)."
    sizing_mode: str = "all_in"
    avg_win_pct: Optional[float] = None
    avg_loss_pct: Optional[float] = None
    expectancy_pct: Optional[float] = None
    longest_losing_streak: int = 0
    avg_holding_days: float = 0.0
    exposure_pct: float = 0.0
    min_trades_warning: str = ""
    same_bar_assumption_note: str = ""


class BacktestResponse(BaseModel):
    ticker: str
    strategy: str
    range: str
    summary: BacktestSummary
    equity_curve: List[EquityPoint]
    trades: List[TradeLog]
    monthly_returns: List[MonthlyReturnRow] = Field(default_factory=list)
    disclaimer: str = ""

class WatchlistAddRequest(BaseModel):
    ticker: str = Field(..., description="Stock ticker symbol")
    company_name: Optional[str] = None
    exchange: Optional[str] = None
    notes: Optional[str] = None

class WatchlistItemResponse(BaseModel):
    id: int
    ticker: str
    company_name: Optional[str] = None
    exchange: Optional[str] = None
    added_at: datetime
    notes: Optional[str] = None
    current_price: Optional[float] = None
    change_percent: Optional[float] = None
    signal_score: Optional[float] = None
    signal_category: Optional[str] = None
