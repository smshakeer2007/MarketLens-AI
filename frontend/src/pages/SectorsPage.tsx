import React, { Suspense, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getSectorHeatmap } from '../api/phase2';
import type { SectorHeatmapRow } from '../types/phase2';
import { RefreshCw, AlertTriangle, Info } from 'lucide-react';

const MarketContextStrip = React.lazy(() =>
  import('../components/MarketContextStrip').then((m) => ({ default: m.MarketContextStrip }))
);

const DISCLAIMER =
  'Sector index returns are computed from daily closing prices via yfinance. ' +
  'Values are approximate. EDUCATIONAL TOOL ONLY — NOT INVESTMENT ADVICE.';

const PERIODS = ['1M', '3M', '6M', '1Y'] as const;

function colorClass(val: number | null): string {
  if (val === null) return 'text-slate-400';
  if (val >= 10) return 'text-emerald-500 font-bold';
  if (val >= 3) return 'text-emerald-400';
  if (val >= 0) return 'text-slate-300';
  if (val >= -3) return 'text-orange-400';
  if (val >= -10) return 'text-red-400';
  return 'text-red-600 font-bold';
}

function bgColor(val: number | null): string {
  if (val === null) return 'bg-slate-800/30';
  if (val >= 10) return 'bg-emerald-500/20';
  if (val >= 3) return 'bg-emerald-400/10';
  if (val >= 0) return 'bg-slate-800/20';
  if (val >= -3) return 'bg-orange-400/10';
  if (val >= -10) return 'bg-red-400/10';
  return 'bg-red-500/20';
}

function fmt(val: number | null): string {
  if (val === null) return '—';
  return (val >= 0 ? '+' : '') + val.toFixed(2) + '%';
}

interface HeatmapTableProps {
  title: string;
  rows: SectorHeatmapRow[];
}

const HeatmapTable: React.FC<HeatmapTableProps> = ({ title, rows }) => (
  <div>
    <h3 className="text-sm font-bold uppercase tracking-wider text-slate-400 mb-3">{title}</h3>
    <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-fintech-cardBorder">
      <table className="w-full text-sm">
        <thead>
          <tr className="bg-slate-50 dark:bg-slate-800/60 border-b border-slate-200 dark:border-fintech-cardBorder">
            <th className="text-left px-4 py-2.5 font-semibold text-slate-600 dark:text-slate-400 min-w-[160px]">Sector</th>
            {PERIODS.map(p => (
              <th key={p} className="text-right px-4 py-2.5 font-semibold text-slate-600 dark:text-slate-400 w-24">{p}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.ticker}
              className="border-b border-slate-100 dark:border-slate-800/40 last:border-0 hover:bg-slate-50 dark:hover:bg-slate-800/30 transition"
            >
              <td className="px-4 py-3">
                <div className="font-semibold text-slate-900 dark:text-white text-xs">{row.label}</div>
                <div className="text-[11px] text-slate-400 mt-0.5">{row.ticker}</div>
              </td>
              {PERIODS.map(p => {
                const val = row.returns[p] ?? null;
                return (
                  <td key={p} className={`px-4 py-3 text-right ${bgColor(val)}`}>
                    <span className={`text-xs font-mono ${colorClass(val)}`}>{fmt(val)}</span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </div>
);

export const SectorsPage: React.FC = () => {
  const { data, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ['sectorHeatmap'],
    queryFn: getSectorHeatmap,
    staleTime: 1000 * 60 * 60 * 12, // 12 hours
    retry: 2,
  });

  const lastRefreshed = useMemo(() => {
    if (!data?.last_refreshed) return null;
    return new Date(data.last_refreshed).toLocaleString();
  }, [data?.last_refreshed]);

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-black text-slate-900 dark:text-white">Sector Heatmap</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            1M · 3M · 6M · 1Y price returns for Indian sector indices and US sector ETFs.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {lastRefreshed && (
            <span className="text-xs text-slate-400 flex items-center gap-1">
              <RefreshCw className="w-3 h-3" /> Last refreshed: {lastRefreshed}
            </span>
          )}
          <button
            onClick={() => refetch()}
            disabled={isFetching}
            className="px-3 py-1.5 text-xs font-semibold rounded-lg bg-blue-50 dark:bg-blue-950/50 text-blue-600 dark:text-blue-400 hover:bg-blue-100 dark:hover:bg-blue-900/50 disabled:opacity-50 transition"
          >
            {isFetching ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </div>

      {/* Full India & US Market Regime Context Strip */}
      <Suspense fallback={null}>
        <MarketContextStrip market="all" />
      </Suspense>

      {/* Disclaimer */}
      <div className="flex items-start gap-2 p-3 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800/40 text-xs text-amber-700 dark:text-amber-400">
        <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
        <span>{DISCLAIMER}</span>
      </div>

      {/* Loading state */}
      {isLoading && (
        <div className="flex items-center justify-center min-h-[40vh] text-slate-400 text-sm animate-pulse">
          Loading sector data…
        </div>
      )}

      {/* Error state */}
      {error && (
        <div className="flex items-center gap-2 p-4 rounded-xl bg-red-50 dark:bg-red-950/30 border border-red-200 dark:border-red-800/40 text-sm text-red-600 dark:text-red-400">
          <AlertTriangle className="w-5 h-5 shrink-0" />
          <span>Failed to load sector heatmap. The data source may be temporarily unavailable.</span>
        </div>
      )}

      {/* Data */}
      {data && (
        <div className="space-y-8">
          {/* Legend */}
          <div className="flex flex-wrap gap-3 text-[11px]">
            {[
              { label: '≥ +10%', cls: 'bg-emerald-500/20 text-emerald-500' },
              { label: '+3% to +10%', cls: 'bg-emerald-400/10 text-emerald-400' },
              { label: '0% to +3%', cls: 'bg-slate-200 dark:bg-slate-800 text-slate-500' },
              { label: '-3% to 0%', cls: 'bg-orange-400/10 text-orange-400' },
              { label: '≤ -10%', cls: 'bg-red-500/20 text-red-500' },
            ].map(item => (
              <span key={item.label} className={`px-2.5 py-1 rounded-full font-semibold ${item.cls}`}>
                {item.label}
              </span>
            ))}
            <span className="px-2.5 py-1 rounded-full font-semibold bg-slate-800/30 text-slate-400">— = No data</span>
          </div>

          <HeatmapTable title="🇮🇳 Indian Sector Indices (NSE)" rows={data.india} />
          <HeatmapTable title="🇺🇸 US Sector ETFs" rows={data.us} />

          {/* Disclaimer */}
          <div className="flex items-start gap-2 text-xs text-slate-400 mt-2">
            <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>{data.disclaimer}</span>
          </div>
        </div>
      )}
    </div>
  );
};

export default SectorsPage;
