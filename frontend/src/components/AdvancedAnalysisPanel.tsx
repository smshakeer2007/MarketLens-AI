import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, Calendar, Compass, Layers, Info } from 'lucide-react';
import { getAdvancedIndicators, getMultiTimeframe, getSeasonality } from '../api/advanced';
import { seasonalityCellClasses } from '../utils/advancedUtils';
import { ProvisionalBadge } from './ProvisionalBadge';

interface AdvancedAnalysisPanelProps {
  ticker: string;
  selectedRange: string;
}

function fmtSigned(val: number | null, suffix = '%', digits = 2): string {
  if (val === null || val === undefined) return 'N/A';
  return `${val >= 0 ? '+' : ''}${val.toFixed(digits)}${suffix}`;
}

function trendBadgeClass(state: string): string {
  if (state === 'Bullish') return 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300';
  if (state === 'Bearish') return 'bg-rose-500/15 text-rose-700 dark:text-rose-300';
  if (state === 'Not enough history') return 'bg-slate-100 dark:bg-slate-800 text-slate-400';
  return 'bg-amber-500/15 text-amber-700 dark:text-amber-300';
}

export const AdvancedAnalysisPanel: React.FC<AdvancedAnalysisPanelProps> = ({
  ticker,
  selectedRange,
}) => {
  const [minSamples, setMinSamples] = useState<number>(5);

  const { data: mtf, isLoading: mtfLoading } = useQuery({
    queryKey: ['multiTimeframe', ticker],
    queryFn: () => getMultiTimeframe(ticker),
    staleTime: 1000 * 60 * 5,
    retry: 1,
  });

  const { data: seas, isLoading: seasLoading } = useQuery({
    queryKey: ['seasonality', ticker, minSamples],
    queryFn: () => getSeasonality(ticker, minSamples),
    staleTime: 1000 * 60 * 15,
    retry: 1,
  });

  const { data: adv, isLoading: advLoading } = useQuery({
    queryKey: ['advancedIndicatorsSummary', ticker, selectedRange],
    queryFn: () => getAdvancedIndicators(ticker, selectedRange),
    staleTime: 1000 * 60 * 5,
    retry: 1,
  });

  return (
    <div className="space-y-6">
      {/* 1. Multi-Timeframe Alignment Matrix */}
      <div className="rounded-2xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Layers className="w-5 h-5 text-blue-600 dark:text-blue-400" />
            <div>
              <h2 className="text-base font-bold text-slate-900 dark:text-white">
                Multi-Timeframe Alignment (Daily &middot; Weekly &middot; Monthly)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Resampled from cached daily bars with MarketLens&apos;s unchanged Signal Score weights.
              </p>
            </div>
          </div>
          {mtf && (
            <span className="px-3 py-1.5 rounded-full text-xs font-bold bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
              {mtf.agreement_summary}
            </span>
          )}
        </div>

        {mtfLoading ? (
          <div className="py-8 text-center text-xs text-slate-400 animate-pulse">
            Resampling daily bars into weekly and monthly timeframes…
          </div>
        ) : mtf ? (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-2 text-left">Timeframe</th>
                    <th className="py-2 text-right">Bars</th>
                    <th className="py-2 text-center">Trend State</th>
                    <th className="py-2 text-right">RSI (14)</th>
                    <th className="py-2 text-center">MACD</th>
                    <th className="py-2 text-right">vs SMA 50</th>
                    <th className="py-2 text-right">vs SMA 200</th>
                    <th className="py-2 text-right">Signal Score</th>
                  </tr>
                </thead>
                <tbody>
                  {mtf.timeframes.map((tf) => (
                    <tr
                      key={tf.timeframe}
                      className="border-b border-slate-100 dark:border-slate-800/60 last:border-0"
                    >
                      <td className="py-3 font-bold text-slate-900 dark:text-white">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span>{tf.label}</span>
                          {tf.is_provisional && (
                            <ProvisionalBadge isProvisional={tf.is_provisional} asOf={tf.as_of} compact />
                          )}
                        </div>
                        {tf.last_bar_date && (
                          <span className="block text-[10px] font-normal font-mono text-slate-400">
                            Latest: {tf.last_bar_date}
                          </span>
                        )}
                      </td>
                      <td className="py-3 text-right font-mono text-slate-500">{tf.bars_count}</td>
                      <td className="py-3 text-center">
                        <span className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${trendBadgeClass(tf.trend_state)}`}>
                          {tf.trend_state}
                        </span>
                      </td>
                      <td className="py-3 text-right font-mono">
                        {tf.available && tf.rsi_14 !== null ? tf.rsi_14.toFixed(1) : 'N/A'}
                      </td>
                      <td className="py-3 text-center">
                        <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${trendBadgeClass(tf.macd_state)}`}>
                          {tf.macd_state}
                        </span>
                      </td>
                      <td className="py-3 text-right font-mono">
                        {tf.price_vs_sma50_pct !== null ? fmtSigned(tf.price_vs_sma50_pct) : 'N/A'}
                      </td>
                      <td className="py-3 text-right font-mono">
                        {tf.price_vs_sma200_pct !== null ? fmtSigned(tf.price_vs_sma200_pct) : 'N/A'}
                      </td>
                      <td className="py-3 text-right font-mono font-bold">
                        {tf.available && tf.signal_score !== null ? (
                          <span className={tf.signal_score >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}>
                            {tf.signal_score >= 0 ? '+' : ''}
                            {tf.signal_score.toFixed(1)}
                            <span className="block text-[10px] font-normal text-slate-400">{tf.signal_label}</span>
                          </span>
                        ) : (
                          <span className="text-slate-400 font-normal">Not enough history</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 flex items-start gap-1.5">
              <Info className="w-3.5 h-3.5 text-blue-500 shrink-0 mt-0.5" />
              <span>{mtf.methodology_note}</span>
            </p>
          </>
        ) : null}
      </div>

      {/* 2. Seasonality Heatmaps (Calendar Month & Weekday) */}
      <div className="rounded-2xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Calendar className="w-5 h-5 text-purple-600 dark:text-purple-400" />
            <div>
              <h2 className="text-base font-bold text-slate-900 dark:text-white">
                Historical Seasonality (Calendar Month &amp; Weekday)
              </h2>
              {seas && (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  History: {seas.history_start ?? 'N/A'} to {seas.history_end ?? 'N/A'} ({seas.years_covered} yrs)
                </p>
              )}
            </div>
          </div>

          <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
            <span className="font-semibold">Min samples per cell:</span>
            <select
              value={minSamples}
              onChange={(e) => setMinSamples(Number(e.target.value))}
              className="px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono"
            >
              {[3, 5, 10, 15].map((n) => (
                <option key={n} value={n}>
                  n &ge; {n}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="p-3 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800/60 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
          <span>
            <strong>Historical &amp; Descriptive Only — NOT Predictive:</strong> Calendar seasonality summarizes past
            returns and win rates. Cells with fewer than {minSamples} observations are greyed out as insufficient sample
            size.
          </span>
        </div>

        {seasLoading ? (
          <div className="py-8 text-center text-xs text-slate-400 animate-pulse">
            Computing calendar month and weekday seasonality from maximum history…
          </div>
        ) : seas ? (
          <div className="space-y-5">
            {/* Monthly 12-Cell Grid */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                Average Monthly Return &amp; Win Rate (Jan &ndash; Dec)
              </h3>
              <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 gap-2.5">
                {seas.monthly.map((b) => (
                  <div
                    key={b.key}
                    title={
                      b.sufficient_samples
                        ? `${b.label}: Avg ${fmtSigned(b.avg_return_pct)}, Median ${fmtSigned(b.median_return_pct)}, Win rate ${b.win_rate_pct}% (n=${b.sample_count})`
                        : `${b.label}: Only ${b.sample_count} observations (fewer than ${seas.min_samples} required)`
                    }
                    className={`rounded-xl border p-2.5 text-center transition ${seasonalityCellClasses(
                      b.avg_return_pct,
                      b.sufficient_samples
                    )}`}
                  >
                    <div className="text-[11px] font-bold">{b.label}</div>
                    {b.sufficient_samples && b.avg_return_pct !== null ? (
                      <>
                        <div className="text-sm font-black font-mono mt-0.5">
                          {fmtSigned(b.avg_return_pct)}
                        </div>
                        <div className="text-[10px] font-mono opacity-80">
                          Win {b.win_rate_pct?.toFixed(0)}% &middot; n={b.sample_count}
                        </div>
                      </>
                    ) : (
                      <div className="text-[10px] mt-1 font-mono">
                        Low sample (n={b.sample_count})
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Weekday 5-Cell Grid */}
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                Average Daily Return by Weekday (Mon &ndash; Fri)
              </h3>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                {seas.weekday.map((b) => (
                  <div
                    key={b.key}
                    className={`rounded-xl border p-3 text-center ${seasonalityCellClasses(
                      b.avg_return_pct,
                      b.sufficient_samples
                    )}`}
                  >
                    <div className="text-xs font-bold">{b.label}</div>
                    {b.sufficient_samples && b.avg_return_pct !== null ? (
                      <>
                        <div className="text-sm font-black font-mono mt-0.5">
                          {fmtSigned(b.avg_return_pct, '%', 3)}
                        </div>
                        <div className="text-[10px] font-mono opacity-80">
                          Win {b.win_rate_pct?.toFixed(1)}% &middot; n={b.sample_count}
                        </div>
                      </>
                    ) : (
                      <div className="text-[10px] mt-1 font-mono">Low sample (n={b.sample_count})</div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : null}
      </div>

      {/* 3. Fibonacci Retracement & Heuristic Support / Resistance Reference Tables */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Fibonacci Table */}
        <div className="rounded-2xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Compass className="w-4 h-4 text-amber-500" />
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              Fibonacci Retracement Levels ({selectedRange.toUpperCase()})
            </h3>
          </div>
          {advLoading ? (
            <div className="py-6 text-center text-xs text-slate-400 animate-pulse">Calculating swing levels…</div>
          ) : adv?.fibonacci.available ? (
            <>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">{adv.fibonacci.note}</p>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/20 border border-emerald-200 dark:border-emerald-900/50">
                  <div className="text-[10px] text-slate-500">Swing High ({adv.fibonacci.swing_high_date})</div>
                  <div className="font-mono font-bold text-emerald-700 dark:text-emerald-300">
                    {adv.fibonacci.swing_high_price?.toFixed(2)}
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-rose-50 dark:bg-rose-950/20 border border-rose-200 dark:border-rose-900/50">
                  <div className="text-[10px] text-slate-500">Swing Low ({adv.fibonacci.swing_low_date})</div>
                  <div className="font-mono font-bold text-rose-700 dark:text-rose-300">
                    {adv.fibonacci.swing_low_price?.toFixed(2)}
                  </div>
                </div>
              </div>
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-1.5 text-left">Retracement Ratio</th>
                    <th className="py-1.5 text-right">Reference Price</th>
                  </tr>
                </thead>
                <tbody>
                  {adv.fibonacci.levels.map((lv) => (
                    <tr key={lv.ratio_pct} className="border-b border-slate-100 dark:border-slate-800/50 font-mono">
                      <td className="py-1.5 font-semibold">{lv.ratio_pct.toFixed(1)}%</td>
                      <td className="py-1.5 text-right font-bold">{lv.price.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : (
            <p className="text-xs text-slate-400">Not available for the selected range.</p>
          )}
        </div>

        {/* Heuristic Support / Resistance Zones */}
        <div className="rounded-2xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              Support &amp; Resistance Zones
            </h3>
            <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-amber-500/15 text-amber-700 dark:text-amber-300">
              Heuristic
            </span>
          </div>
          {advLoading ? (
            <div className="py-6 text-center text-xs text-slate-400 animate-pulse">Clustering historical pivots…</div>
          ) : adv && adv.support_resistance.zones.length > 0 ? (
            <>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                {adv.support_resistance.heuristic_note}
              </p>
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-1.5 text-left">Type</th>
                    <th className="py-1.5 text-right">Price Band</th>
                    <th className="py-1.5 text-right">Touches</th>
                    <th className="py-1.5 text-right">Last Touch</th>
                    <th className="py-1.5 text-right">Distance</th>
                  </tr>
                </thead>
                <tbody>
                  {adv.support_resistance.zones.map((z, idx) => (
                    <tr key={idx} className="border-b border-slate-100 dark:border-slate-800/50 font-mono">
                      <td className="py-1.5">
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-bold uppercase ${
                            z.kind === 'support'
                              ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                              : 'bg-rose-500/15 text-rose-700 dark:text-rose-300'
                          }`}
                        >
                          {z.kind}
                        </span>
                      </td>
                      <td className="py-1.5 text-right">
                        {z.low_price === z.high_price
                          ? z.mid_price.toFixed(2)
                          : `${z.low_price.toFixed(2)} – ${z.high_price.toFixed(2)}`}
                      </td>
                      <td className="py-1.5 text-right font-bold">{z.touch_count}</td>
                      <td className="py-1.5 text-right text-slate-500">{z.last_touch_date}</td>
                      <td className={`py-1.5 text-right ${z.distance_pct >= 0 ? 'text-rose-500' : 'text-emerald-500'}`}>
                        {fmtSigned(z.distance_pct)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : (
            <p className="text-xs text-slate-400">No clustered pivot zones detected in this range.</p>
          )}
        </div>
      </div>
    </div>
  );
};
