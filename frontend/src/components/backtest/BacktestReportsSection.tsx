import React from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertTriangle, Calendar, TrendingDown } from 'lucide-react';
import type { BacktestResponse } from '../../types';
import { MONTHS_ORDER, monthlyCellClasses } from '../../utils/backtestUtils';

interface BacktestReportsSectionProps {
  data: BacktestResponse;
  currSym: string;
}

export const BacktestReportsSection: React.FC<BacktestReportsSectionProps> = ({ data, currSym }) => {
  const { summary, equity_curve, monthly_returns = [] } = data;

  return (
    <div className="space-y-6">
      {/* Minimum-Trades Statistical Warning (< 10 trades) */}
      {summary.min_trades_warning && (
        <div className="p-3.5 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-800 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
          <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
          <span>
            <strong>Statistical Sample Warning:</strong> {summary.min_trades_warning}
          </span>
        </div>
      )}

      {/* Extended Trade Statistics & Cost Impact */}
      <div className="rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-4">
        <h3 className="text-sm font-bold text-slate-900 dark:text-white">
          Detailed Trade Statistics &amp; Cost Impact
        </h3>
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3 text-xs">
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
            <div className="text-slate-400 text-[10px] uppercase font-semibold">Avg Win</div>
            <div className="text-sm font-bold font-mono text-emerald-600 dark:text-emerald-400 mt-0.5">
              {summary.avg_win_pct != null ? `+${summary.avg_win_pct.toFixed(2)}%` : 'N/A'}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
            <div className="text-slate-400 text-[10px] uppercase font-semibold">Avg Loss</div>
            <div className="text-sm font-bold font-mono text-rose-600 dark:text-rose-400 mt-0.5">
              {summary.avg_loss_pct != null ? `${summary.avg_loss_pct.toFixed(2)}%` : 'N/A'}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
            <div className="text-slate-400 text-[10px] uppercase font-semibold">Expectancy</div>
            <div
              className={`text-sm font-bold font-mono mt-0.5 ${
                (summary.expectancy_pct ?? 0) >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'
              }`}
            >
              {summary.expectancy_pct != null
                ? `${summary.expectancy_pct >= 0 ? '+' : ''}${summary.expectancy_pct.toFixed(2)}%`
                : 'N/A'}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
            <div className="text-slate-400 text-[10px] uppercase font-semibold">Profit Factor</div>
            <div className="text-sm font-bold font-mono text-slate-900 dark:text-white mt-0.5">
              {summary.profit_factor.toFixed(2)}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
            <div className="text-slate-400 text-[10px] uppercase font-semibold">Max Loss Streak</div>
            <div className="text-sm font-bold font-mono text-rose-500 mt-0.5">
              {summary.longest_losing_streak ?? 0}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
            <div className="text-slate-400 text-[10px] uppercase font-semibold">Avg Hold</div>
            <div className="text-sm font-bold font-mono text-slate-900 dark:text-white mt-0.5">
              {(summary.avg_holding_days ?? 0).toFixed(1)}d
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
            <div className="text-slate-400 text-[10px] uppercase font-semibold">Exposure</div>
            <div className="text-sm font-bold font-mono text-indigo-600 dark:text-indigo-400 mt-0.5">
              {(summary.exposure_pct ?? 0).toFixed(1)}%
            </div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
            <div className="text-slate-400 text-[10px] uppercase font-semibold">Cost Drag</div>
            <div className="text-sm font-bold font-mono text-amber-600 dark:text-amber-400 mt-0.5">
              {(summary.cost_impact_pct ?? 0).toFixed(2)}%
            </div>
            <div className="text-[10px] text-slate-400 font-mono">
              {currSym}{(summary.total_commissions_paid ?? 0).toLocaleString()}
            </div>
          </div>
        </div>
      </div>

      {/* Underwater Drawdown Chart */}
      <div className="rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <TrendingDown className="w-4 h-4 text-rose-500" />
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              Underwater Drawdown Curve (% Below Running Peak)
            </h3>
          </div>
          <span className="text-[11px] font-mono text-slate-400">
            Max DD: Strategy {summary.strategy_max_drawdown_pct.toFixed(1)}% vs B&amp;H {summary.buy_and_hold_max_drawdown_pct.toFixed(1)}%
          </span>
        </div>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={equity_curve} margin={{ top: 6, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
              <XAxis dataKey="date" tick={{ fontSize: 10 }} minTickGap={40} />
              <YAxis unit="%" tick={{ fontSize: 10 }} domain={['auto', 0]} />
              <Tooltip formatter={(val) => `${Number(val).toFixed(2)}%`} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Area
                type="monotone"
                dataKey="drawdown_pct"
                name="Strategy Drawdown"
                stroke="#ef4444"
                fill="#ef4444"
                fillOpacity={0.22}
                strokeWidth={2}
              />
              <Area
                type="monotone"
                dataKey="buy_and_hold_drawdown_pct"
                name="Buy & Hold Drawdown"
                stroke="#64748b"
                fill="#64748b"
                fillOpacity={0.1}
                strokeWidth={1.5}
                strokeDasharray="4 4"
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Monthly Returns Table (Year x Month) */}
      {monthly_returns.length > 0 && (
        <div className="rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Calendar className="w-4 h-4 text-indigo-500" />
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              Monthly Strategy Returns (%)
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-[11px] font-mono border-collapse">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                  <th className="py-2 px-2 text-left">Year</th>
                  {MONTHS_ORDER.map((m) => (
                    <th key={m} className="py-2 px-1.5 text-right">{m}</th>
                  ))}
                  <th className="py-2 px-2 text-right font-bold">YTD</th>
                </tr>
              </thead>
              <tbody>
                {monthly_returns.map((row) => (
                  <tr key={row.year} className="border-b border-slate-100 dark:border-slate-800/50">
                    <td className="py-2 px-2 font-bold text-slate-900 dark:text-white">{row.year}</td>
                    {MONTHS_ORDER.map((m) => {
                      const v = row.months[m];
                      return (
                        <td
                          key={m}
                          className={`py-2 px-1.5 text-right rounded ${monthlyCellClasses(v)}`}
                        >
                          {v !== null && v !== undefined ? `${v >= 0 ? '+' : ''}${v.toFixed(1)}%` : '—'}
                        </td>
                      );
                    })}
                    <td className={`py-2 px-2 text-right font-bold ${monthlyCellClasses(row.ytd_pct)}`}>
                      {row.ytd_pct !== null && row.ytd_pct !== undefined
                        ? `${row.ytd_pct >= 0 ? '+' : ''}${row.ytd_pct.toFixed(1)}%`
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
