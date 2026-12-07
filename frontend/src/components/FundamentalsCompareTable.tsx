/**
 * FundamentalsCompareTable
 * Shows a side-by-side table of key fundamental metrics for multiple tickers.
 * Financial-sector cells marked N/A, missing data surfaced as "Not available".
 */
import React from 'react';
import type { FundamentalCompRow, FundamentalCompCell } from '../types/phase2';
import { Info } from 'lucide-react';

interface Props {
  rows: FundamentalCompRow[];
  disclaimer: string;
  lastRefreshed: string;
}

const METRICS: Array<{ key: keyof FundamentalCompRow; label: string }> = [
  { key: 'trailing_pe',       label: 'Trailing P/E' },
  { key: 'forward_pe',        label: 'Forward P/E' },
  { key: 'pb_ratio',          label: 'Price / Book' },
  { key: 'ev_ebitda',         label: 'EV / EBITDA' },
  { key: 'roe',               label: 'ROE' },
  { key: 'roce',              label: 'ROCE' },
  { key: 'net_margin',        label: 'Net Margin' },
  { key: 'gross_margin',      label: 'Gross Margin' },
  { key: 'revenue_growth',    label: 'Revenue Growth (YoY)' },
  { key: 'eps_growth',        label: 'EPS Growth (YoY)' },
  { key: 'de_ratio',          label: 'D/E Ratio' },
  { key: 'current_ratio',     label: 'Current Ratio' },
  { key: 'piotroski_score',   label: 'Piotroski F-Score' },
  { key: 'fundamental_score', label: 'Fundamental Score' },
];

function cellBg(cell: FundamentalCompCell): string {
  if (cell.status === 'not_applicable') return 'bg-slate-50 dark:bg-slate-800/30';
  if (cell.status === 'unavailable') return '';
  if (cell.status === 'good') return 'bg-emerald-50 dark:bg-emerald-950/30';
  if (cell.status === 'poor') return 'bg-red-50 dark:bg-red-950/30';
  return '';
}

function cellText(cell: FundamentalCompCell): string {
  if (cell.status === 'not_applicable') return 'text-slate-400 italic';
  if (cell.status === 'unavailable') return 'text-slate-400';
  if (cell.status === 'good') return 'text-emerald-700 dark:text-emerald-300 font-semibold';
  if (cell.status === 'poor') return 'text-red-600 dark:text-red-400';
  return 'text-slate-800 dark:text-slate-200';
}

const Cell: React.FC<{ cell: FundamentalCompCell }> = ({ cell }) => (
  <td
    className={`px-3 py-2.5 text-right text-xs ${cellBg(cell)}`}
    title={cell.note || undefined}
  >
    <span className={cellText(cell)}>{cell.display}</span>
  </td>
);

export const FundamentalsCompareTable: React.FC<Props> = ({ rows, disclaimer, lastRefreshed }) => {
  if (!rows.length) return null;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-bold text-slate-700 dark:text-slate-300">Fundamentals Comparison</h3>
        <span className="text-[11px] text-slate-400">Last refreshed: {new Date(lastRefreshed).toLocaleString()}</span>
      </div>

      <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-fintech-cardBorder">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-slate-50 dark:bg-slate-800/60 border-b border-slate-200 dark:border-fintech-cardBorder">
              <th className="text-left px-3 py-2.5 font-semibold text-slate-600 dark:text-slate-400 min-w-[160px]">Metric</th>
              {rows.map(r => (
                <th key={r.ticker} className="text-right px-3 py-2.5 font-semibold text-slate-700 dark:text-white min-w-[110px]">
                  <div>{r.ticker}</div>
                  {r.is_financial_sector && (
                    <div className="text-[10px] font-normal text-amber-500">Financial sector</div>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {METRICS.map(({ key, label }) => (
              <tr key={key} className="border-b border-slate-100 dark:border-slate-800/40 last:border-0 hover:bg-slate-50/50 dark:hover:bg-slate-800/20 transition">
                <td className="px-3 py-2.5 text-xs text-slate-600 dark:text-slate-400 font-medium">{label}</td>
                {rows.map(r => {
                  const cell = r[key] as FundamentalCompCell | undefined;
                  return cell
                    ? <Cell key={r.ticker} cell={cell} />
                    : <td key={r.ticker} className="px-3 py-2.5 text-right text-xs text-slate-400">—</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex items-start gap-1.5 text-[11px] text-slate-400 mt-1">
        <Info className="w-3 h-3 shrink-0 mt-0.5" />
        <span>{disclaimer}</span>
      </div>
    </div>
  );
};

export default FundamentalsCompareTable;
