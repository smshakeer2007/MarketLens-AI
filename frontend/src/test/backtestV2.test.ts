import { describe, it, expect } from 'vitest';
import {
  countValidSweepCombinations,
  monthlyCellClasses,
  parseCustomTickers,
  parseNumberGrid,
  sweepCellClasses,
} from '../utils/backtestUtils';

describe('Phase 7 Backtester Frontend Utilities', () => {
  it('parses and deduplicates sorted numeric parameter grids', () => {
    expect(parseNumberGrid('20, 10, 30, 10, abc, 40')).toEqual([10, 20, 30, 40]);
    expect(parseNumberGrid('-20 -10 0')).toEqual([-20, -10, 0]);
  });

  it('counts only valid buy > sell sweep combinations across stop slices', () => {
    // Buys [0, 10, 20], Sells [-10, 0, 10]: valid pairs = (0,-10), (10,-10), (10,0), (20,-10), (20,0), (20,10) = 6
    expect(countValidSweepCombinations([0, 10, 20], [-10, 0, 10], 1)).toBe(6);
    expect(countValidSweepCombinations([0, 10, 20], [-10, 0, 10], 3)).toBe(18);
  });

  it('greys out sweep cells with fewer than 10 trades and highlights best cell', () => {
    const low = sweepCellClasses(2.5, 0, 3, false, false);
    expect(low).toContain('opacity-65');
    expect(low).toContain('text-slate-400');

    const best = sweepCellClasses(3.0, 0, 3, true, true);
    expect(best).toContain('ring-amber-400');
    expect(best).toContain('emerald');
  });

  it('color-codes monthly return cells and handles null months cleanly', () => {
    expect(monthlyCellClasses(null)).toContain('text-slate-300');
    expect(monthlyCellClasses(6.5)).toContain('emerald');
    expect(monthlyCellClasses(-7.2)).toContain('rose');
  });

  it('parses and normalizes custom basket tickers cleanly', () => {
    expect(parseCustomTickers('aapl, msft\nreliance.ns; AAPL')).toEqual([
      'AAPL',
      'MSFT',
      'RELIANCE.NS',
    ]);
  });
});
