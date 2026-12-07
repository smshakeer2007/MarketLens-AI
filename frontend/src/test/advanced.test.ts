import { describe, it, expect, beforeEach, vi } from 'vitest';
import {
  DEFAULT_OVERLAY_PREFS,
  INDICATOR_TOOLTIPS,
  OVERLAY_STORAGE_KEY,
  detectTickerMarket,
  hasAnyAdvancedOverlay,
  loadOverlayPrefs,
  saveOverlayPrefs,
  seasonalityCellClasses,
} from '../utils/advancedUtils';

describe('Phase 6 Advanced Analysis Frontend Utilities', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('persists and reloads chart overlay toggles in localStorage cleanly', () => {
    const custom = { ...DEFAULT_OVERLAY_PREFS, showSupertrend: true, showIchimoku: true, showObv: true };
    saveOverlayPrefs(custom);
    const loaded = loadOverlayPrefs();
    expect(loaded.showSupertrend).toBe(true);
    expect(loaded.showIchimoku).toBe(true);
    expect(loaded.showObv).toBe(true);
    expect(loaded.showParabolicSar).toBe(false);
    expect(hasAnyAdvancedOverlay(loaded)).toBe(true);
    expect(hasAnyAdvancedOverlay(DEFAULT_OVERLAY_PREFS)).toBe(false);
  });

  it('recovers gracefully when localStorage throws or contains corrupt JSON', () => {
    window.localStorage.setItem(OVERLAY_STORAGE_KEY, '{bad-json');
    expect(loadOverlayPrefs()).toEqual(DEFAULT_OVERLAY_PREFS);

    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError');
    });
    expect(() => saveOverlayPrefs(DEFAULT_OVERLAY_PREFS)).not.toThrow();
    spy.mockRestore();
  });

  it('provides plain-English beginner tooltips for every chart overlay toggle', () => {
    const keys = Object.keys(DEFAULT_OVERLAY_PREFS) as Array<keyof typeof DEFAULT_OVERLAY_PREFS>;
    for (const k of keys) {
      expect(INDICATOR_TOOLTIPS[k]).toBeTruthy();
      expect(INDICATOR_TOOLTIPS[k].length).toBeGreaterThan(25);
    }
    expect(INDICATOR_TOOLTIPS.showAnchoredVwap.toLowerCase()).toContain('not');
    expect(INDICATOR_TOOLTIPS.showSupportResistance.toLowerCase()).toContain('heuristic');
  });

  it('detects Indian vs US ticker market accurately for MarketContextStrip filtering', () => {
    expect(detectTickerMarket('NRBBEARING.NS')).toBe('india');
    expect(detectTickerMarket('HDFCBANK.BO')).toBe('india');
    expect(detectTickerMarket('^NSEI')).toBe('india');
    expect(detectTickerMarket('AAPL')).toBe('us');
    expect(detectTickerMarket('MSFT')).toBe('us');
  });

  it('greys out seasonality cells with insufficient sample counts (< min_samples)', () => {
    const lowSample = seasonalityCellClasses(4.5, false);
    expect(lowSample).toContain('opacity-70');
    expect(lowSample).toContain('text-slate-400');

    const strongPos = seasonalityCellClasses(3.2, true);
    expect(strongPos).toContain('emerald');

    const strongNeg = seasonalityCellClasses(-2.8, true);
    expect(strongNeg).toContain('rose');
  });
});
