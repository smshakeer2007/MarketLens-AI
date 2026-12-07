/**
 * RelativeStrengthChart
 * Toggleable overlay / sub-chart showing stock RS vs benchmark (and optionally
 * vs sector index), rebased to 100.  Uses Recharts LineChart.
 *
 * Shows loading / empty / error states; includes grounded text summary.
 * No fabricated data — values come directly from the backend.
 */
import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ReferenceLine,
} from 'recharts';
import { getRelativeStrength } from '../api/phase2';
import { AlertTriangle, Info, TrendingUp } from 'lucide-react';

interface Props {
  ticker: string;
  sector?: string | null;
}

const PERIODS = ['6mo', '1y', '2y'] as const;
type Period = typeof PERIODS[number];

export const RelativeStrengthChart: React.FC<Props> = ({ ticker, sector }) => {
  const [period, setPeriod] = useState<Period>('1y');
  const [showSector, setShowSector] = useState(true);

  const { data, isLoading, error } = useQuery({
    queryKey: ['relativeStrength', ticker, sector, period],
    queryFn: () => getRelativeStrength(ticker, sector, period),
    staleTime: 1000 * 60 * 60 * 12,
    retry: 1,
  });

  // Merge benchmark and sector series on date
  const chartData = React.useMemo(() => {
    if (!data?.rs_vs_benchmark?.length) return [];
    const benchMap = new Map(data.rs_vs_benchmark.map(p => [p.date, p.rs]));
    const sectorMap = new Map((data.rs_vs_sector ?? []).map(p => [p.date, p.rs]));
    const dates = Array.from(benchMap.keys()).sort();
    return dates.map(d => ({
      date: d,
      bench: benchMap.get(d) ?? null,
      sector: sectorMap.get(d) ?? null,
    }));
  }, [data]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-40 text-slate-400 text-sm animate-pulse">
        Computing relative strength…
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex items-center gap-2 p-3 rounded-xl bg-red-50 dark:bg-red-950/30 border border-red-200 dark:border-red-800/40 text-xs text-red-600 dark:text-red-400">
        <AlertTriangle className="w-4 h-4 shrink-0" />
        Relative strength data unavailable.
      </div>
    );
  }

  if (!data || !data.rs_vs_benchmark.length) {
    return (
      <div className="p-4 text-center text-sm text-slate-400">
        Insufficient price data to compute relative strength.
      </div>
    );
  }

  const hasSector = (data.rs_vs_sector?.length ?? 0) > 0;

  return (
    <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm space-y-4">
      {/* Title row */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <TrendingUp className="w-5 h-5 text-blue-500" />
          <h3 className="font-bold text-slate-900 dark:text-white text-sm">
            Relative Strength vs {data.benchmark}
          </h3>
          {data.latest_rs_vs_benchmark !== null && (
            <span className={`text-xs font-bold px-2 py-0.5 rounded-full ${
              data.latest_rs_vs_benchmark >= 100
                ? 'bg-emerald-100 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300'
                : 'bg-red-100 dark:bg-red-950/60 text-red-700 dark:text-red-300'
            }`}>
              {data.latest_rs_vs_benchmark.toFixed(1)}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {/* Period selector */}
          <div className="flex rounded-lg overflow-hidden border border-slate-200 dark:border-slate-700 text-xs">
            {PERIODS.map(p => (
              <button
                key={p}
                onClick={() => setPeriod(p)}
                className={`px-2.5 py-1 font-semibold transition ${
                  period === p
                    ? 'bg-blue-600 text-white'
                    : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`}
              >
                {p === '6mo' ? '6M' : p === '1y' ? '1Y' : '2Y'}
              </button>
            ))}
          </div>

          {/* Sector toggle */}
          {hasSector && data.sector_index && (
            <button
              onClick={() => setShowSector(s => !s)}
              className={`px-2.5 py-1 text-xs font-semibold rounded-lg border transition ${
                showSector
                  ? 'bg-purple-100 dark:bg-purple-950/50 border-purple-300 dark:border-purple-700 text-purple-700 dark:text-purple-300'
                  : 'border-slate-200 dark:border-slate-700 text-slate-500 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
              }`}
            >
              vs {data.sector_index}
            </button>
          )}
        </div>
      </div>

      {/* Chart */}
      <ResponsiveContainer width="100%" height={220}>
        <LineChart data={chartData} margin={{ top: 4, right: 8, left: 0, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
          <XAxis
            dataKey="date"
            tick={{ fontSize: 10, fill: '#94a3b8' }}
            tickFormatter={d => d.slice(0, 7)}
            interval="preserveStartEnd"
          />
          <YAxis
            tick={{ fontSize: 10, fill: '#94a3b8' }}
            tickFormatter={v => v.toFixed(0)}
            domain={['auto', 'auto']}
            width={40}
          />
          <Tooltip
            formatter={(val, name) => [
              val != null ? (val as number).toFixed(2) : '—',
              name === 'bench' ? `vs ${data.benchmark}` : `vs ${data.sector_index}`,
            ]}
            labelFormatter={(l) => String(l)}
            contentStyle={{
              background: 'rgba(15,23,42,0.95)',
              border: '1px solid rgba(99,102,241,0.2)',
              borderRadius: 8,
              fontSize: 11,
            }}
          />
          <Legend
            formatter={(value) =>
              value === 'bench' ? `RS vs ${data.benchmark}` : `RS vs ${data.sector_index}`
            }
            wrapperStyle={{ fontSize: 11 }}
          />
          <ReferenceLine y={100} stroke="#6366f1" strokeDasharray="4 2" strokeWidth={1.5} />
          <Line
            type="monotone"
            dataKey="bench"
            stroke="#3b82f6"
            strokeWidth={2}
            dot={false}
            connectNulls
          />
          {hasSector && showSector && (
            <Line
              type="monotone"
              dataKey="sector"
              stroke="#a855f7"
              strokeWidth={1.5}
              dot={false}
              strokeDasharray="4 2"
              connectNulls
            />
          )}
        </LineChart>
      </ResponsiveContainer>

      {/* Grounded summary */}
      {data.summary && (
        <div className="flex items-start gap-2 p-3 rounded-xl bg-blue-50 dark:bg-blue-950/30 border border-blue-100 dark:border-blue-900/40 text-xs text-slate-700 dark:text-slate-300">
          <Info className="w-3.5 h-3.5 text-blue-500 shrink-0 mt-0.5" />
          <span>{data.summary}</span>
        </div>
      )}

      {/* Rebased disclaimer */}
      <p className="text-[11px] text-slate-400">
        Rebased to 100 at start of period. RS {">"} 100 means the stock has outperformed the reference on a price-return basis.
        Computed from daily closing prices. EDUCATIONAL TOOL ONLY.
      </p>
    </div>
  );
};

export default RelativeStrengthChart;
