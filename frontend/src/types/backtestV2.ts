/**
 * Phase 7 Backtester Upgrade TypeScript types.
 * Exact 1:1 canonical field names matching backend/app/schemas/backtest_v2.py & portfolio.py.
 */

export type FillRule = 'next_open' | 'same_close';
export type RiskExitType = 'none' | 'pct' | 'atr';
export type SizingMode = 'all_in' | 'fixed_fraction' | 'atr_risk';
export type CostModel = 'standard' | 'india_realistic';

export interface BacktestRequestV2 {
  ticker: string;
  strategy: string;
  range: string;
  initial_capital: number;
  buy_threshold: number;
  sell_threshold: number;
  commission_pct: number;
  cost_model: CostModel;
  fill_rule: FillRule;
  stop_loss_type: RiskExitType;
  stop_loss_value?: number | null;
  take_profit_type: RiskExitType;
  take_profit_value?: number | null;
  trailing_stop_type: RiskExitType;
  trailing_stop_value?: number | null;
  sizing_mode: SizingMode;
  fixed_fraction_pct: number;
  risk_per_trade_pct: number;
  atr_risk_multiple: number;
  whole_shares: boolean;
}

export interface WindowMetrics {
  start_date: string;
  end_date: string;
  bars: number;
  total_return_pct: number;
  cagr_pct: number;
  sharpe_ratio: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  total_trades: number;
  buy_and_hold_return_pct: number;
}

export interface WalkForwardFold {
  fold_num: number;
  train_start: string;
  train_end: string;
  test_start: string;
  test_end: string;
  chosen_buy_threshold: number;
  chosen_sell_threshold: number;
  in_sample: WindowMetrics;
  out_of_sample: WindowMetrics;
}

export interface WalkForwardEquityPoint {
  date: string;
  strategy_equity: number;
  buy_and_hold_equity: number;
  phase: 'in_sample' | 'out_of_sample';
}

export interface WalkForwardRequest extends BacktestRequestV2 {
  mode: 'split' | 'rolling';
  in_sample_pct: number;
  train_bars: number;
  test_bars: number;
  optimize_metric: 'sharpe' | 'cagr' | 'return' | 'profit_factor';
  buy_grid: number[];
  sell_grid: number[];
}

export interface WalkForwardResponse {
  ticker: string;
  mode: 'split' | 'rolling';
  optimize_metric: string;
  fill_rule: string;
  selected_buy_threshold: number | null;
  selected_sell_threshold: number | null;
  in_sample: WindowMetrics;
  out_of_sample: WindowMetrics;
  sharpe_degradation: number;
  cagr_degradation_pct: number;
  degradation_label: string;
  folds: WalkForwardFold[];
  equity_curve: WalkForwardEquityPoint[];
  leakage_note: string;
  disclaimer: string;
}

export type SweepMetric = 'sharpe' | 'cagr' | 'return' | 'max_drawdown' | 'profit_factor' | 'win_rate';

export interface SweepRequest extends BacktestRequestV2 {
  buy_thresholds: number[];
  sell_thresholds: number[];
  stop_loss_pcts?: Array<number | null> | null;
  metric: SweepMetric;
  in_sample_pct: number;
}

export interface SweepCell {
  buy_threshold: number;
  sell_threshold: number;
  stop_loss_pct: number | null;
  metric_value: number;
  sharpe_ratio: number;
  cagr_pct: number;
  total_return_pct: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  profit_factor: number;
  total_trades: number;
  sufficient_trades: boolean;
}

export interface SweepResponse {
  ticker: string;
  range: string;
  metric: string;
  fill_rule: string;
  combinations_tested: number;
  max_combinations_allowed: number;
  cached: boolean;
  runtime_ms: number;
  buy_thresholds: number[];
  sell_thresholds: number[];
  stop_loss_pcts: Array<number | null>;
  cells: SweepCell[];
  best_cell: SweepCell | null;
  neighbour_avg_metric: number | null;
  stability_ratio: number | null;
  best_in_sample_metric: number | null;
  best_out_of_sample_metric: number | null;
  is_vs_oos_gap: number | null;
  overfitting_warning: string;
  disclaimer: string;
}

export interface MonteCarloRequest extends BacktestRequestV2 {
  n_runs: number;
  seed?: number | null;
  min_trades: number;
  trade_returns_pct?: number[] | null;
}

export interface MonteCarloBin {
  range_label: string;
  min_equity: number;
  max_equity: number;
  count: number;
}

export interface MonteCarloResponse {
  ticker: string;
  available: boolean;
  message: string;
  n_runs: number;
  seed_used: number | null;
  trades_sampled: number;
  min_trades_required: number;
  initial_capital: number;
  final_equity_p5: number | null;
  final_equity_p50: number | null;
  final_equity_p95: number | null;
  total_return_p5_pct: number | null;
  total_return_p50_pct: number | null;
  total_return_p95_pct: number | null;
  max_drawdown_p5_pct: number | null;
  max_drawdown_p50_pct: number | null;
  max_drawdown_p95_pct: number | null;
  prob_loss_pct: number | null;
  histogram: MonteCarloBin[];
  methodology_note: string;
  disclaimer: string;
}

export interface BasketBacktestRequest {
  source: 'custom' | 'watchlist' | 'universe';
  tickers: string[];
  universe_id?: string | null;
  strategy: string;
  range: string;
  initial_capital: number;
  buy_threshold: number;
  sell_threshold: number;
  commission_pct: number;
  cost_model: CostModel;
  fill_rule: FillRule;
  stop_loss_type: RiskExitType;
  stop_loss_value?: number | null;
  take_profit_type: RiskExitType;
  take_profit_value?: number | null;
  trailing_stop_type: RiskExitType;
  trailing_stop_value?: number | null;
  sizing_mode: SizingMode;
  fixed_fraction_pct: number;
  risk_per_trade_pct: number;
  atr_risk_multiple: number;
  whole_shares: boolean;
  async_job: boolean;
}

export interface BasketTickerResult {
  ticker: string;
  allocated_capital: number;
  final_equity: number;
  strategy_return_pct: number;
  buy_and_hold_return_pct: number;
  cagr_pct: number;
  sharpe_ratio: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  total_trades: number;
  beats_buy_and_hold: boolean;
}

export interface BasketSkippedItem {
  ticker: string;
  reason: string;
}

export interface BasketEquityPoint {
  date: string;
  strategy_equity: number;
  buy_and_hold_equity: number;
  benchmark_equity: number | null;
}

export interface BasketDispersion {
  best_ticker: string | null;
  best_return_pct: number | null;
  median_return_pct: number | null;
  worst_ticker: string | null;
  worst_return_pct: number | null;
  pct_beating_buy_and_hold: number;
}

export interface BasketBacktestResponse {
  job_id: string;
  status: 'running' | 'completed' | 'failed';
  progress_done: number;
  progress_total: number;
  runtime_ms: number;
  source: string;
  universe_id: string | null;
  fill_rule: string;
  initial_capital: number;
  included_count: number;
  skipped_count: number;
  aggregate_final_equity: number | null;
  aggregate_return_pct: number | null;
  aggregate_cagr_pct: number | null;
  aggregate_sharpe_ratio: number | null;
  aggregate_max_drawdown_pct: number | null;
  buy_and_hold_return_pct: number | null;
  benchmark_name: string | null;
  benchmark_return_pct: number | null;
  dispersion: BasketDispersion | null;
  per_ticker: BasketTickerResult[];
  skipped_tickers: BasketSkippedItem[];
  equity_curve: BasketEquityPoint[];
  survivorship_bias_warning: string;
  error: string | null;
  disclaimer: string;
}
