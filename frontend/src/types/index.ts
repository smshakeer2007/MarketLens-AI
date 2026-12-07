export interface StockSearchItem {
  ticker: string;
  name: string;
  exchange?: string;
  category?: string;
}

export interface TickerInfo {
  ticker: string;
  name: string;
  exchange?: string;
  currency?: string;
  current_price?: number;
  previous_close?: number;
  change?: number;
  change_percent?: number;
  market_cap?: number;
  fifty_two_week_high?: number;
  fifty_two_week_low?: number;
  volume?: number;
  average_volume?: number;
  sector?: string;
  industry?: string;
  description?: string;
  is_stale?: boolean;
  as_of?: string | null;
}

export interface OHLCVBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface StockHistoryResponse {
  ticker: string;
  range: string;
  interval: string;
  total_bars: number;
  bars: OHLCVBar[];
  is_stale?: boolean;
  as_of?: string | null;
  disclaimer: string;
}

export interface PivotLevels {
  pivot: number;
  r1: number;
  r2: number;
  r3: number;
  s1: number;
  s2: number;
  s3: number;
}

export interface IndicatorSnapshot {
  close: number;
  sma_20: number;
  sma_50: number;
  sma_200: number;
  ema_20: number;
  ema_50: number;
  ema_200: number;
  rsi_14: number;
  macd: number;
  macd_signal: number;
  macd_hist: number;
  stoch_k: number;
  stoch_d: number;
  bb_upper: number;
  bb_middle: number;
  bb_lower: number;
  bb_percent_b: number;
  atr_14: number;
  adx: number;
  plus_di: number;
  minus_di: number;
  linear_regression_slope_pct: number;
  return_1d_pct: number;
  return_1w_pct: number;
  return_1m_pct: number;
  annualized_volatility_pct: number;
  pivots: PivotLevels;
}

export interface IndicatorTimeSeriesPoint {
  date: string;
  close: number;
  sma_20?: number | null;
  sma_50?: number | null;
  sma_200?: number | null;
  ema_20?: number | null;
  ema_50?: number | null;
  ema_200?: number | null;
  bb_upper?: number | null;
  bb_middle?: number | null;
  bb_lower?: number | null;
  rsi_14?: number | null;
  macd?: number | null;
  macd_signal?: number | null;
  macd_hist?: number | null;
  stoch_k?: number | null;
  stoch_d?: number | null;
  adx?: number | null;
}

export interface IndicatorsResponse {
  ticker: string;
  snapshot: IndicatorSnapshot;
  series: IndicatorTimeSeriesPoint[];
  disclaimer: string;
}

export interface CandlestickPatternItem {
  date: string;
  name: string;
  type: 'bullish' | 'bearish' | 'neutral';
  description: string;
  reliability: string;
}

export interface SignalComponent {
  name: string;
  category: string;
  weight: number;
  score: number;
  reason: string;
}

export interface SignalScoreResult {
  score: number;
  category: string;
  badge_color: string;
  components: SignalComponent[];
  total_weight: number;
  is_provisional?: boolean;
  as_of?: string | null;
}

export interface MAAlignment {
  above_sma20: boolean;
  above_sma50: boolean;
  above_sma200: boolean;
  golden_alignment: boolean;
}

export interface CrossEvent {
  type: string;
  label: string;
  description: string;
}

export interface TrendClassification {
  primary_trend: string;
  trend_strength: string;
  adx_value: number;
  is_trending: boolean;
  linear_regression_slope_pct: number;
  cross_event?: CrossEvent | null;
  breakout: string;
  breakout_description: string;
  ma_alignment: MAAlignment;
}

export interface TrendResponse {
  ticker: string;
  classification: TrendClassification;
  signal_score: SignalScoreResult;
  candlestick_patterns: CandlestickPatternItem[];
  is_provisional?: boolean;
  is_stale?: boolean;
  as_of?: string | null;
  bars_mode?: 'live' | 'completed';
  disclaimer: string;
}

export interface ForecastPoint {
  date: string;
  predicted_price: number;
  lower_80: number;
  upper_80: number;
  lower_95: number;
  upper_95: number;
}

export interface ModelMetrics {
  mae: number;
  rmse: number;
  mape: number;
  directional_accuracy_pct: number;
  naive_rmse: number;
  beats_baseline: boolean;
  reliability_rating: string;
  reliability_description: string;
}

export interface PredictResponse {
  ticker: string;
  model_name: string;
  horizon_days: number;
  current_price: number;
  forecast_points: ForecastPoint[];
  metrics: ModelMetrics;
  disclaimer: string;
}

// Phase 5 Sentiment & AI Insights Interfaces
export interface SentimentArticle {
  title: string;
  link: string;
  publisher: string;
  date: string;
  score: number;
  sentiment: string;
}

export interface SentimentDistribution {
  bullish_pct: number;
  neutral_pct: number;
  bearish_pct: number;
  total_articles: number;
}

export interface StockSentimentResponse {
  ticker: string;
  overall_sentiment: string;
  sentiment_score: number;
  distribution: SentimentDistribution;
  articles: SentimentArticle[];
  disclaimer: string;
}

export interface StockInsightsResponse {
  ticker: string;
  executive_summary: string;
  trend_assessment: string;
  bullish_factors: string[];
  bearish_factors: string[];
  volatility_risk: string;
  technical_indicator_verdict: string;
  grounding_metrics: Record<string, any>;
  disclaimer: string;
}

// Phase 6 Compare, Risk Metrics & Backtester Interfaces
export interface StockMetric {
  ticker: string;
  name: string;
  current_price: number;
  change_percent: number;
  total_return_pct: number;
  annualized_volatility_pct: number;
  sharpe_ratio: number;
  risk_free_rate_used?: number;
  max_drawdown_pct: number;
  beta: number;
  var_95_pct: number;
  signal_score: number;
  signal_category: string;
}

export interface CorrelationPair {
  stock_a: string;
  stock_b: string;
  correlation: number;
}

export interface CompareResponse {
  tickers: string[];
  benchmark: string;
  benchmark_risk_free_rate?: number;
  normalized_series: Array<Record<string, any>>;
  metrics: StockMetric[];
  correlation_matrix: Record<string, Record<string, number>>;
  correlation_pairs: CorrelationPair[];
}

export interface MonthlyReturnRow {
  year: number;
  months: Record<string, number | null>;
  ytd_pct: number | null;
}

export interface TradeLog {
  trade_num: number;
  signal_date?: string | null;
  entry_date: string;
  exit_date: string;
  entry_price: number;
  exit_price: number;
  shares: number;
  pnl: number;
  return_pct: number;
  holding_days: number;
  exit_reason: string;
  commission_paid?: number;
  stop_price?: number | null;
  target_price?: number | null;
  gap_filled?: boolean;
}

export interface EquityPoint {
  date: string;
  strategy_equity: number;
  buy_and_hold_equity: number;
  benchmark_equity?: number | null;
  drawdown_pct?: number;
  buy_and_hold_drawdown_pct?: number;
  close: number;
  signal_score?: number | null;
  in_position: boolean;
}

export interface BacktestSummary {
  initial_capital: number;
  final_strategy_value: number;
  final_buy_and_hold_value: number;
  strategy_return_pct: number;
  buy_and_hold_return_pct: number;
  strategy_cagr_pct: number;
  buy_and_hold_cagr_pct: number;
  strategy_max_drawdown_pct: number;
  buy_and_hold_max_drawdown_pct: number;
  strategy_sharpe_ratio: number;
  buy_and_hold_sharpe_ratio: number;
  strategy_annualized_volatility_pct: number;
  benchmark_name?: string;
  benchmark_return_pct?: number | null;
  benchmark_cagr_pct?: number | null;
  benchmark_sharpe_ratio?: number | null;
  benchmark_max_drawdown_pct?: number | null;
  risk_free_rate_used?: number;
  cost_model_used?: string;
  total_commissions_paid?: number;
  gross_strategy_return_pct?: number;
  cost_impact_pct?: number;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  win_rate_pct: number;
  profit_factor: number;
  avg_trade_return_pct: number;
  fill_rule?: string;
  price_adjustment_note?: string;
  sizing_mode?: string;
  avg_win_pct?: number | null;
  avg_loss_pct?: number | null;
  expectancy_pct?: number | null;
  longest_losing_streak?: number;
  avg_holding_days?: number;
  exposure_pct?: number;
  min_trades_warning?: string;
  same_bar_assumption_note?: string;
}

export interface BacktestResponse {
  ticker: string;
  strategy: string;
  range: string;
  summary: BacktestSummary;
  equity_curve: EquityPoint[];
  trades: TradeLog[];
  monthly_returns?: MonthlyReturnRow[];
  disclaimer?: string;
}

export interface WatchlistItemResponse {
  id: number;
  ticker: string;
  company_name?: string | null;
  exchange?: string | null;
  added_at: string;
  notes?: string | null;
  current_price?: number | null;
  change_percent?: number | null;
  signal_score?: number | null;
  signal_category?: string | null;
}

export interface WatchlistAddRequest {
  ticker: string;
  company_name?: string;
  exchange?: string;
  notes?: string;
}

// ==========================================
// Phase 1: Fundamental Analysis Interfaces
// ==========================================

export interface RatioItem {
  key: string;
  name: string;
  category: 'valuation' | 'profitability' | 'solvency' | 'efficiency';
  value?: number | null;
  unit: string;
  description: string;
  benchmark?: string | null;
  status?: 'good' | 'neutral' | 'poor' | 'not_applicable';
  status_message?: string | null;
  is_applicable: boolean;
}

export interface AnnualFinancialTrend {
  year: string;
  revenue?: number | null;
  net_income?: number | null;
  gross_profit?: number | null;
  operating_profit?: number | null;
  gross_margin_pct?: number | null;
  operating_margin_pct?: number | null;
  net_margin_pct?: number | null;
  diluted_eps?: number | null;
  operating_cash_flow?: number | null;
  free_cash_flow?: number | null;
}

export interface QuarterlyFinancialTrend {
  quarter: string;
  revenue?: number | null;
  net_income?: number | null;
  diluted_eps?: number | null;
  yoy_revenue_growth_pct?: number | null;
  qoq_revenue_growth_pct?: number | null;
  yoy_net_income_growth_pct?: number | null;
  qoq_net_income_growth_pct?: number | null;
}

export interface PiotroskiSignal {
  id: string;
  name: string;
  category: 'Profitability' | 'Leverage & Liquidity' | 'Operating Efficiency';
  passed: boolean;
  score: number;
  reason: string;
}

export interface PiotroskiScoreResult {
  score?: number | null;
  max_score: number;
  category: string;
  description: string;
  signals: PiotroskiSignal[];
  is_applicable: boolean;
  note?: string | null;
}

export interface AltmanZScoreResult {
  score?: number | null;
  zone: 'Safe Zone' | 'Grey Zone' | 'Distress Zone' | 'Not Applicable' | 'Insufficient Data';
  variant: string;
  description: string;
  is_applicable: boolean;
  note?: string | null;
}

export interface ShareholdingPattern {
  insiders_pct?: number | null;
  institutions_pct?: number | null;
  fii_pct?: number | null;
  fii_status?: string;
  dii_pct?: number | null;
  dii_status?: string;
  promoter_pledging_pct?: number | null;
  promoter_pledging_status?: string;
  public_other_pct?: number | null;
  note?: string;
}

export interface ValuationPercentile {
  current_pe?: number | null;
  min_pe?: number | null;
  max_pe?: number | null;
  median_pe?: number | null;
  percentile?: number | null;
  is_approximate: boolean;
  history_months: number;
  data_points: number;
  caveat: string;
}

export interface ScoreComponent {
  name: string;
  metric_value?: number | null;
  score: number;
  max_score: number;
  reason: string;
}

export interface ScorePillar {
  name: string;
  weight: number;
  score: number;
  weighted_score?: number;
  components: ScoreComponent[];
  summary?: string;
}

export interface FundamentalScoreResult {
  total_score: number;
  rating: string;
  pillars: ScorePillar[];
  is_financial_sector: boolean;
  methodology_note?: string | null;
}

export interface CombinedVerdict {
  fundamental_score: number;
  technical_score: number;
  quadrant?: string;
  quadrant_label: string;
  quadrant_description: string;
  thresholds_used: string;
  is_provisional?: boolean;
  as_of?: string | null;
  disclaimer: string;
}

export interface EarningsQualityFlag {
  has_warning: boolean;
  message: string;
  net_margin_pct?: number | null;
  operating_margin_pct?: number | null;
  margin_gap_pct?: number | null;
  non_operating_share_pct?: number | null;
}

export interface StockFundamentalsResponse {
  ticker: string;
  company_name: string;
  sector?: string | null;
  industry?: string | null;
  currency: string;
  is_financial_sector: boolean;
  ratios: RatioItem[];
  annual_trends: AnnualFinancialTrend[];
  quarterly_trends: QuarterlyFinancialTrend[];
  shareholding: ShareholdingPattern;
  valuation_percentile: ValuationPercentile;
  piotroski_f_score: PiotroskiScoreResult;
  altman_z_score: AltmanZScoreResult;
  fundamental_score: FundamentalScoreResult;
  combined_verdict: CombinedVerdict;
  earnings_quality?: EarningsQualityFlag;
  last_refreshed: string;
  as_of?: string | null;
  is_stale?: boolean;
  disclaimer: string;
}


