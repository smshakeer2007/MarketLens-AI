/**
 * Phase 6 Advanced Analysis Utilities:
 * - localStorage persistence for chart overlay toggles (wrapped in try/catch)
 * - Plain-English beginner tooltips for all chart overlays
 * - Market detection & seasonality cell styling helpers
 */

export const OVERLAY_STORAGE_KEY = 'marketlens_chart_overlays_v1';

export interface ChartOverlayPrefs {
  showSMA20: boolean;
  showSMA50: boolean;
  showSMA200: boolean;
  showEMA20: boolean;
  showEMA50: boolean;
  showBollinger: boolean;
  showSupertrend: boolean;
  showParabolicSar: boolean;
  showIchimoku: boolean;
  showObv: boolean;
  showAnchoredVwap: boolean;
  showRollingVwap20: boolean;
  showRollingVwap50: boolean;
  showFibonacci: boolean;
  showSupportResistance: boolean;
}

export const DEFAULT_OVERLAY_PREFS: ChartOverlayPrefs = {
  showSMA20: true,
  showSMA50: true,
  showSMA200: false,
  showEMA20: false,
  showEMA50: false,
  showBollinger: false,
  showSupertrend: false,
  showParabolicSar: false,
  showIchimoku: false,
  showObv: false,
  showAnchoredVwap: false,
  showRollingVwap20: false,
  showRollingVwap50: false,
  showFibonacci: false,
  showSupportResistance: false,
};

export function loadOverlayPrefs(): ChartOverlayPrefs {
  try {
    const raw = window.localStorage.getItem(OVERLAY_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_OVERLAY_PREFS };
    const parsed = JSON.parse(raw) as Partial<ChartOverlayPrefs>;
    const merged: ChartOverlayPrefs = { ...DEFAULT_OVERLAY_PREFS };
    (Object.keys(DEFAULT_OVERLAY_PREFS) as Array<keyof ChartOverlayPrefs>).forEach((k) => {
      if (typeof parsed[k] === 'boolean') {
        merged[k] = parsed[k] as boolean;
      }
    });
    return merged;
  } catch {
    return { ...DEFAULT_OVERLAY_PREFS };
  }
}

export function saveOverlayPrefs(prefs: ChartOverlayPrefs): void {
  try {
    window.localStorage.setItem(OVERLAY_STORAGE_KEY, JSON.stringify(prefs));
  } catch {
    // Ignore storage quota or private-mode security errors
  }
}

export function hasAnyAdvancedOverlay(prefs: ChartOverlayPrefs): boolean {
  return (
    prefs.showSupertrend ||
    prefs.showParabolicSar ||
    prefs.showIchimoku ||
    prefs.showObv ||
    prefs.showAnchoredVwap ||
    prefs.showRollingVwap20 ||
    prefs.showRollingVwap50 ||
    prefs.showFibonacci ||
    prefs.showSupportResistance
  );
}

export function detectTickerMarket(ticker: string): 'india' | 'us' {
  const clean = ticker.trim().toUpperCase();
  if (clean.endsWith('.NS') || clean.endsWith('.BO') || clean === '^NSEI' || clean === '^BSESN' || clean === '^NSEBANK' || clean === '^INDIAVIX') {
    return 'india';
  }
  return 'us';
}

export function seasonalityCellClasses(avgPct: number | null, sufficient: boolean): string {
  if (!sufficient || avgPct === null) {
    return 'bg-slate-100 dark:bg-slate-800/40 text-slate-400 dark:text-slate-500 border-slate-200 dark:border-slate-800 opacity-70';
  }
  if (avgPct >= 2.0) {
    return 'bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 border-emerald-500/30';
  }
  if (avgPct > 0) {
    return 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border-emerald-500/20';
  }
  if (avgPct <= -2.0) {
    return 'bg-rose-500/20 text-rose-700 dark:text-rose-300 border-rose-500/30';
  }
  return 'bg-rose-500/10 text-rose-700 dark:text-rose-400 border-rose-500/20';
}

export const INDICATOR_TOOLTIPS: Record<keyof ChartOverlayPrefs, string> = {
  showSMA20: '20-day Simple Moving Average: average closing price over the last 20 trading sessions (short-term trend).',
  showSMA50: '50-day Simple Moving Average: medium-term trend benchmark often watched by institutions.',
  showSMA200: '200-day Simple Moving Average: widely used long-term trend filter.',
  showEMA20: '20-day Exponential Moving Average: weights recent prices more heavily than SMA 20.',
  showEMA50: '50-day Exponential Moving Average: medium-term average with faster reaction to recent moves.',
  showBollinger: 'Bollinger Bands (20, 2σ): volatility envelope ±2 standard deviations around the 20-day average.',
  showSupertrend: 'Supertrend (ATR 10, 3×): volatility-adjusted trailing trend line. Green below price = uptrend; red above price = downtrend.',
  showParabolicSar: 'Parabolic SAR (0.02 / 0.20): trailing stop-and-reverse dots below price in uptrends and above price in downtrends.',
  showIchimoku: 'Ichimoku Cloud (9/26/52, +26 forward): equilibrium lines (Tenkan/Kijun) and forward-displaced cloud (Span A & B) showing support/resistance zones.',
  showObv: 'On-Balance Volume (sub-panel): cumulative volume adding volume on up-days and subtracting on down-days to spot accumulation/distribution.',
  showAnchoredVwap: 'Anchored VWAP (NOT daily-reset intraday VWAP): volume-weighted average price accumulated from the selected anchor date onward.',
  showRollingVwap20: 'Rolling 20-Day VWAP (NOT intraday VWAP): trailing 20-trading-day volume-weighted average price.',
  showRollingVwap50: 'Rolling 50-Day VWAP (NOT intraday VWAP): trailing 50-trading-day volume-weighted average price.',
  showFibonacci: 'Fibonacci Retracement (23.6%–78.6%): horizontal reference levels between the most recent major swing high and swing low.',
  showSupportResistance: 'Heuristic Support & Resistance Zones: clustered historical pivot highs/lows with touch counts. Summarizes past price reactions, not guaranteed barriers.',
};
