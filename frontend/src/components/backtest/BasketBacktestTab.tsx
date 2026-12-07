import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertTriangle, Briefcase, Play } from 'lucide-react';
import { getBasketBacktestStatus, runBasketBacktest } from '../../api/backtestV2';
import type { BacktestRequestV2, BasketBacktestResponse } from '../../types/backtestV2';
import { parseCustomTickers } from '../../utils/backtestUtils';

interface BasketBacktestTabProps {
  baseConfig: BacktestRequestV2;
}

export const BasketBacktestTab: React.FC<BasketBacktestTabProps> = ({ baseConfig }) => {
  const [source, setSource] = useState<'universe' | 'watchlist' | 'custom'>('universe');
  const [universeId, setUniverseId] = useState('nifty50');
  const [customText, setCustomText] = useState('RELIANCE.NS, TCS.NS, HDFCBANK.NS, INFY.NS, NRBBEARING.NS');
  const [capital, setCapital] = useState(500000);
  const [result, setResult] = useState<BasketBacktestResponse | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId || !isRunning) return;
    const timer = setInterval(async () => {
      try {
        const status = await getBasketBacktestStatus(jobId);
        setResult(status);
        if (status.status === 'completed' || status.status === 'failed') {
          setIsRunning(false);
          if (status.status === 'failed') {
            setError(status.error || 'Basket backtest failed.');
          }
        }
      } catch {
        setIsRunning(false);
        setError('Lost connection while polling basket backtest status.');
      }
    }, 800);
    return () => clearInterval(timer);
  }, [jobId, isRunning]);

  const handleRun = async () => {
    setError(null);
    const customTickers = source === 'custom' ? parseCustomTickers(customText) : [];
    if (source === 'custom' && customTickers.length === 0) {
      setError('Enter at least 1 ticker symbol.');
      return;
    }
    if (source === 'custom' && customTickers.length > 50) {
      setError(`Basket is capped at 50 tickers (you entered ${customTickers.length}).`);
      return;
    }

    setIsRunning(true);
    try {
      const resp = await runBasketBacktest({
        source,
        tickers: customTickers,
        universe_id: source === 'universe' ? universeId : null,
        strategy: baseConfig.strategy,
        range: baseConfig.range,
        initial_capital: capital,
        buy_threshold: baseConfig.buy_threshold,
        sell_threshold: baseConfig.sell_threshold,
        commission_pct: baseConfig.commission_pct,
        cost_model: baseConfig.cost_model,
        fill_rule: baseConfig.fill_rule,
        stop_loss_type: baseConfig.stop_loss_type,
        stop_loss_value: baseConfig.stop_loss_value,
        take_profit_type: baseConfig.take_profit_type,
        take_profit_value: baseConfig.take_profit_value,
        trailing_stop_type: baseConfig.trailing_stop_type,
        trailing_stop_value: baseConfig.trailing_stop_value,
        sizing_mode: baseConfig.sizing_mode,
        fixed_fraction_pct: baseConfig.fixed_fraction_pct,
        risk_per_trade_pct: baseConfig.risk_per_trade_pct,
        atr_risk_multiple: baseConfig.atr_risk_multiple,
        whole_shares: baseConfig.whole_shares,
        async_job: source === 'universe' || customTickers.length > 10,
      });
      setResult(resp);
      if (resp.status === 'running') {
        setJobId(resp.job_id);
      } else {
        setIsRunning(false);
        setJobId(null);
      }
    } catch (err: unknown) {
      setIsRunning(false);
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(detail || 'Failed to launch basket backtest.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="p-5 rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder space-y-4">
        <div className="flex items-center gap-2">
          <Briefcase className="w-5 h-5 text-indigo-500" />
          <div>
            <h2 className="text-base font-bold text-slate-900 dark:text-white">
              Equal-Weight Multi-Ticker Basket Backtest (Max 50 Tickers)
            </h2>
            <p className="text-xs text-slate-500">
              Applies your active strategy, fill rule ({baseConfig.fill_rule}), risk exits, sizing, and cost model across a basket in one batched download.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
          <div>
            <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Ticker Source</label>
            <select
              value={source}
              onChange={(e) => setSource(e.target.value as 'universe' | 'watchlist' | 'custom')}
              className="w-full px-2.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-semibold"
            >
              <option value="universe">Screener Universe (e.g. NIFTY 50)</option>
              <option value="watchlist">My Watchlist</option>
              <option value="custom">Custom Ticker List</option>
            </select>
          </div>

          {source === 'universe' && (
            <div>
              <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Universe</label>
              <select
                value={universeId}
                onChange={(e) => setUniverseId(e.target.value)}
                className="w-full px-2.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
              >
                <option value="nifty50">NIFTY 50 (50)</option>
                <option value="nifty_next50">NIFTY Next 50 (50)</option>
                <option value="india_mid_small">India Curated Mid/Small (50)</option>
                <option value="us_largecap">US Top Large Caps (first 50)</option>
              </select>
            </div>
          )}

          <div>
            <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">Total Basket Capital</label>
            <input
              type="number"
              min={1000}
              step={10000}
              value={capital}
              onChange={(e) => setCapital(Number(e.target.value))}
              className="w-full px-2.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono"
            />
          </div>

          <div className="flex items-end">
            <button
              type="button"
              disabled={isRunning}
              onClick={handleRun}
              className="w-full px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-bold flex items-center justify-center gap-1.5"
            >
              <Play className="w-3.5 h-3.5 fill-current" />
              {isRunning ? 'Running Basket…' : 'Run Basket Backtest'}
            </button>
          </div>
        </div>

        {source === 'custom' && (
          <div>
            <label className="block text-[10px] font-semibold uppercase text-slate-400 mb-1">
              Comma- or space-separated tickers (max 50)
            </label>
            <textarea
              rows={2}
              value={customText}
              onChange={(e) => setCustomText(e.target.value)}
              className="w-full p-2.5 text-xs font-mono rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
            />
          </div>
        )}

        {isRunning && result && (
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs text-slate-500">
              <span>Running equal-weight simulations…</span>
              <span className="font-mono">
                {result.progress_done} / {result.progress_total}
              </span>
            </div>
            <div className="w-full h-2 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
              <div
                className="h-full bg-indigo-600 transition-all"
                style={{
                  width: `${result.progress_total > 0 ? Math.round((result.progress_done / result.progress_total) * 100) : 10}%`,
                }}
              />
            </div>
          </div>
        )}

        {error && (
          <div className="p-3 rounded-lg bg-rose-50 dark:bg-rose-950/30 border border-rose-200 text-xs text-rose-600">
            {error}
          </div>
        )}
      </div>

      {result && result.status === 'completed' && (
        <div className="space-y-6">
          {result.survivorship_bias_warning && (
            <div className="p-3.5 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-800 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              <span>{result.survivorship_bias_warning}</span>
            </div>
          )}

          {/* Aggregate & Dispersion Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
            <div className="p-3.5 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder">
              <div className="text-[10px] uppercase font-semibold text-slate-400">Basket Strategy</div>
              <div className={`text-base font-black font-mono mt-0.5 ${(result.aggregate_return_pct ?? 0) >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                {result.aggregate_return_pct != null ? `${result.aggregate_return_pct >= 0 ? '+' : ''}${result.aggregate_return_pct.toFixed(2)}%` : 'N/A'}
              </div>
              <div className="text-[10px] text-slate-400 font-mono">
                CAGR {result.aggregate_cagr_pct?.toFixed(1)}% &middot; Sharpe {result.aggregate_sharpe_ratio?.toFixed(2)}
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder">
              <div className="text-[10px] uppercase font-semibold text-slate-400">Equal-Weight B&amp;H</div>
              <div className="text-base font-black font-mono mt-0.5 text-slate-900 dark:text-white">
                {result.buy_and_hold_return_pct != null ? `${result.buy_and_hold_return_pct >= 0 ? '+' : ''}${result.buy_and_hold_return_pct.toFixed(2)}%` : 'N/A'}
              </div>
              <div className="text-[10px] text-slate-400 font-mono">
                {result.benchmark_name}: {result.benchmark_return_pct != null ? `${result.benchmark_return_pct >= 0 ? '+' : ''}${result.benchmark_return_pct.toFixed(2)}%` : 'N/A'}
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder">
              <div className="text-[10px] uppercase font-semibold text-slate-400">Aggregate Max DD</div>
              <div className="text-base font-black font-mono mt-0.5 text-rose-500">
                {result.aggregate_max_drawdown_pct?.toFixed(1)}%
              </div>
              <div className="text-[10px] text-slate-400 font-mono">
                {result.included_count} incl. &middot; {result.skipped_count} skipped
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder">
              <div className="text-[10px] uppercase font-semibold text-slate-400">Best Ticker</div>
              <div className="text-sm font-bold font-mono text-emerald-600 mt-0.5">
                {result.dispersion?.best_ticker ?? 'N/A'}
              </div>
              <div className="text-[11px] font-mono text-emerald-600">
                {result.dispersion?.best_return_pct != null ? `+${result.dispersion.best_return_pct.toFixed(1)}%` : ''}
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder">
              <div className="text-[10px] uppercase font-semibold text-slate-400">Median / Worst</div>
              <div className="text-sm font-bold font-mono text-slate-900 dark:text-white mt-0.5">
                Med: {result.dispersion?.median_return_pct?.toFixed(1)}%
              </div>
              <div className="text-[10px] font-mono text-rose-500">
                {result.dispersion?.worst_ticker}: {result.dispersion?.worst_return_pct?.toFixed(1)}%
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder">
              <div className="text-[10px] uppercase font-semibold text-slate-400">Beat Buy &amp; Hold</div>
              <div className="text-base font-black font-mono text-indigo-600 dark:text-indigo-400 mt-0.5">
                {result.dispersion?.pct_beating_buy_and_hold.toFixed(1)}%
              </div>
              <div className="text-[10px] text-slate-400 font-mono">
                {(result.runtime_ms / 1000).toFixed(2)}s
              </div>
            </div>
          </div>

          {/* Aggregate Equity Curve */}
          {result.equity_curve.length > 0 && (
            <div className="rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-2">
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                Equal-Weight Basket Equity vs Buy &amp; Hold Basket vs {result.benchmark_name}
              </h3>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={result.equity_curve}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                    <XAxis dataKey="date" tick={{ fontSize: 10 }} minTickGap={40} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line type="monotone" dataKey="strategy_equity" name="Strategy Basket" stroke="#4f46e5" dot={false} strokeWidth={2.5} />
                    <Line type="monotone" dataKey="buy_and_hold_equity" name="Equal-Weight B&H" stroke="#64748b" dot={false} strokeDasharray="4 4" />
                    <Line type="monotone" dataKey="benchmark_equity" name={result.benchmark_name || 'Benchmark'} stroke="#f59e0b" dot={false} strokeWidth={1.5} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {/* Skipped Tickers Notice */}
          {result.skipped_tickers.length > 0 && (
            <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-300">
              <strong>Skipped {result.skipped_tickers.length} ticker(s):</strong>{' '}
              {result.skipped_tickers.map((s) => `${s.ticker} (${s.reason})`).join('; ')}
            </div>
          )}

          {/* Per-Ticker Results Table */}
          <div className="rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-3">
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              Per-Ticker Results ({result.per_ticker.length})
            </h3>
            <div className="overflow-x-auto max-h-96">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-white dark:bg-fintech-card">
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                    <th className="py-2 text-left">Ticker</th>
                    <th className="py-2 text-right">Strategy %</th>
                    <th className="py-2 text-right">B&amp;H %</th>
                    <th className="py-2 text-right">CAGR %</th>
                    <th className="py-2 text-right">Sharpe</th>
                    <th className="py-2 text-right">Max DD %</th>
                    <th className="py-2 text-right">Win %</th>
                    <th className="py-2 text-right">Trades</th>
                  </tr>
                </thead>
                <tbody className="font-mono">
                  {result.per_ticker.map((row) => (
                    <tr key={row.ticker} className="border-b border-slate-100 dark:border-slate-800/50">
                      <td className="py-2 font-sans font-bold">
                        <Link to={`/stock/${encodeURIComponent(row.ticker)}`} className="text-blue-600 dark:text-blue-400 hover:underline">
                          {row.ticker}
                        </Link>
                      </td>
                      <td className={`py-2 text-right font-bold ${row.strategy_return_pct >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                        {row.strategy_return_pct >= 0 ? '+' : ''}{row.strategy_return_pct.toFixed(2)}%
                      </td>
                      <td className="py-2 text-right text-slate-500">
                        {row.buy_and_hold_return_pct >= 0 ? '+' : ''}{row.buy_and_hold_return_pct.toFixed(2)}%
                      </td>
                      <td className="py-2 text-right">{row.cagr_pct.toFixed(1)}%</td>
                      <td className="py-2 text-right">{row.sharpe_ratio.toFixed(2)}</td>
                      <td className="py-2 text-right text-rose-500">{row.max_drawdown_pct.toFixed(1)}%</td>
                      <td className="py-2 text-right">{row.win_rate_pct.toFixed(0)}%</td>
                      <td className="py-2 text-right">{row.total_trades}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
