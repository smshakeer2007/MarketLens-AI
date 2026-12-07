/**
 * Phase 7 Backtester pure frontend utilities (tested in Vitest).
 */

export const MONTHS_ORDER = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] as const;

export function monthlyCellClasses(val: number | null | undefined): string {
  if (val === null || val === undefined) {
    return 'bg-slate-50 dark:bg-slate-900/30 text-slate-300 dark:text-slate-700';
  }
  if (val >= 5) return 'bg-emerald-500/25 text-emerald-700 dark:text-emerald-300 font-bold';
  if (val > 0) return 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400';
  if (val <= -5) return 'bg-rose-500/25 text-rose-700 dark:text-rose-300 font-bold';
  if (val < 0) return 'bg-rose-500/10 text-rose-700 dark:text-rose-400';
  return 'bg-slate-100 dark:bg-slate-800/40 text-slate-500';
}

export function sweepCellClasses(
  value: number,
  minVal: number,
  maxVal: number,
  sufficientTrades: boolean,
  isBest: boolean
): string {
  if (!sufficientTrades) {
    return 'bg-slate-100 dark:bg-slate-800/50 text-slate-400 dark:text-slate-500 opacity-65';
  }
  const ring = isBest ? ' ring-2 ring-amber-400 font-extrabold' : '';
  const span = maxVal - minVal;
  const ratio = span > 1e-9 ? (value - minVal) / span : 0.5;
  if (ratio >= 0.75) return `bg-emerald-500/30 text-emerald-800 dark:text-emerald-200${ring}`;
  if (ratio >= 0.5) return `bg-emerald-500/15 text-emerald-700 dark:text-emerald-300${ring}`;
  if (ratio >= 0.25) return `bg-amber-500/15 text-amber-800 dark:text-amber-300${ring}`;
  return `bg-rose-500/20 text-rose-700 dark:text-rose-300${ring}`;
}

export function parseNumberGrid(input: string): number[] {
  return Array.from(
    new Set(
      input
        .split(/[,\s]+/)
        .map((s) => s.trim())
        .filter(Boolean)
        .map(Number)
        .filter((n) => Number.isFinite(n))
    )
  ).sort((a, b) => a - b);
}

export function countValidSweepCombinations(
  buys: number[],
  sells: number[],
  stopsCount = 1
): number {
  let validPairs = 0;
  for (const b of buys) {
    for (const s of sells) {
      if (b > s) validPairs += 1;
    }
  }
  return validPairs * Math.max(1, stopsCount);
}

export function parseCustomTickers(input: string): string[] {
  return Array.from(
    new Set(
      input
        .split(/[,\s;\n]+/)
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean)
    )
  );
}
