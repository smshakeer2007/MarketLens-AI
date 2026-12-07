import React, { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Activity, RefreshCw } from 'lucide-react';
import { getMarketContext } from '../api/advanced';
import type { MarketContextItem } from '../types/advanced';

interface MarketContextStripProps {
  market?: 'india' | 'us' | 'all';
  compact?: boolean;
}

function fmtPct(val: number | null): string {
  if (val === null || val === undefined) return 'N/A';
  return `${val >= 0 ? '+' : ''}${val.toFixed(2)}%`;
}

function pctColor(val: number | null, invertForVix = false): string {
  if (val === null || val === undefined) return 'text-slate-400';
  const pos = invertForVix ? val < 0 : val >= 0;
  return pos ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400';
}

const ContextCard: React.FC<{ item: MarketContextItem }> = ({ item }) => {
  const isVix = item.kind === 'volatility';
  return (
    <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-3.5 space-y-2">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-xs font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
            <span>{item.name}</span>
            <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-500">
              {item.market}
            </span>
          </div>
          <div className="text-[10px] font-mono text-slate-400">{item.symbol}</div>
        </div>
        {item.available && item.level !== null ? (
          <div className="text-right">
            <div className="text-sm font-black font-mono text-slate-900 dark:text-white">
              {item.level.toLocaleString(undefined, { maximumFractionDigits: 2 })}
            </div>
            <div className={`text-[11px] font-mono font-bold ${pctColor(item.change_1d_pct, isVix)}`}>
              1D: {fmtPct(item.change_1d_pct)}
            </div>
          </div>
        ) : (
          <span className="text-xs text-slate-400">Not available</span>
        )}
      </div>

      {item.available && (
        <div className="grid grid-cols-3 gap-1.5 pt-1.5 border-t border-slate-100 dark:border-slate-800 text-[10px]">
          <div>
            <span className="text-slate-400 block">1M Chg</span>
            <span className={`font-mono font-semibold ${pctColor(item.change_1m_pct, isVix)}`}>
              {fmtPct(item.change_1m_pct)}
            </span>
          </div>
          <div>
            <span className="text-slate-400 block">vs 50 DMA</span>
            <span className={`font-mono font-semibold ${pctColor(item.vs_sma50_pct, isVix)}`}>
              {fmtPct(item.vs_sma50_pct)}
            </span>
          </div>
          <div>
            <span className="text-slate-400 block">vs 200 DMA</span>
            <span className={`font-mono font-semibold ${pctColor(item.vs_sma200_pct, isVix)}`}>
              {fmtPct(item.vs_sma200_pct)}
            </span>
          </div>
        </div>
      )}

      {isVix && item.available && item.vix_1y_percentile !== null && (
        <div className="pt-1 flex items-center justify-between text-[10px]">
          <span className="text-slate-500 dark:text-slate-400">1Y Percentile:</span>
          <span
            className={`px-2 py-0.5 rounded-full font-bold ${
              item.vix_1y_percentile > 75
                ? 'bg-rose-500/15 text-rose-600 dark:text-rose-400'
                : item.vix_1y_percentile < 25
                ? 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400'
                : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
            }`}
          >
            {item.vix_1y_percentile.toFixed(1)}% &middot; {item.vix_regime_label}
          </span>
        </div>
      )}
    </div>
  );
};

export const MarketContextStrip: React.FC<MarketContextStripProps> = ({
  market = 'all',
  compact = false,
}) => {
  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ['marketContext'],
    queryFn: () => getMarketContext(false),
    staleTime: 1000 * 60 * 15, // 15 minutes
    retry: 1,
  });

  const filteredItems = useMemo(() => {
    const items = data?.items ?? [];
    if (market === 'all') return items;
    return items.filter((it) => it.market === market);
  }, [data?.items, market]);

  if (isLoading) {
    return (
      <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-3.5 text-xs text-slate-400 animate-pulse">
        Loading market regime context…
      </div>
    );
  }

  if (!data || filteredItems.length === 0) return null;

  return (
    <div className={compact ? 'mb-5 space-y-2.5' : 'space-y-3'}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-1.5 font-bold text-slate-700 dark:text-slate-200">
          <Activity className="w-4 h-4 text-blue-500" />
          <span>
            Market Context{' '}
            {market === 'india' ? '(India)' : market === 'us' ? '(US)' : '(India & US Benchmarks + VIX)'}
          </span>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-slate-400">
          <span>Refreshed: {new Date(data.last_refreshed).toLocaleString()}</span>
          <button
            type="button"
            disabled={isFetching}
            onClick={() => refetch()}
            className="p-1 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 disabled:opacity-50"
            title="Refresh market context"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      <div
        className={`grid gap-3 ${
          market === 'all'
            ? 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-5'
            : market === 'india'
            ? 'grid-cols-1 sm:grid-cols-3'
            : 'grid-cols-1 sm:grid-cols-2'
        }`}
      >
        {filteredItems.map((item) => (
          <ContextCard key={item.symbol} item={item} />
        ))}
      </div>
    </div>
  );
};
