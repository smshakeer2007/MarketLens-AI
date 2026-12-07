/**
 * Phase 5 Portfolio Tracker TypeScript types.
 * Exact 1:1 canonical field names matching backend/app/schemas/portfolio_tracker.py.
 */

export type TxType = 'buy' | 'sell';
export type CurrencyCode = 'INR' | 'USD';

export interface TransactionCreateRequest {
  ticker: string;
  tx_type: TxType;
  tx_date: string; // YYYY-MM-DD
  quantity: number;
  price: number;
  fees?: number;
  currency?: CurrencyCode;
  note?: string | null;
  holding_notes?: string | null;
}

export interface PortfolioTransactionResponse {
  id: number;
  holding_id: number;
  tx_type: TxType;
  tx_date: string;
  quantity: number;
  price: number;
  fees: number;
  note: string | null;
  source: string;
}

export interface PortfolioLotResponse {
  tx_id: number | null;
  tx_date: string;
  original_quantity: number;
  remaining_quantity: number;
  buy_price: number;
  fees: number;
  unit_cost: number;
  source: string;
}

export interface PortfolioHoldingResponse {
  id: number;
  ticker: string;
  currency: string;
  sector: string;
  notes: string | null;
  quantity: number;
  average_cost: number;
  invested_amount: number;
  current_price: number | null;
  previous_close: number | null;
  current_value: number | null;
  unrealized_pnl: number | null;
  unrealized_pnl_pct: number | null;
  realized_pnl: number;
  day_change: number | null;
  day_change_pct: number | null;
  weight_pct: number | null;
  xirr_pct: number | null;
  xirr_note: string;
  has_estimated_dates: boolean;
  open_lots: PortfolioLotResponse[];
  transactions: PortfolioTransactionResponse[];
}

export interface CurrencySummary {
  currency: string;
  holdings_count: number;
  invested_amount: number;
  current_value: number | null;
  unrealized_pnl: number | null;
  unrealized_pnl_pct: number | null;
  realized_pnl: number;
  day_change: number | null;
  day_change_pct: number | null;
  xirr_pct: number | null;
  xirr_note: string;
  has_estimated_dates: boolean;
}

export interface CombinedCurrencySummary extends CurrencySummary {
  xirr_is_approximate: boolean;
  fx_pair: string;
  fx_rate: number;
  fx_timestamp: string;
}

export interface PortfolioSummaryResponse {
  as_of: string;
  totals_by_currency: CurrencySummary[];
  combined: CombinedCurrencySummary | null;
  fx_note: string;
  holdings: PortfolioHoldingResponse[];
  disclaimer: string;
}

export interface ExcludedHoldingItem {
  ticker: string;
  reason: string;
}

export interface PortfolioRiskResponse {
  lookback: string;
  base_currency: string;
  fx_applied: boolean;
  fx_note: string;
  benchmark: string;
  risk_free_rate_pct: number;
  included_tickers: string[];
  excluded_holdings: ExcludedHoldingItem[];
  data_points: number;
  annualized_return_pct: number | null;
  annualized_volatility_pct: number | null;
  max_drawdown_pct: number | null;
  sharpe_ratio: number | null;
  beta: number | null;
  var_95_1d_pct: number | null;
  var_99_1d_pct: number | null;
  correlation_matrix: Record<string, Record<string, number>>;
  methodology_note: string;
  note: string;
  disclaimer: string;
}

export interface HoldingAllocationItem {
  ticker: string;
  sector: string;
  value: number;
  weight_pct: number;
}

export interface SectorAllocationItem {
  sector: string;
  value: number;
  weight_pct: number;
}

export interface ConcentrationWarning {
  kind: 'single_stock' | 'sector';
  target: string;
  weight_pct: number;
  threshold_pct: number;
  message: string;
}

export interface PortfolioAllocationResponse {
  valuation_currency: string;
  fx_rate_used: number | null;
  fx_note: string;
  stock_threshold_pct: number;
  sector_threshold_pct: number;
  by_holding: HoldingAllocationItem[];
  by_sector: SectorAllocationItem[];
  warnings: ConcentrationWarning[];
  disclaimer: string;
}

export interface OptimizerPortfolioPoint {
  expected_return_pct: number;
  volatility_pct: number;
  sharpe_ratio: number;
  weights: Record<string, number>;
}

export interface FrontierPoint {
  expected_return_pct: number;
  volatility_pct: number;
  sharpe_ratio: number;
}

export interface LookbackSensitivityItem {
  lookback: string;
  available: boolean;
  data_points: number;
  min_variance_weights: Record<string, number>;
  max_sharpe_weights: Record<string, number>;
  note: string;
}

export interface PortfolioOptimizeResponse {
  lookback: string;
  base_currency: string;
  fx_applied: boolean;
  fx_note: string;
  tickers: string[];
  excluded_holdings: ExcludedHoldingItem[];
  data_points: number;
  risk_free_rate_pct: number;
  max_weight_pct: number;
  cap_adjusted_note: string;
  current_portfolio: OptimizerPortfolioPoint;
  min_variance: OptimizerPortfolioPoint;
  max_sharpe: OptimizerPortfolioPoint;
  efficient_frontier: FrontierPoint[];
  lookback_sensitivity: LookbackSensitivityItem[];
  warning: string;
  disclaimer: string;
}

export interface CsvPreviewRow {
  row_number: number;
  raw_symbol: string;
  ticker: string;
  currency: string;
  quantity: number | null;
  avg_cost: number | null;
  fees: number;
  note: string;
  is_valid: boolean;
  errors: string[];
  is_duplicate: boolean;
  duplicate_reason: string;
}

export interface CsvPreviewResponse {
  detected_format: string;
  headers: string[];
  column_mapping: Record<string, string | null>;
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  duplicate_rows: number;
  rows: CsvPreviewRow[];
  xirr_warning: string;
}

export interface CsvCommitRow {
  ticker: string;
  currency: CurrencyCode;
  quantity: number;
  avg_cost: number;
  fees: number;
  note?: string | null;
}

export interface CsvCommitResponse {
  imported_count: number;
  skipped_duplicates: number;
  created_holdings: number;
  xirr_warning: string;
}

export interface BackupTransaction {
  tx_type: TxType;
  tx_date: string;
  quantity: number;
  price: number;
  fees: number;
  note?: string | null;
  source: string;
}

export interface BackupHolding {
  ticker: string;
  currency: CurrencyCode;
  notes?: string | null;
  transactions: BackupTransaction[];
}

export interface PortfolioExportPayload {
  schema_version: string;
  exported_at: string;
  holdings: BackupHolding[];
}

export interface PortfolioImportResponse {
  mode: string;
  holdings_processed: number;
  transactions_imported: number;
  duplicates_skipped: number;
}
