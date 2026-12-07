/**
 * Phase 3 Screener TypeScript types.
 * Exact 1:1 canonical field names matching backend/app/schemas/screener.py.
 */

export type FilterOperator = 'gt' | 'lt' | 'between' | 'eq';
export type SortDirection = 'asc' | 'desc';

export interface ScreenerFieldSpec {
  field: string;
  label: string;
  type: 'number' | 'string';
  unit: string;
  category: string;
  allowed_operators: FilterOperator[];
  options?: string[] | null;
}

export interface ScreenerFilter {
  field: string;
  operator: FilterOperator;
  value?: number | string | null;
  min_value?: number | null;
  max_value?: number | null;
}

export interface ScreenerQueryRequest {
  universe: string;
  filters: ScreenerFilter[];
  sort_by: string;
  sort_dir: SortDirection;
  page: number;
  page_size: number;
}

export interface ScreenerStockRow {
  ticker: string;
  company_name: string;
  sector: string | null;
  industry: string | null;
  market: string;
  currency: string;
  is_financial_sector: boolean;

  price: number | null;
  change_pct_1d: number | null;
  signal_score: number | null;
  live_signal_score?: number | null;
  score_basis?: string;
  rsi_14: number | null;
  price_vs_sma50_pct: number | null;
  price_vs_sma200_pct: number | null;
  cross_signal: string | null;
  cross_days_ago: number | null;
  pct_from_52w_high: number | null;
  pct_from_52w_low: number | null;
  volume_spike_ratio: number | null;

  pe_ratio: number | null;
  pb_ratio: number | null;
  roe: number | null;
  debt_to_equity: number | null;
  market_cap: number | null;
  dividend_yield: number | null;
  revenue_growth: number | null;
  profit_growth: number | null;
  fundamental_score: number | null;
  earnings_quality_warning?: boolean;
  earnings_quality_note?: string | null;
  is_provisional?: boolean;
  as_of?: string | null;

  updated_at: string;
}

export interface ScreenerQueryResponse {
  universe: string;
  universe_name: string;
  universe_size: number;
  as_of?: string | null;
  constituent_note?: string | null;
  snapshot_updated_at: string | null;
  snapshot_stale: boolean;
  score_basis?: string;
  refresh_in_progress: boolean;
  total_scanned: number;
  total_matched: number;
  missing_data_excluded_count: number;
  missing_by_field: Record<string, number>;
  page: number;
  page_size: number;
  total_pages: number;
  applied_filters: ScreenerFilter[];
  items: ScreenerStockRow[];
  disclaimer: string;
}

export interface ScreenerPreset {
  id: string;
  name: string;
  description: string;
  filters: ScreenerFilter[];
}

export interface ScreenerUniverseInfo {
  id: string;
  name: string;
  market: string;
  description: string;
  count: number;
  as_of?: string | null;
  constituent_note?: string | null;
  verified_at: string;
  snapshot_count: number;
  snapshot_updated_at: string | null;
  snapshot_stale: boolean;
}

export interface ScreenerFailureItem {
  ticker: string;
  reason: string;
}

export interface ScreenerStatusResponse {
  universe: string;
  universe_name: string;
  status: 'idle' | 'running' | 'completed' | 'failed';
  started_at: string | null;
  completed_at: string | null;
  total_tickers: number;
  processed_tickers: number;
  succeeded_tickers: number;
  failed_tickers: number;
  progress_pct: number;
  duration_seconds: number | null;
  snapshot_count: number;
  snapshot_updated_at: string | null;
  snapshot_stale: boolean;
  failures: ScreenerFailureItem[];
}

export interface ScreenerNLResponse {
  query: string;
  filters: ScreenerFilter[];
  parser_mode: 'gemini' | 'fallback';
  parser_note: string;
  rejected_clauses: string[];
}
