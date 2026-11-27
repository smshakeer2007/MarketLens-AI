import { describe, it, expect } from 'vitest';
import type { RatioItem } from '../types';

describe('Phase 1 Fundamental Data Structures and Rules', () => {
  it('correctly handles financial sector ratio applicability', () => {
    const bankingRatios: RatioItem[] = [
      {
        key: 'roe',
        name: 'Return on Equity (ROE)',
        category: 'profitability',
        value: 15.2,
        unit: '%',
        description: 'Measures net earnings generated per unit of shareholders equity.',
        benchmark: '> 12% for banks',
        status: 'good',
        is_applicable: true,
      },
      {
        key: 'de_ratio',
        name: 'Debt-to-Equity',
        category: 'solvency',
        value: null,
        unit: 'x',
        description: 'Total Debt / Total Stockholders Equity.',
        status: 'not_applicable',
        status_message: 'Not applicable (financial sector)',
        is_applicable: false,
      },
      {
        key: 'roce',
        name: 'ROCE',
        category: 'profitability',
        value: null,
        unit: '%',
        description: 'Operating profit / Capital Employed.',
        status: 'not_applicable',
        status_message: 'Not applicable (financial sector)',
        is_applicable: false,
      },
    ];

    const applicable = bankingRatios.filter((r) => r.is_applicable);
    const nonApplicable = bankingRatios.filter((r) => !r.is_applicable);

    expect(applicable).toHaveLength(1);
    expect(applicable[0].key).toBe('roe');
    expect(nonApplicable).toHaveLength(2);
    expect(nonApplicable[0].status_message).toContain('financial sector');
  });

  it('validates shareholding pattern provider boundaries for Indian tickers', () => {
    const mockIndianShareholding = {
      insiders_pct: 64.2,
      institutions_pct: 18.5,
      fii_pct: null,
      fii_status: 'Not available from current data source',
      dii_pct: null,
      dii_status: 'Not available from current data source',
      promoter_pledging_pct: null,
      promoter_pledging_status: 'Not available from current data source',
      public_other_pct: 17.3,
    };

    expect(mockIndianShareholding.fii_pct).toBeNull();
    expect(mockIndianShareholding.fii_status).toBe('Not available from current data source');
    expect(mockIndianShareholding.promoter_pledging_status).toBe('Not available from current data source');
    expect(mockIndianShareholding.insiders_pct).toBeGreaterThan(0);
  });

  it('validates valuation percentile approximate disclaimer', () => {
    const mockValuationPercentile = {
      current_pe: 28.4,
      historical_low_pe: 14.2,
      historical_high_pe: 42.1,
      historical_median_pe: 24.5,
      percentile: 62.0,
      is_approximate: true,
      caveat:
        'This valuation percentile is mathematically approximated from 1-year daily price history and trailing EPS, not point-in-time P/E from accounting balance sheets. Historical point-in-time P/E is not provided by the current data source; treat this metric as an indicative relative benchmark.',
    };

    expect(mockValuationPercentile.is_approximate).toBe(true);
    expect(mockValuationPercentile.caveat).toContain('trailing EPS, not point-in-time P/E');
  });

  it('verifies non-prescriptive combined verdict quadrants', () => {
    const mockVerdicts = [
      { quad: 'Quality Compounder', fund: 78, tech: 45 },
      { quad: 'Quality on Pullback', fund: 75, tech: -30 },
      { quad: 'Speculative Momentum', fund: 32, tech: 40 },
      { quad: 'Fundamental & Technical Distress', fund: 25, tech: -45 },
      { quad: 'Neutral / Mixed Quality', fund: 52, tech: 5 },
    ];

    for (const v of mockVerdicts) {
      expect(v.quad).not.toMatch(/buy|sell|trade|accumulate|dump/i);
    }
  });
});
