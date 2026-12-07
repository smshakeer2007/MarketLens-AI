import React, { useMemo, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Dices,
  Grid,
  GitBranch,
  Play,
  Star,
} from 'lucide-react';
import { runMonteCarlo, runParameterSweep, runWalkForward } from '../../api/backtestV2';
import type {
  BacktestRequestV2,
  MonteCarloResponse,
  SweepMetric,
  SweepResponse,
  WalkForwardResponse,
} from '../../types/backtestV2';
import {
  countValidSweepCombinations,
  parseNumberGrid,
  sweepCellClasses,
} from '../../utils/backtestUtils';

interface BacktestAnalyticsPanelsProps {
  baseConfig: BacktestRequestV2;
  currSym: string;
}

export const BacktestAnalyticsPanels: React.FC<BacktestAnalyticsPanelsProps> = ({
  baseConfig,
  currSym,
}) => {
  // Collapsible section toggles (collapsed by default so main page stays clean)
  const [openWf, setOpenWf] = useState(false);
  const [openSweep, setOpenSweep] = useState(false);
  const [openMc, setOpenMc] = useState(false);

  // Walk-Forward controls
  const [wfMode, setWfMode] = useState<'split' | 'rolling'>('split');
  const [wfInSamplePct, setWfInSamplePct] = useState(70);
  const [wfTrainBars, setWfTrainBars] = useState(504);
  const [wfTestBars, setWfTestBars] = useState(126);
  const [wfMetric, setWfMetric] = useState<'sharpe' | 'cagr' | 'return' | 'profit_factor'>('sharpe');
  const [wfResult, setWfResult] = useState<WalkForwardResponse | null>(null);
  const [wfError, setWfError] = useState<string | null>(null);

  // Sweep controls
  const [sweepBuysStr, setSweepBuysStr] = useState('0, 10, 20, 30, 40, 50');
  const [sweepSellsStr, setSweepSellsStr] = useState('-40, -30, -20, -10, 0');
  const [sweepStopsStr, setSweepStopsStr] = useState('');
  const [sweepMetric, setSweepMetric] = useState<SweepMetric>('sharpe');
  const [selectedStopSlice, setSelectedStopSlice] = useState<number | null>(null);
  const [sweepResult, setSweepResult] = useState<SweepResponse | null>(null);
  const [sweepError, setSweepError] = useState<string | null>(null);

  // Monte Carlo controls
  const [mcRuns, setMcRuns] = useState(1000);
  const [mcSeed, setMcSeed] = useState('42');
  const [mcMinTrades, setMcMinTrades] = useState(20);
  const [mcResult, setMcResult] = useState<MonteCarloResponse | null>(null);
  const [mcError, setMcError] = useState<string | null>(null);

  const wfMut = useMutation({
    mutationFn: () =>
      runWalkForward({
        ...baseConfig,
        mode: wfMode,
        in_sample_pct: wfInSamplePct,
        train_bars: wfTrainBars,
        test_bars: wfTestBars,
        optimize_metric: wfMetric,
        buy_grid: [10, 20, 30, 40],
        sell_grid: [-30, -20, -10, 0],
      }),
    onSuccess: (res) => {
      setWfResult(res);
      setWfError(null);
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setWfError(detail || 'Walk-forward validation failed.');
    },
  });

  const parsedSweepBuys = useMemo(() => parseNumberGrid(sweepBuysStr), [sweepBuysStr]);
  const parsedSweepSells = useMemo(() => parseNumberGrid(sweepSellsStr), [sweepSellsStr]);
  const parsedSweepStops = useMemo(() => {
    const nums = parseNumberGrid(sweepStopsStr).filter((x) => x > 0);
    return nums.length > 0 ? [null, ...nums] : [null];
  }, [sweepStopsStr]);
  const sweepComboCount = useMemo(
    () => countValidSweepCombinations(parsedSweepBuys, parsedSweepSells, parsedSweepStops.length),
    [parsedSweepBuys, parsedSweepSells, parsedSweepStops]
  );

  const sweepMut = useMutation({
    mutationFn: () =>
      runParameterSweep({
        ...baseConfig,
        buy_thresholds: parsedSweepBuys,
        sell_thresholds: parsedSweepSells,
        stop_loss_pcts: parsedSweepStops.length > 1 ? parsedSweepStops : null,
        metric: sweepMetric,
        in_sample_pct: 70,
      }),
    onSuccess: (res) => {
      setSweepResult(res);
      setSelectedStopSlice(res.best_cell?.stop_loss_pct ?? res.stop_loss_pcts[0] ?? null);
      setSweepError(null);
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setSweepError(detail || 'Parameter sweep failed.');
    },
  });

  const mcMut = useMutation({
    mutationFn: () =>
      runMonteCarlo({
        ...baseConfig,
        n_runs: mcRuns,
        seed: mcSeed.trim() ? Number(mcSeed.trim()) : null,
        min_trades: mcMinTrades,
      }),
    onSuccess: (res) => {
      setMcResult(res);
      setMcError(null);
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setMcError(detail || 'Monte Carlo simulation failed.');
    },
  });

  const sweepSliceCells = useMemo(() => {
    if (!sweepResult) return [];
    return sweepResult.cells.filter((c) => c.stop_loss_pct === selectedStopSlice);
  }, [sweepResult, selectedStopSlice]);

  const sweepBounds = useMemo(() => {
    const valid = sweepSliceCells.filter((c) => c.sufficient_trades).map((c) => c.metric_value);
    const pool = valid.length > 0 ? valid : sweepSliceCells.map((c) => c.metric_value);
    if (pool.length === 0) return { min: 0, max: 1 };
    return { min: Math.min(...pool), max: Math.max(...pool) };
  }, [sweepSliceCells]);

  return (
    <div className="space-y-4">
      {/* 1. WALK-FORWARD & OUT-OF-SAMPLE VALIDATION */}
      <div className="rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder overflow-hidden">
        <button
          type="button"
          onClick={() => setOpenWf(!openWf)}
          className="w-full px-5 py-4 flex items-center justify-between text-left hover:bg-slate-50 dark:hover:bg-slate-900/40 transition"
        >
          <div className="flex items-center gap-2.5">
            {openWf ? <ChevronDown className="w-4 h-4 text-indigo-500" /> : <ChevronRight className="w-4 h-4 text-slate-400" />}
            <GitBranch className="w-4 h-4 text-indigo-500" />
            <div>
              <div className="text-sm font-bold text-slate-900 dark:text-white">
                Out-of-Sample Split &amp; Rolling Walk-Forward Validation
              </div>
              <div className="text-[11px] text-slate-500">
                Select parameters strictly on training windows and test unchanged on unseen future bars.
              </div>
            </div>
          </div>
          <span className="text-[11px] font-semibold text-indigo-600 dark:text-indigo-400">
            {openWf ? 'Collapse' : 'Expand'}
          </span>
        </button>

        {openWf && (
          <div className="px-5 pb-5 pt-2 border-t border-slate-100 dark:border-slate-800 space-y-4">
            <div className="p-3 rounded-xl bg-blue-50 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-800 text-[11px] text-blue-900 dark:text-blue-200">
              <strong>Strict Zero-Leakage Rule:</strong> Entry/exit thresholds are selected using ONLY each training/in-sample window and applied unchanged to the following out-of-sample test window. Parameters must NEVER be selected using the test window.
            </div>

            <div className="flex flex-wrap items-end gap-3 text-xs">
              <div>
                <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Mode</label>
                <select
                  value={wfMode}
                  onChange={(e) => setWfMode(e.target.value as 'split' | 'rolling')}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                >
                  <option value="split">Chronological IS / OOS Split</option>
                  <option value="rolling">Rolling Walk-Forward</option>
                </select>
              </div>
              {wfMode === 'split' ? (
                <div>
                  <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">In-Sample %</label>
                  <input
                    type="number"
                    min={50}
                    max={85}
                    value={wfInSamplePct}
                    onChange={(e) => setWfInSamplePct(Number(e.target.value))}
                    className="w-20 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                  />
                </div>
              ) : (
                <>
                  <div>
                    <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Train Bars (~2y=504)</label>
                    <input
                      type="number"
                      min={90}
                      max={1260}
                      value={wfTrainBars}
                      onChange={(e) => setWfTrainBars(Number(e.target.value))}
                      className="w-24 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    />
                  </div>
                  <div>
                    <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Test Bars (~6m=126)</label>
                    <input
                      type="number"
                      min={30}
                      max={504}
                      value={wfTestBars}
                      onChange={(e) => setWfTestBars(Number(e.target.value))}
                      className="w-24 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    />
                  </div>
                </>
              )}
              <div>
                <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Optimize Metric</label>
                <select
                  value={wfMetric}
                  onChange={(e) => setWfMetric(e.target.value as 'sharpe' | 'cagr' | 'return' | 'profit_factor')}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                >
                  <option value="sharpe">Sharpe Ratio</option>
                  <option value="cagr">CAGR %</option>
                  <option value="return">Total Return %</option>
                  <option value="profit_factor">Profit Factor</option>
                </select>
              </div>
              <button
                type="button"
                disabled={wfMut.isPending}
                onClick={() => wfMut.mutate()}
                className="px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-bold flex items-center gap-1.5"
              >
                <Play className="w-3.5 h-3.5 fill-current" />
                {wfMut.isPending ? 'Running…' : 'Run Validation'}
              </button>
            </div>

            {wfError && (
              <div className="p-3 rounded-lg bg-rose-50 dark:bg-rose-950/30 border border-rose-200 text-xs text-rose-600">
                {wfError}
              </div>
            )}

            {wfResult && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-800 text-xs">
                  <div>
                    <span className="font-bold">Degradation Diagnosis: </span>
                    <span
                      className={`px-2 py-0.5 rounded-full font-bold ${
                        wfResult.degradation_label.includes('Stable')
                          ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                          : wfResult.degradation_label.includes('Moderate')
                          ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                          : 'bg-rose-500/15 text-rose-700 dark:text-rose-300'
                      }`}
                    >
                      {wfResult.degradation_label}
                    </span>
                  </div>
                  <span className="font-mono text-slate-500">
                    Sharpe Δ: {wfResult.sharpe_degradation >= 0 ? '+' : ''}{wfResult.sharpe_degradation.toFixed(2)} &middot; CAGR Δ:{' '}
                    {wfResult.cagr_degradation_pct >= 0 ? '+' : ''}{wfResult.cagr_degradation_pct.toFixed(2)}%
                    {wfResult.selected_buy_threshold !== null && ` · Buy ≥ ${wfResult.selected_buy_threshold} / Sell ≤ ${wfResult.selected_sell_threshold}`}
                  </span>
                </div>

                {/* Side-by-side IS vs OOS Comparison Table */}
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                        <th className="py-2 text-left">Window</th>
                        <th className="py-2 text-left">Date Range</th>
                        <th className="py-2 text-right">CAGR %</th>
                        <th className="py-2 text-right">Sharpe</th>
                        <th className="py-2 text-right">Max DD %</th>
                        <th className="py-2 text-right">Win Rate %</th>
                        <th className="py-2 text-right">Trades</th>
                      </tr>
                    </thead>
                    <tbody className="font-mono">
                      {[
                        { label: 'In-Sample (Train)', m: wfResult.in_sample },
                        { label: 'Out-of-Sample (Test)', m: wfResult.out_of_sample },
                      ].map((row) => (
                        <tr key={row.label} className="border-b border-slate-100 dark:border-slate-800/60">
                          <td className="py-2 font-sans font-bold">{row.label}</td>
                          <td className="py-2 text-slate-500">
                            {row.m.start_date} &rarr; {row.m.end_date} ({row.m.bars}d)
                          </td>
                          <td className={`py-2 text-right font-bold ${row.m.cagr_pct >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                            {row.m.cagr_pct >= 0 ? '+' : ''}{row.m.cagr_pct.toFixed(2)}%
                          </td>
                          <td className="py-2 text-right">{row.m.sharpe_ratio.toFixed(2)}</td>
                          <td className="py-2 text-right text-rose-500">{row.m.max_drawdown_pct.toFixed(1)}%</td>
                          <td className="py-2 text-right">{row.m.win_rate_pct.toFixed(1)}%</td>
                          <td className="py-2 text-right">{row.m.total_trades}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Rolling folds table if > 1 fold */}
                {wfResult.folds.length > 1 && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-[11px] font-mono">
                      <thead>
                        <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-400">
                          <th className="py-1.5 text-left">Fold</th>
                          <th className="py-1.5 text-left">Train</th>
                          <th className="py-1.5 text-left">Test</th>
                          <th className="py-1.5 text-right">Params (B/S)</th>
                          <th className="py-1.5 text-right">IS Sharpe</th>
                          <th className="py-1.5 text-right">OOS Sharpe</th>
                          <th className="py-1.5 text-right">OOS Ret</th>
                        </tr>
                      </thead>
                      <tbody>
                        {wfResult.folds.map((f) => (
                          <tr key={f.fold_num} className="border-b border-slate-100 dark:border-slate-800/50">
                            <td className="py-1.5 font-bold">#{f.fold_num}</td>
                            <td className="py-1.5 text-slate-500">{f.train_start}–{f.train_end}</td>
                            <td className="py-1.5 text-slate-500">{f.test_start}–{f.test_end}</td>
                            <td className="py-1.5 text-right">{f.chosen_buy_threshold} / {f.chosen_sell_threshold}</td>
                            <td className="py-1.5 text-right">{f.in_sample.sharpe_ratio.toFixed(2)}</td>
                            <td className="py-1.5 text-right font-bold">{f.out_of_sample.sharpe_ratio.toFixed(2)}</td>
                            <td className={`py-1.5 text-right ${f.out_of_sample.total_return_pct >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                              {f.out_of_sample.total_return_pct >= 0 ? '+' : ''}{f.out_of_sample.total_return_pct.toFixed(1)}%
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <div className="h-52">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={wfResult.equity_curve}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                      <XAxis dataKey="date" tick={{ fontSize: 10 }} minTickGap={40} />
                      <YAxis tick={{ fontSize: 10 }} />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Line type="monotone" dataKey="strategy_equity" name="Walk-Forward Strategy" stroke="#4f46e5" dot={false} strokeWidth={2} />
                      <Line type="monotone" dataKey="buy_and_hold_equity" name="Buy & Hold" stroke="#94a3b8" dot={false} strokeDasharray="4 4" />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* 2. PARAMETER SWEEP HEATMAP (HARD CAP 150) */}
      <div className="rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder overflow-hidden">
        <button
          type="button"
          onClick={() => setOpenSweep(!openSweep)}
          className="w-full px-5 py-4 flex items-center justify-between text-left hover:bg-slate-50 dark:hover:bg-slate-900/40 transition"
        >
          <div className="flex items-center gap-2.5">
            {openSweep ? <ChevronDown className="w-4 h-4 text-emerald-500" /> : <ChevronRight className="w-4 h-4 text-slate-400" />}
            <Grid className="w-4 h-4 text-emerald-500" />
            <div>
              <div className="text-sm font-bold text-slate-900 dark:text-white">
                Parameter Sweep Heatmap &amp; Stability Analysis (Max 150 Combos)
              </div>
              <div className="text-[11px] text-slate-500">
                Reuses precomputed Signal Scores across entry/exit/stop grids with neighbourhood stability &amp; overfitting diagnostics.
              </div>
            </div>
          </div>
          <span className="text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
            {openSweep ? 'Collapse' : 'Expand'}
          </span>
        </button>

        {openSweep && (
          <div className="px-5 pb-5 pt-2 border-t border-slate-100 dark:border-slate-800 space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
              <div>
                <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Buy Thresholds</label>
                <input
                  type="text"
                  value={sweepBuysStr}
                  onChange={(e) => setSweepBuysStr(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Sell Thresholds</label>
                <input
                  type="text"
                  value={sweepSellsStr}
                  onChange={(e) => setSweepSellsStr(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Optional Stop % (e.g. 5, 10)</label>
                <input
                  type="text"
                  value={sweepStopsStr}
                  onChange={(e) => setSweepStopsStr(e.target.value)}
                  placeholder="Optional"
                  className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono"
                />
              </div>
              <div className="flex items-end gap-2">
                <div className="flex-1">
                  <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Metric</label>
                  <select
                    value={sweepMetric}
                    onChange={(e) => setSweepMetric(e.target.value as SweepMetric)}
                    className="w-full px-2 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                  >
                    <option value="sharpe">Sharpe</option>
                    <option value="cagr">CAGR %</option>
                    <option value="return">Return %</option>
                    <option value="max_drawdown">Max DD %</option>
                    <option value="profit_factor">Profit Factor</option>
                    <option value="win_rate">Win Rate %</option>
                  </select>
                </div>
                <button
                  type="button"
                  disabled={sweepMut.isPending || sweepComboCount === 0 || sweepComboCount > 150}
                  onClick={() => sweepMut.mutate()}
                  className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-bold flex items-center gap-1"
                >
                  <Play className="w-3.5 h-3.5 fill-current" />
                  {sweepMut.isPending ? 'Running…' : `Sweep (${sweepComboCount})`}
                </button>
              </div>
            </div>

            {sweepComboCount > 150 && (
              <div className="text-xs text-rose-600 font-semibold">
                Grid has {sweepComboCount} combinations (maximum allowed is 150). Reduce grid points.
              </div>
            )}

            {sweepError && (
              <div className="p-3 rounded-lg bg-rose-50 dark:bg-rose-950/30 border border-rose-200 text-xs text-rose-600">
                {sweepError}
              </div>
            )}

            {sweepResult && (
              <div className="space-y-3">
                {/* Prominent Overfitting Warning */}
                <div className="p-3.5 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-800 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                  <span>{sweepResult.overfitting_warning}</span>
                </div>

                {/* Stability & Runtime Stats */}
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex flex-wrap items-center gap-3">
                    {sweepResult.best_cell && (
                      <span className="font-mono font-bold text-emerald-700 dark:text-emerald-300 flex items-center gap-1">
                        <Star className="w-3.5 h-3.5 text-amber-500 fill-amber-400" />
                        Best: Buy &ge; {sweepResult.best_cell.buy_threshold} / Sell &le; {sweepResult.best_cell.sell_threshold}
                        {sweepResult.best_cell.stop_loss_pct ? ` / SL ${sweepResult.best_cell.stop_loss_pct}%` : ''} ={' '}
                        {sweepResult.best_cell.metric_value.toFixed(2)} ({sweepResult.best_cell.total_trades} trades)
                      </span>
                    )}
                    {sweepResult.neighbour_avg_metric !== null && (
                      <span className="font-mono text-slate-500">
                        Neighbour Avg: {sweepResult.neighbour_avg_metric.toFixed(2)}
                        {sweepResult.stability_ratio !== null ? ` (stability ratio ${sweepResult.stability_ratio.toFixed(2)})` : ''}
                      </span>
                    )}
                  </div>
                  <span className="text-[11px] font-mono text-slate-400">
                    {sweepResult.combinations_tested} combos in {sweepResult.runtime_ms.toFixed(0)}ms{' '}
                    {sweepResult.cached ? '(cached)' : '(fresh)'}
                  </span>
                </div>

                {/* Stop slice selector if multiple stops swept */}
                {sweepResult.stop_loss_pcts.length > 1 && (
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-semibold text-slate-500">Stop-Loss Slice:</span>
                    {sweepResult.stop_loss_pcts.map((st, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => setSelectedStopSlice(st)}
                        className={`px-2.5 py-1 rounded font-mono font-bold ${
                          selectedStopSlice === st
                            ? 'bg-emerald-600 text-white'
                            : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
                        }`}
                      >
                        {st === null ? 'No Stop' : `${st}% Stop`}
                      </button>
                    ))}
                  </div>
                )}

                {/* 2D Heatmap Table */}
                <div className="overflow-x-auto">
                  <table className="w-full text-[11px] font-mono border-collapse">
                    <thead>
                      <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                        <th className="p-2 text-left">Buy \ Sell</th>
                        {sweepResult.sell_thresholds.map((s) => (
                          <th key={s} className="p-2 text-center">Sell &le; {s}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {sweepResult.buy_thresholds.map((b) => (
                        <tr key={b} className="border-b border-slate-100 dark:border-slate-800/40">
                          <td className="p-2 font-bold text-slate-700 dark:text-slate-200">Buy &ge; {b}</td>
                          {sweepResult.sell_thresholds.map((s) => {
                            const cell = sweepSliceCells.find((c) => c.buy_threshold === b && c.sell_threshold === s);
                            if (!cell) {
                              return (
                                <td key={s} className="p-2 text-center text-slate-300 dark:text-slate-700">
                                  —
                                </td>
                              );
                            }
                            const isBest =
                              sweepResult.best_cell?.buy_threshold === cell.buy_threshold &&
                              sweepResult.best_cell?.sell_threshold === cell.sell_threshold &&
                              sweepResult.best_cell?.stop_loss_pct === cell.stop_loss_pct;
                            return (
                              <td
                                key={s}
                                title={`Sharpe ${cell.sharpe_ratio}, CAGR ${cell.cagr_pct}%, MaxDD ${cell.max_drawdown_pct}%, Trades ${cell.total_trades}${
                                  !cell.sufficient_trades ? ' (<10 trades — statistically weak)' : ''
                                }`}
                                className={`p-2 text-center border border-white dark:border-slate-900 rounded ${sweepCellClasses(
                                  cell.metric_value,
                                  sweepBounds.min,
                                  sweepBounds.max,
                                  cell.sufficient_trades,
                                  isBest
                                )}`}
                              >
                                <div className="font-bold">
                                  {isBest ? '★ ' : ''}
                                  {cell.metric_value.toFixed(2)}
                                </div>
                                <div className="text-[9px] opacity-75">n={cell.total_trades}</div>
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="text-[10px] text-slate-400">
                  Greyed cells had fewer than 10 trades (statistically unreliable). ★ marks best eligible cell.
                </p>
              </div>
            )}
          </div>
        )}
      </div>

      {/* 3. MONTE CARLO TRADE BOOTSTRAP */}
      <div className="rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder overflow-hidden">
        <button
          type="button"
          onClick={() => setOpenMc(!openMc)}
          className="w-full px-5 py-4 flex items-center justify-between text-left hover:bg-slate-50 dark:hover:bg-slate-900/40 transition"
        >
          <div className="flex items-center gap-2.5">
            {openMc ? <ChevronDown className="w-4 h-4 text-purple-500" /> : <ChevronRight className="w-4 h-4 text-slate-400" />}
            <Dices className="w-4 h-4 text-purple-500" />
            <div>
              <div className="text-sm font-bold text-slate-900 dark:text-white">
                Monte Carlo Trade-Return Bootstrap (1,000 Runs)
              </div>
              <div className="text-[11px] text-slate-500">
                Resamples realized trade returns with replacement to illustrate sequence risk (requires &ge; 20 trades).
              </div>
            </div>
          </div>
          <span className="text-[11px] font-semibold text-purple-600 dark:text-purple-400">
            {openMc ? 'Collapse' : 'Expand'}
          </span>
        </button>

        {openMc && (
          <div className="px-5 pb-5 pt-2 border-t border-slate-100 dark:border-slate-800 space-y-4">
            <div className="flex flex-wrap items-end gap-3 text-xs">
              <div>
                <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Runs</label>
                <input
                  type="number"
                  min={100}
                  max={5000}
                  step={100}
                  value={mcRuns}
                  onChange={(e) => setMcRuns(Number(e.target.value))}
                  className="w-24 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Fixed Seed (optional)</label>
                <input
                  type="text"
                  value={mcSeed}
                  onChange={(e) => setMcSeed(e.target.value)}
                  placeholder="Random"
                  className="w-24 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Min Trades</label>
                <input
                  type="number"
                  min={5}
                  max={100}
                  value={mcMinTrades}
                  onChange={(e) => setMcMinTrades(Number(e.target.value))}
                  className="w-20 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono"
                />
              </div>
              <button
                type="button"
                disabled={mcMut.isPending}
                onClick={() => mcMut.mutate()}
                className="px-4 py-1.5 rounded-lg bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white font-bold flex items-center gap-1.5"
              >
                <Play className="w-3.5 h-3.5 fill-current" />
                {mcMut.isPending ? 'Simulating…' : 'Run Monte Carlo'}
              </button>
            </div>

            {mcError && (
              <div className="p-3 rounded-lg bg-rose-50 dark:bg-rose-950/30 border border-rose-200 text-xs text-rose-600">
                {mcError}
              </div>
            )}

            {mcResult && (
              <div className="space-y-4">
                <div className="p-3 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 text-[11px] text-amber-900 dark:text-amber-200">
                  <strong>Important Caveat:</strong> {mcResult.methodology_note}
                </div>

                {!mcResult.available ? (
                  <div className="p-6 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800 text-center text-xs text-slate-500">
                    {mcResult.message} (Tip: try a 5Y lookback or lower threshold spacing if you want to inspect trade-sequence variance.)
                  </div>
                ) : (
                  <>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                      <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
                        <div className="text-[10px] uppercase font-semibold text-slate-400">5th Pct Equity</div>
                        <div className="text-sm font-bold font-mono text-rose-600 mt-0.5">
                          {currSym}{mcResult.final_equity_p5?.toLocaleString()} ({mcResult.total_return_p5_pct}%)
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono">
                          5th Pct DD: {mcResult.max_drawdown_p5_pct}%
                        </div>
                      </div>
                      <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
                        <div className="text-[10px] uppercase font-semibold text-slate-400">Median (50th)</div>
                        <div className="text-sm font-bold font-mono text-slate-900 dark:text-white mt-0.5">
                          {currSym}{mcResult.final_equity_p50?.toLocaleString()} ({mcResult.total_return_p50_pct}%)
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono">
                          Median DD: {mcResult.max_drawdown_p50_pct}%
                        </div>
                      </div>
                      <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
                        <div className="text-[10px] uppercase font-semibold text-slate-400">95th Pct Equity</div>
                        <div className="text-sm font-bold font-mono text-emerald-600 mt-0.5">
                          {currSym}{mcResult.final_equity_p95?.toLocaleString()} ({mcResult.total_return_p95_pct}%)
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono">
                          95th Pct DD: {mcResult.max_drawdown_p95_pct}%
                        </div>
                      </div>
                      <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
                        <div className="text-[10px] uppercase font-semibold text-slate-400">Probability of Loss</div>
                        <div className="text-sm font-bold font-mono text-amber-600 mt-0.5">
                          {mcResult.prob_loss_pct?.toFixed(1)}%
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono">
                          {mcResult.n_runs} runs &middot; {mcResult.trades_sampled} trades
                        </div>
                      </div>
                    </div>

                    {mcResult.histogram.length > 0 && (
                      <div className="h-52">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={mcResult.histogram}>
                            <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                            <XAxis dataKey="range_label" tick={{ fontSize: 9 }} interval={1} />
                            <YAxis tick={{ fontSize: 10 }} />
                            <Tooltip />
                            <Bar dataKey="count" name="Simulated Runs" fill="#8b5cf6" radius={[4, 4, 0, 0]} />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
