import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, Info, RefreshCw, Sparkles, TrendingDown, TrendingUp } from 'lucide-react';
import { aiLayerApi } from '../../api/aiLayer';
import type { BullBearBullet } from '../../types/aiLayer';
import { ProvisionalBadge } from '../ProvisionalBadge';

interface BullBearPanelProps {
  ticker: string;
}

const BulletCard: React.FC<{ bullet: BullBearBullet; tone: 'bull' | 'bear' | 'neutral' }> = ({
  bullet,
  tone,
}) => {
  const borderCls =
    tone === 'bull'
      ? 'border-emerald-500/25 bg-emerald-500/5'
      : tone === 'bear'
      ? 'border-rose-500/25 bg-rose-500/5'
      : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/40';

  return (
    <div className={`p-3 rounded-xl border ${borderCls} space-y-1.5`}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-bold text-slate-900 dark:text-white">
          {bullet.category}: {bullet.metric}
        </span>
        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
          {bullet.value_display}
        </span>
      </div>
      <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">{bullet.text}</p>
      <div className="flex flex-wrap items-center justify-between gap-1 text-[10px] text-slate-400">
        <span>Rule: {bullet.rule}</span>
        <span className="font-mono">{bullet.fact_keys.join(', ')}</span>
      </div>
    </div>
  );
};

export const BullBearPanel: React.FC<BullBearPanelProps> = ({ ticker }) => {
  const [paraphrase, setParaphrase] = useState(false);

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['bull-bear', ticker, paraphrase],
    queryFn: () => aiLayerApi.getBullBear(ticker, paraphrase),
    staleTime: 4 * 60 * 1000,
  });

  if (isLoading) {
    return (
      <div className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-6 text-xs text-slate-400 animate-pulse">
        Computing deterministic Bull vs Bear breakdown for {ticker}…
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="bg-white dark:bg-fintech-card rounded-2xl border border-rose-500/30 p-6 text-xs text-rose-500 flex items-center justify-between">
        <span>Unable to load Bull vs Bear breakdown.</span>
        <button type="button" onClick={() => refetch()} className="underline font-semibold">
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-100 dark:border-slate-800">
        <div>
          <h3 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <span>Deterministic Bull vs Bear Breakdown</span>
            <ProvisionalBadge isProvisional={data.is_provisional} asOf={data.as_of} compact />
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Rule-based side-by-side summary from {ticker}&apos;s computed metrics — works without an LLM.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setParaphrase((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
              paraphrase
                ? 'bg-purple-500/15 border-purple-500/40 text-purple-400'
                : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800'
            }`}
            title="Optional: rephrase existing bullets with server-side Gemini (falls back to deterministic if no key is configured)"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>{data.paraphrase_mode === 'gemini' ? 'Paraphrased (Gemini)' : 'Paraphrase (Optional)'}</span>
          </button>
          <button
            type="button"
            onClick={() => refetch()}
            className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-500 hover:text-slate-900 dark:hover:text-white"
            aria-label="Refresh Bull vs Bear"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {data.verification_warning && (
        <div className="flex items-start gap-2 p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-600 dark:text-amber-300 text-xs">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{data.verification_warning}</span>
        </div>
      )}

      {/* Side-by-side Bullish vs Bearish */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="space-y-2.5">
          <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-emerald-500">
            <TrendingUp className="w-4 h-4" />
            <span>Bullish Factors ({data.bullish.length})</span>
          </div>
          {data.bullish.length === 0 ? (
            <p className="text-xs text-slate-400 italic p-3 rounded-xl border border-dashed border-slate-200 dark:border-slate-800">
              No bullish rules triggered on current metrics.
            </p>
          ) : (
            data.bullish.map((b) => <BulletCard key={b.id} bullet={b} tone="bull" />)
          )}
        </div>

        <div className="space-y-2.5">
          <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-rose-500">
            <TrendingDown className="w-4 h-4" />
            <span>Bearish &amp; Risk Factors ({data.bearish.length})</span>
          </div>
          {data.bearish.length === 0 ? (
            <p className="text-xs text-slate-400 italic p-3 rounded-xl border border-dashed border-slate-200 dark:border-slate-800">
              No bearish or elevated-risk rules triggered on current metrics.
            </p>
          ) : (
            data.bearish.map((b) => <BulletCard key={b.id} bullet={b} tone="bear" />)
          )}
        </div>
      </div>

      {/* Neutral / Unavailable Data Notes */}
      {data.neutral_or_unavailable.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-slate-100 dark:border-slate-800">
          <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-400">
            <Info className="w-3.5 h-3.5" />
            <span>Neutral &amp; Unavailable Data Notes ({data.neutral_or_unavailable.length})</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {data.neutral_or_unavailable.map((b) => (
              <BulletCard key={b.id} bullet={b} tone="neutral" />
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
export default BullBearPanel;
