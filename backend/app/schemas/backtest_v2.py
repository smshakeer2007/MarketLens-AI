"""
Phase 7 Backtester Upgrade Schemas:
  - Walk-Forward & Out-of-Sample Split
  - Parameter Sweep Heatmap (server-side hard cap 150 combos)
  - Monte Carlo Trade Bootstrap (minimum-trades guard)
  - Multi-Ticker Basket Backtest (cap 50 tickers, survivorship bias warning, progress polling)

Exact 1:1 canonical field names shared with frontend/src/types/backtestV2.ts.
"""
from __future__ import annotations

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field

from backend.app.schemas.portfolio import BacktestRequest


# ── 1. Walk-Forward & Out-of-Sample Split ─────────────────────────────────────

class WalkForwardRequest(BacktestRequest):
    mode: Literal["split", "rolling"] = Field("split", description="'split' (chronological IS/OOS) or 'rolling' (stepping windows)")
    in_sample_pct: float = Field(70.0, ge=50.0, le=85.0, description="In-sample share (%) for split mode")
    train_bars: int = Field(504, ge=90, le=1260, description="Training window trading bars for rolling mode (~504 = 2y)")
    test_bars: int = Field(126, ge=30, le=504, description="Testing window trading bars for rolling mode (~126 = 6m)")
    optimize_metric: Literal["sharpe", "cagr", "return", "profit_factor"] = Field("sharpe")
    buy_grid: List[float] = Field(default_factory=lambda: [10.0, 20.0, 30.0, 40.0])
    sell_grid: List[float] = Field(default_factory=lambda: [-30.0, -20.0, -10.0, 0.0])


class WindowMetrics(BaseModel):
    start_date: str
    end_date: str
    bars: int
    total_return_pct: float
    cagr_pct: float
    sharpe_ratio: float
    max_drawdown_pct: float
    win_rate_pct: float
    total_trades: int
    buy_and_hold_return_pct: float


class WalkForwardFold(BaseModel):
    fold_num: int
    train_start: str
    train_end: str
    test_start: str
    test_end: str
    chosen_buy_threshold: float
    chosen_sell_threshold: float
    in_sample: WindowMetrics
    out_of_sample: WindowMetrics


class WalkForwardEquityPoint(BaseModel):
    date: str
    strategy_equity: float
    buy_and_hold_equity: float
    phase: Literal["in_sample", "out_of_sample"]


class WalkForwardResponse(BaseModel):
    ticker: str
    mode: Literal["split", "rolling"]
    optimize_metric: str
    fill_rule: str
    selected_buy_threshold: Optional[float] = None
    selected_sell_threshold: Optional[float] = None
    in_sample: WindowMetrics
    out_of_sample: WindowMetrics
    sharpe_degradation: float
    cagr_degradation_pct: float
    degradation_label: str
    folds: List[WalkForwardFold] = Field(default_factory=list)
    equity_curve: List[WalkForwardEquityPoint] = Field(default_factory=list)
    leakage_note: str
    disclaimer: str


# ── 2. Parameter Sweep Heatmap (Hard Cap: 150 Combinations) ───────────────────

class SweepRequest(BacktestRequest):
    buy_thresholds: List[float] = Field(default_factory=lambda: [0.0, 10.0, 20.0, 30.0, 40.0, 50.0])
    sell_thresholds: List[float] = Field(default_factory=lambda: [-40.0, -30.0, -20.0, -10.0, 0.0])
    stop_loss_pcts: Optional[List[Optional[float]]] = Field(
        default=None,
        description="Optional list of stop-loss % values (use None for no stop) to sweep across"
    )
    metric: Literal["sharpe", "cagr", "return", "max_drawdown", "profit_factor", "win_rate"] = Field("sharpe")
    in_sample_pct: float = Field(70.0, ge=50.0, le=85.0)


class SweepCell(BaseModel):
    buy_threshold: float
    sell_threshold: float
    stop_loss_pct: Optional[float] = None
    metric_value: float
    sharpe_ratio: float
    cagr_pct: float
    total_return_pct: float
    max_drawdown_pct: float
    win_rate_pct: float
    profit_factor: float
    total_trades: int
    sufficient_trades: bool  # True when total_trades >= 10


class SweepResponse(BaseModel):
    ticker: str
    range: str
    metric: str
    fill_rule: str
    combinations_tested: int
    max_combinations_allowed: int = 150
    cached: bool = False
    runtime_ms: float = 0.0
    buy_thresholds: List[float]
    sell_thresholds: List[float]
    stop_loss_pcts: List[Optional[float]] = Field(default_factory=list)
    cells: List[SweepCell] = Field(default_factory=list)
    best_cell: Optional[SweepCell] = None
    neighbour_avg_metric: Optional[float] = None
    stability_ratio: Optional[float] = None
    best_in_sample_metric: Optional[float] = None
    best_out_of_sample_metric: Optional[float] = None
    is_vs_oos_gap: Optional[float] = None
    overfitting_warning: str
    disclaimer: str


# ── 3. Monte Carlo Trade Bootstrap ────────────────────────────────────────────

class MonteCarloRequest(BacktestRequest):
    n_runs: int = Field(1000, ge=100, le=5000, description="Number of bootstrap simulation runs")
    seed: Optional[int] = Field(None, description="Optional fixed integer RNG seed for exact reproducibility")
    min_trades: int = Field(20, ge=5, le=100, description="Minimum realized trades required for meaningful simulation")
    trade_returns_pct: Optional[List[float]] = Field(
        default=None,
        description="Optional explicit trade return % list; if omitted, runs the strategy backtest first"
    )


class MonteCarloBin(BaseModel):
    range_label: str
    min_equity: float
    max_equity: float
    count: int


class MonteCarloResponse(BaseModel):
    ticker: str
    available: bool
    message: str = ""
    n_runs: int
    seed_used: Optional[int] = None
    trades_sampled: int
    min_trades_required: int
    initial_capital: float
    final_equity_p5: Optional[float] = None
    final_equity_p50: Optional[float] = None
    final_equity_p95: Optional[float] = None
    total_return_p5_pct: Optional[float] = None
    total_return_p50_pct: Optional[float] = None
    total_return_p95_pct: Optional[float] = None
    max_drawdown_p5_pct: Optional[float] = None
    max_drawdown_p50_pct: Optional[float] = None
    max_drawdown_p95_pct: Optional[float] = None
    prob_loss_pct: Optional[float] = None
    histogram: List[MonteCarloBin] = Field(default_factory=list)
    methodology_note: str
    disclaimer: str


# ── 4. Multi-Ticker Basket Backtest (Cap: 50 Tickers) ─────────────────────────

class BasketBacktestRequest(BaseModel):
    source: Literal["custom", "watchlist", "universe"] = Field("custom")
    tickers: List[str] = Field(default_factory=list, description="Custom ticker list (used when source='custom')")
    universe_id: Optional[str] = Field(None, description="Screener universe id e.g. 'nifty50' (used when source='universe')")
    strategy: str = Field("signal_score")
    range: str = Field("2y")
    initial_capital: float = Field(100000.0, ge=100.0)
    buy_threshold: float = Field(20.0)
    sell_threshold: float = Field(-10.0)
    commission_pct: float = Field(0.001, ge=0.0, le=0.05)
    cost_model: str = Field("standard")
    fill_rule: Literal["next_open", "same_close"] = Field("next_open")
    stop_loss_type: Literal["none", "pct", "atr"] = Field("none")
    stop_loss_value: Optional[float] = Field(None, gt=0.0, le=100.0)
    take_profit_type: Literal["none", "pct", "atr"] = Field("none")
    take_profit_value: Optional[float] = Field(None, gt=0.0, le=500.0)
    trailing_stop_type: Literal["none", "pct", "atr"] = Field("none")
    trailing_stop_value: Optional[float] = Field(None, gt=0.0, le=100.0)
    sizing_mode: Literal["all_in", "fixed_fraction", "atr_risk"] = Field("all_in")
    fixed_fraction_pct: float = Field(100.0, ge=1.0, le=100.0)
    risk_per_trade_pct: float = Field(1.0, ge=0.1, le=20.0)
    atr_risk_multiple: float = Field(2.0, ge=0.5, le=10.0)
    whole_shares: bool = Field(False)
    async_job: bool = Field(False, description="Run in background and return job_id for progress polling")


class BasketTickerResult(BaseModel):
    ticker: str
    allocated_capital: float
    final_equity: float
    strategy_return_pct: float
    buy_and_hold_return_pct: float
    cagr_pct: float
    sharpe_ratio: float
    max_drawdown_pct: float
    win_rate_pct: float
    total_trades: int
    beats_buy_and_hold: bool


class BasketSkippedItem(BaseModel):
    ticker: str
    reason: str


class BasketEquityPoint(BaseModel):
    date: str
    strategy_equity: float
    buy_and_hold_equity: float
    benchmark_equity: Optional[float] = None


class BasketDispersion(BaseModel):
    best_ticker: Optional[str] = None
    best_return_pct: Optional[float] = None
    median_return_pct: Optional[float] = None
    worst_ticker: Optional[str] = None
    worst_return_pct: Optional[float] = None
    pct_beating_buy_and_hold: float = 0.0


class BasketBacktestResponse(BaseModel):
    job_id: str
    status: Literal["running", "completed", "failed"] = "completed"
    progress_done: int = 0
    progress_total: int = 0
    runtime_ms: float = 0.0
    source: str
    universe_id: Optional[str] = None
    fill_rule: str = "next_open"
    initial_capital: float
    included_count: int = 0
    skipped_count: int = 0
    aggregate_final_equity: Optional[float] = None
    aggregate_return_pct: Optional[float] = None
    aggregate_cagr_pct: Optional[float] = None
    aggregate_sharpe_ratio: Optional[float] = None
    aggregate_max_drawdown_pct: Optional[float] = None
    buy_and_hold_return_pct: Optional[float] = None
    benchmark_name: Optional[str] = None
    benchmark_return_pct: Optional[float] = None
    dispersion: Optional[BasketDispersion] = None
    per_ticker: List[BasketTickerResult] = Field(default_factory=list)
    skipped_tickers: List[BasketSkippedItem] = Field(default_factory=list)
    equity_curve: List[BasketEquityPoint] = Field(default_factory=list)
    survivorship_bias_warning: str = ""
    error: Optional[str] = None
    disclaimer: str = ""
