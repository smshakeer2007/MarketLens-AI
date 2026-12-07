/**
 * Pure utility functions for Phase 3 Screener UI:
 *   - Filter validation before API submission
 *   - Human-readable filter badge formatting
 *   - CSV export formatting (RFC-4180 escaped)
 */
import type { ScreenerFieldSpec, ScreenerFilter, ScreenerStockRow } from '../types/screener';

export function formatFilterSummary(
  filter: ScreenerFilter,
  fieldsMap: Record<string, ScreenerFieldSpec>
): string {
  const spec = fieldsMap[filter.field];
  const label = spec?.label ?? filter.field;
  const unit = spec?.unit ?? '';

  if (filter.operator === 'between') {
    return `${label} between ${filter.min_value ?? '?'}${unit} and ${filter.max_value ?? '?'}${unit}`;
  }
  const opSym: Record<string, string> = { gt: '>', lt: '<', eq: '=' };
  return `${label} ${opSym[filter.operator] ?? filter.operator} ${filter.value ?? '?'}${unit}`;
}

export function validateClientFilter(
  filter: ScreenerFilter,
  fieldsMap: Record<string, ScreenerFieldSpec>
): string | null {
  const spec = fieldsMap[filter.field];
  if (!spec) {
    return `Unknown field "${filter.field}"`;
  }
  if (!spec.allowed_operators.includes(filter.operator)) {
    return `Operator "${filter.operator}" not allowed for ${spec.label}`;
  }
  if (filter.operator === 'between') {
    if (
      filter.min_value === undefined ||
      filter.min_value === null ||
      Number.isNaN(filter.min_value) ||
      filter.max_value === undefined ||
      filter.max_value === null ||
      Number.isNaN(filter.max_value)
    ) {
      return `${spec.label} "between" requires both min and max values`;
    }
    if (filter.min_value > filter.max_value) {
      return `${spec.label} min (${filter.min_value}) must be <= max (${filter.max_value})`;
    }
    return null;
  }
  if (filter.value === undefined || filter.value === null || String(filter.value).trim() === '') {
    return `${spec.label} requires a value`;
  }
  if (spec.type === 'number' && Number.isNaN(Number(filter.value))) {
    return `${spec.label} requires a numeric value`;
  }
  return null;
}

function escapeCsvCell(val: unknown): string {
  if (val === null || val === undefined) return '';
  const s = String(val);
  if (s.includes(',') || s.includes('"') || s.includes('\n')) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export function buildScreenerCsv(rows: ScreenerStockRow[]): string {
  const headers: (keyof ScreenerStockRow)[] = [
    'ticker',
    'company_name',
    'sector',
    'currency',
    'price',
    'change_pct_1d',
    'signal_score',
    'rsi_14',
    'price_vs_sma50_pct',
    'price_vs_sma200_pct',
    'cross_signal',
    'pct_from_52w_high',
    'volume_spike_ratio',
    'pe_ratio',
    'pb_ratio',
    'roe',
    'debt_to_equity',
    'dividend_yield',
    'revenue_growth',
    'profit_growth',
    'fundamental_score',
    'market_cap',
    'updated_at',
  ];

  const lines = [headers.join(',')];
  for (const row of rows) {
    lines.push(headers.map((h) => escapeCsvCell(row[h])).join(','));
  }
  return lines.join('\n');
}
