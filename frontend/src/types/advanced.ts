/**
 * Phase 6 Advanced Analysis TypeScript types.
 * Exact 1:1 canonical field names matching backend/app/schemas/advanced.py.
 */

export interface SupertrendPoint {
  time: string;
  value: number | null;
  direction: number; // +1 bullish, -1 bearish
  upper_band: number | null;
  lower_band: number | null;
}

export interface SupertrendResponse {
  atr_period: number;
  multiplier: number;
  current_direction: 'bullish' | 'bearish' | 'unknown';
  series: SupertrendPoint[];
}

export interface SarPoint {
  time: string;
  value: number;
  trend: number; // +1 bullish, -1 bearish
}

export interface ParabolicSarResponse {
  step: number;
  max_step: number;
  current_trend: 'bullish' | 'bearish' | 'unknown';
  series: SarPoint[];
}

export interface IchimokuPoint {
  time: string;
  tenkan_sen: number | null;
  kijun_sen: number | null;
  senkou_span_a: number | null;
  senkou_span_b: number | null;
  chikou_span: number | null;
  is_future: boolean;
}

export interface IchimokuResponse {
  tenkan_period: number;
  kijun_period: number;
  senkou_b_period: number;
  displacement: number;
  cloud_state: 'above_cloud' | 'inside_cloud' | 'below_cloud' | 'insufficient_data';
  series: IchimokuPoint[];
}

export interface ObvPoint {
  time: string;
  value: number;
}

export interface VwapPoint {
  time: string;
  value: number | null;
}

export interface VwapResponse {
  anchor_date: string;
  anchor_label: string;
  anchored_vwap: VwapPoint[];
  rolling_vwap_20: VwapPoint[];
  rolling_vwap_50: VwapPoint[];
  note: string;
}

export interface FibonacciLevel {
  ratio_pct: number;
  price: number;
}

export interface FibonacciResponse {
  available: boolean;
  direction: 'uptrend' | 'downtrend' | 'unavailable';
  swing_window_bars: number;
  swing_high_date: string | null;
  swing_high_price: number | null;
  swing_low_date: string | null;
  swing_low_price: number | null;
  levels: FibonacciLevel[];
  note: string;
}

export interface SupportResistanceZone {
  kind: 'support' | 'resistance';
  low_price: number;
  high_price: number;
  mid_price: number;
  touch_count: number;
  last_touch_date: string;
  distance_pct: number;
}

export interface SupportResistanceResponse {
  pivot_window: number;
  tolerance_pct: number;
  current_price: number | null;
  zones: SupportResistanceZone[];
  heuristic_note: string;
}

export interface AdvancedIndicatorsResponse {
  ticker: string;
  range: string;
  interval: string;
  data_points: number;
  supertrend: SupertrendResponse;
  parabolic_sar: ParabolicSarResponse;
  ichimoku: IchimokuResponse;
  obv: ObvPoint[];
  vwap: VwapResponse;
  fibonacci: FibonacciResponse;
  support_resistance: SupportResistanceResponse;
  disclaimer: string;
}

export interface TimeframeSummary {
  timeframe: 'daily' | 'weekly' | 'monthly';
  label: string;
  available: boolean;
  bars_count: number;
  last_bar_date: string | null;
  close: number | null;
  trend_state: string;
  rsi_14: number | null;
  macd_state: string;
  price_vs_sma50_pct: number | null;
  price_vs_sma200_pct: number | null;
  signal_score: number | null;
  signal_label: string;
  is_provisional?: boolean;
  as_of?: string | null;
  note: string;
}

export interface MultiTimeframeResponse {
  ticker: string;
  source_bars_daily: number;
  timeframes: TimeframeSummary[];
  agreement_summary: string;
  bullish_count: number;
  bearish_count: number;
  available_count: number;
  methodology_note: string;
}

export interface SeasonalityBucket {
  key: number;
  label: string;
  avg_return_pct: number | null;
  median_return_pct: number | null;
  win_rate_pct: number | null;
  sample_count: number;
  sufficient_samples: boolean;
}

export interface SeasonalityResponse {
  ticker: string;
  history_start: string | null;
  history_end: string | null;
  years_covered: number;
  min_samples: number;
  monthly: SeasonalityBucket[];
  weekday: SeasonalityBucket[];
  disclaimer: string;
}

export interface MarketContextItem {
  symbol: string;
  name: string;
  market: 'india' | 'us';
  kind: 'volatility' | 'index';
  available: boolean;
  last_date: string | null;
  level: number | null;
  change_1d_pct: number | null;
  change_1m_pct: number | null;
  vs_sma50_pct: number | null;
  vs_sma200_pct: number | null;
  vix_1y_percentile: number | null;
  vix_regime_label: string | null;
}

export interface MarketContextResponse {
  last_refreshed: string;
  items: MarketContextItem[];
  note: string;
}
