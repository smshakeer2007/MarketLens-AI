import React from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { CalendarDays, Info } from 'lucide-react';
import { aiLayerApi } from '../../api/aiLayer';

interface SentimentTrendChartProps {
  ticker: string;
}

export const SentimentTrendChart: React.FC<SentimentTrendChartProps> = ({ ticker }) => {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['sentiment-trend', ticker],
    queryFn: () => aiLayerApi.getSentimentTrend(ticker, 90),
    staleTime: 5 * 60 * 1000,
  });

  if (isLoading) {
    return (
      <div className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-6 text-xs text-slate-400 animate-pulse">
        Loading collected news sentiment history for {ticker}…
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-6 text-xs text-slate-400">
        News sentiment trend unavailable right now.
      </div>
    );
  }

  return (
    <div className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <CalendarDays className="w-4 h-4 text-blue-500" />
          <div>
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              News Sentiment Trend Over Time
            </h3>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              <strong>{data.days_collected}</strong> day{data.days_collected === 1 ? '' : 's'} of history collected so far
            </p>
          </div>
        </div>
      </div>

      {data.history.length === 0 ? (
        <div className="rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-dashed border-slate-200 dark:border-slate-800 p-6 text-center text-xs text-slate-500 dark:text-slate-400">
          {data.empty_state_note}
        </div>
      ) : (
        <div className="h-60 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data.history} margin={{ top: 8, right: 16, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} />
              <YAxis domain={[-1, 1]} tick={{ fontSize: 11 }} />
              <ReferenceLine y={0} stroke="#64748b" strokeDasharray="3 3" />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#0f172a',
                  borderColor: '#334155',
                  borderRadius: '0.75rem',
                  fontSize: '12px',
                  color: '#fff',
                }}
              />
              <Legend wrapperStyle={{ fontSize: '11px' }} />
              <Line
                type="monotone"
                dataKey="avg_compound"
                name="Overall VADER"
                stroke="#3b82f6"
                strokeWidth={2}
                dot={{ r: 3 }}
              />
              <Line
                type="monotone"
                dataKey="company_avg_compound"
                name="Company-Specific (heuristic)"
                stroke="#10b981"
                strokeWidth={1.75}
                dot={{ r: 2.5 }}
                connectNulls
              />
              <Line
                type="monotone"
                dataKey="market_avg_compound"
                name="Market-Wide (heuristic)"
                stroke="#f59e0b"
                strokeWidth={1.5}
                strokeDasharray="4 4"
                dot={{ r: 2.5 }}
                connectNulls
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      <div className="flex items-start gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
        <Info className="w-3.5 h-3.5 text-blue-500 shrink-0 mt-0.5" />
        <span>
          {data.classification_heuristic_note} {data.empty_state_note}
        </span>
      </div>
    </div>
  );
};
export default SentimentTrendChart;
