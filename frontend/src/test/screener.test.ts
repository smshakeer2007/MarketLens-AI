import { describe, it, expect } from 'vitest';
import {
  buildScreenerCsv,
  formatFilterSummary,
  validateClientFilter,
} from '../utils/screenerUtils';
import type { ScreenerFieldSpec, ScreenerFilter, ScreenerStockRow } from '../types/screener';

const FIELDS_MAP: Record<string, ScreenerFieldSpec> = {
  pe_ratio: {
    field: 'pe_ratio',
    label: 'Trailing P/E',
    type: 'number',
    unit: 'x',
    category: 'fundamental',
    allowed_operators: ['gt', 'lt', 'between', 'eq'],
  },
  roe: {
    field: 'roe',
    label: 'ROE',
    type: 'number',
    unit: '%',
    category: 'fundamental',
    allowed_operators: ['gt', 'lt', 'between', 'eq'],
  },
  sector: {
    field: 'sector',
    label: 'Sector',
    type: 'string',
    unit: '',
    category: 'profile',
    allowed_operators: ['eq'],
  },
  cross_signal: {
    field: 'cross_signal',
    label: '50/200 Cross (20d)',
    type: 'string',
    unit: '',
    category: 'technical',
    allowed_operators: ['eq'],
    options: ['golden_cross', 'death_cross', 'none'],
  },
};

describe('Phase 3 Screener client filter validation', () => {
  it('rejects unknown fields outside the whitelist', () => {
    const flt: ScreenerFilter = { field: 'secret_alpha', operator: 'gt', value: 10 };
    expect(validateClientFilter(flt, FIELDS_MAP)).toContain('Unknown field');
  });

  it('rejects disallowed operator for string fields', () => {
    const flt: ScreenerFilter = { field: 'sector', operator: 'gt', value: 'Technology' };
    expect(validateClientFilter(flt, FIELDS_MAP)).toContain('not allowed');
  });

  it('rejects inverted between bounds', () => {
    const flt: ScreenerFilter = {
      field: 'pe_ratio',
      operator: 'between',
      min_value: 30,
      max_value: 10,
    };
    expect(validateClientFilter(flt, FIELDS_MAP)).toContain('must be <=');
  });

  it('rejects missing min/max on between', () => {
    const flt: ScreenerFilter = { field: 'pe_ratio', operator: 'between', min_value: 5 };
    expect(validateClientFilter(flt, FIELDS_MAP)).toContain('requires both min and max');
  });

  it('accepts valid numeric and string filters', () => {
    expect(validateClientFilter({ field: 'roe', operator: 'gt', value: 15 }, FIELDS_MAP)).toBeNull();
    expect(
      validateClientFilter(
        { field: 'pe_ratio', operator: 'between', min_value: 5, max_value: 25 },
        FIELDS_MAP
      )
    ).toBeNull();
    expect(
      validateClientFilter({ field: 'cross_signal', operator: 'eq', value: 'golden_cross' }, FIELDS_MAP)
    ).toBeNull();
  });
});

describe('Phase 3 Screener filter summary formatting', () => {
  it('formats comparison and between filters transparently', () => {
    expect(formatFilterSummary({ field: 'roe', operator: 'gt', value: 15 }, FIELDS_MAP)).toBe(
      'ROE > 15%'
    );
    expect(
      formatFilterSummary(
        { field: 'pe_ratio', operator: 'between', min_value: 1, max_value: 25 },
        FIELDS_MAP
      )
    ).toBe('Trailing P/E between 1x and 25x');
  });
});

describe('Phase 3 Screener CSV export', () => {
  it('generates RFC-4180 escaped CSV and leaves null cells blank (never fabricated)', () => {
    const sampleRows: ScreenerStockRow[] = [
      {
        ticker: 'HDFCBANK.NS',
        company_name: 'HDFC Bank, Ltd.',
        sector: 'Financial Services',
        industry: 'Banks - Regional',
        market: 'IN',
        currency: 'INR',
        is_financial_sector: true,
        price: 860.85,
        change_pct_1d: 1.25,
        signal_score: 22.5,
        rsi_14: 54.2,
        price_vs_sma50_pct: 3.1,
        price_vs_sma200_pct: 5.4,
        cross_signal: 'none',
        cross_days_ago: null,
        pct_from_52w_high: -4.2,
        pct_from_52w_low: 18.9,
        volume_spike_ratio: 1.15,
        pe_ratio: 18.8,
        pb_ratio: 2.18,
        roe: 11.0,
        debt_to_equity: null,
        market_cap: 13_200_000_000_000,
        dividend_yield: 1.51,
        revenue_growth: 15.2,
        profit_growth: 12.1,
        fundamental_score: 68.5,
        updated_at: '2026-12-07T05:00:00Z',
      },
    ];

    const csv = buildScreenerCsv(sampleRows);
    const lines = csv.split('\n');
    expect(lines).toHaveLength(2);
    expect(lines[0]).toContain('ticker,company_name,sector');
    expect(lines[1]).toContain('"HDFC Bank, Ltd."');
    // debt_to_equity is null -> empty cell between roe (11) and dividend_yield (1.51)
    expect(lines[1]).toContain(',11,,1.51,');
  });
});
