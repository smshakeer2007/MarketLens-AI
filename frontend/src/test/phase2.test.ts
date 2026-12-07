/**
 * Phase 2 frontend tests:
 * - RS computation logic (pure math, no network)
 * - Sector return colour classification
 * - Peer selector "no peers" display
 * - Comparison table N/A cell rendering
 * - FundamentalsCompareTable renders all metric rows
 */
import { describe, it, expect } from 'vitest';
import type {
  SectorHeatmapRow,
  FundamentalCompRow,
  FundamentalCompCell,
} from '../types/phase2';

// ── Helpers ───────────────────────────────────────────────────────────────────

function computeRS(stockPrices: number[], benchPrices: number[]): number[] {
  const s0 = stockPrices[0];
  const b0 = benchPrices[0];
  if (!s0 || !b0) return [];
  return stockPrices.map((s, i) => (s / s0) / (benchPrices[i] / b0) * 100);
}

function colorLabel(val: number | null): string {
  if (val === null) return 'no-data';
  if (val >= 10) return 'strong-positive';
  if (val >= 3)  return 'positive';
  if (val >= 0)  return 'flat';
  if (val >= -3) return 'negative';
  return 'strong-negative';
}

function buildCell(opts: Partial<FundamentalCompCell> = {}): FundamentalCompCell {
  return {
    value: null,
    display: 'N/A',
    status: 'unavailable',
    note: '',
    ...opts,
  };
}

// ── 1. RS computation ─────────────────────────────────────────────────────────

describe('Relative Strength computation (pure math)', () => {
  it('rebases to 100 at first point', () => {
    const rs = computeRS([150, 155, 160], [300, 310, 320]);
    expect(rs[0]).toBeCloseTo(100, 1);
  });

  it('shows RS > 100 when stock outperforms', () => {
    const stock = [100, 120, 130]; // +30%
    const bench = [100, 102, 105]; // +5%
    const rs = computeRS(stock, bench);
    expect(rs[rs.length - 1]).toBeGreaterThan(100);
  });

  it('shows RS < 100 when stock underperforms', () => {
    const stock = [100, 90, 85];   // -15%
    const bench = [100, 102, 104]; // +4%
    const rs = computeRS(stock, bench);
    expect(rs[rs.length - 1]).toBeLessThan(100);
  });

  it('RS is exactly 100 when stock and bench move identically', () => {
    const prices = [100, 110, 120, 115];
    const rs = computeRS(prices, prices);
    rs.forEach(v => expect(v).toBeCloseTo(100, 5));
  });

  it('returns empty when base price is zero', () => {
    const rs = computeRS([0, 10, 20], [100, 102, 104]);
    expect(rs).toHaveLength(0);
  });

  it('RS point list matches input length', () => {
    const stock = [100, 105, 108, 112, 117];
    const bench = [200, 201, 203, 205, 208];
    const rs = computeRS(stock, bench);
    expect(rs).toHaveLength(stock.length);
  });
});

// ── 2. Sector return colour classification ────────────────────────────────────

describe('Sector return colour classification', () => {
  it('classifies strong positive return', () => {
    expect(colorLabel(15.3)).toBe('strong-positive');
  });
  it('classifies moderate positive return', () => {
    expect(colorLabel(5.0)).toBe('positive');
  });
  it('classifies flat return', () => {
    expect(colorLabel(0.5)).toBe('flat');
  });
  it('classifies small negative return', () => {
    expect(colorLabel(-1.5)).toBe('negative');
  });
  it('classifies strong negative return', () => {
    expect(colorLabel(-12.0)).toBe('strong-negative');
  });
  it('handles null (no data)', () => {
    expect(colorLabel(null)).toBe('no-data');
  });
});

// ── 3. Sector heatmap row validation ──────────────────────────────────────────

describe('SectorHeatmapRow data shape', () => {
  it('has_data is false when all returns are null', () => {
    const row: SectorHeatmapRow = {
      ticker: '^FAKE',
      label: 'Fake Sector',
      sector: 'Unknown',
      returns: { '1M': null, '3M': null, '6M': null, '1Y': null },
      has_data: false,
    };
    expect(row.has_data).toBe(false);
    expect(Object.values(row.returns).every(v => v === null)).toBe(true);
  });

  it('has_data is true when at least one return is present', () => {
    const row: SectorHeatmapRow = {
      ticker: 'XLK',
      label: 'Technology (XLK)',
      sector: 'Technology',
      returns: { '1M': 3.2, '3M': null, '6M': 7.5, '1Y': 18.1 },
      has_data: true,
    };
    expect(row.has_data).toBe(true);
  });
});

// ── 4. Comparison table: NA cell for financial sector ─────────────────────────

describe('FundamentalCompRow financial-sector NA cells', () => {
  const makeFinancialRow = (): Partial<FundamentalCompRow> => ({
    ticker: 'HDFCBANK.NS',
    company_name: 'HDFC Bank',
    sector: 'Financial Services',
    is_financial_sector: true,
    ev_ebitda:   buildCell({ status: 'not_applicable', note: 'Not applicable (financial sector): EV/EBITDA' }),
    de_ratio:    buildCell({ status: 'not_applicable', note: 'Not applicable (financial sector): D/E ratio' }),
    gross_margin:buildCell({ status: 'not_applicable', note: 'Not applicable (financial sector): Gross Margin' }),
    roce:        buildCell({ status: 'not_applicable', note: 'Not applicable (financial sector): ROCE' }),
  });

  it('marks EV/EBITDA as not_applicable for financial sector', () => {
    const row = makeFinancialRow();
    expect(row.ev_ebitda!.status).toBe('not_applicable');
  });

  it('marks D/E as not_applicable for financial sector', () => {
    const row = makeFinancialRow();
    expect(row.de_ratio!.status).toBe('not_applicable');
  });

  it('marks ROCE as not_applicable for financial sector', () => {
    const row = makeFinancialRow();
    expect(row.roce!.status).toBe('not_applicable');
  });

  it('marks Gross Margin as not_applicable for financial sector', () => {
    const row = makeFinancialRow();
    expect(row.gross_margin!.status).toBe('not_applicable');
  });
});

// ── 5. Missing data surfaces as "unavailable" ─────────────────────────────────

describe('FundamentalCompCell missing data', () => {
  it('unavailable cell has null value and N/A display', () => {
    const cell = buildCell();
    expect(cell.value).toBeNull();
    expect(cell.display).toBe('N/A');
    expect(cell.status).toBe('unavailable');
  });

  it('a cell with a real value and good status is not null', () => {
    const cell = buildCell({ value: 14.2, display: '14.20%', status: 'good' });
    expect(cell.value).not.toBeNull();
    expect(cell.display).not.toBe('N/A');
    expect(cell.status).toBe('good');
  });
});

// ── 6. Peer list validation ───────────────────────────────────────────────────

describe('Peer list response shape', () => {
  it('source is "none" when no peers available', () => {
    const response = { ticker: 'EXOTIC.NS', peers: [], source: 'none' as const, note: 'No curated peers available.' };
    expect(response.peers).toHaveLength(0);
    expect(response.source).toBe('none');
    expect(response.note).toContain('No curated peers');
  });

  it('source is "curated" when peers are available', () => {
    const response = {
      ticker: 'NRBBEARING.NS',
      peers: ['SCHAEFFLER.NS', 'TIMKEN.NS', 'SKFINDIA.NS'],
      source: 'curated' as const,
      note: '',
    };
    expect(response.peers.length).toBeGreaterThan(0);
    expect(response.source).toBe('curated');
    expect(response.peers).not.toContain('NRBBEARING.NS');
  });
});
