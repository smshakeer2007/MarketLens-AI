import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  Bot,
  ChevronDown,
  ChevronRight,
  Database,
  Send,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { aiLayerApi } from '../../api/aiLayer';
import type { ChatResponse, ChatTurn } from '../../types/aiLayer';
import { ProvisionalBadge } from '../ProvisionalBadge';

interface AskStockPanelProps {
  ticker: string;
}

interface ChatMessageEntry {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  meta?: ChatResponse;
}

const SUGGESTED_QUESTIONS = [
  'What is the Signal Score breakdown and trend?',
  'Summarize valuation (P/E, P/B) and any earnings-quality caveats',
  'What are the key risks or missing data points?',
  'How has it performed vs its benchmark over 3 months?',
  'What does ROCE mean?',
  'Should I buy this stock?',
];

export const AskStockPanel: React.FC<AskStockPanelProps> = ({ ticker }) => {
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState<ChatMessageEntry[]>([]);
  const [sending, setSending] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showDataUsed, setShowDataUsed] = useState(false);
  const [factsFilter, setFactsFilter] = useState('');

  const {
    data: bundle,
    isLoading: factsLoading,
    isError: factsError,
    refetch: refetchFacts,
  } = useQuery({
    queryKey: ['facts-bundle', ticker],
    queryFn: () => aiLayerApi.getFactsBundle(ticker),
    staleTime: 4 * 60 * 1000,
  });

  const sortedFacts = useMemo(() => {
    if (!bundle) return [];
    const needle = factsFilter.trim().toLowerCase();
    return Object.values(bundle.facts)
      .filter((f) => !needle || f.key.toLowerCase().includes(needle))
      .sort((a, b) => a.key.localeCompare(b.key));
  }, [bundle, factsFilter]);

  const handleSend = async (rawQ?: string) => {
    const q = (rawQ ?? question).trim();
    if (!q || sending) return;
    if (q.length > 500) {
      setErrorMsg('Question must be 500 characters or fewer.');
      return;
    }

    setErrorMsg(null);
    const userEntry: ChatMessageEntry = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: q,
    };

    // Keep up to last 6 turns (12 messages) for request context
    const history: ChatTurn[] = messages.slice(-12).map((m) => ({
      role: m.role,
      content: m.content,
    }));

    setMessages((prev) => [...prev, userEntry]);
    if (!rawQ) setQuestion('');
    setSending(true);

    try {
      const resp = await aiLayerApi.chatAboutStock(ticker, { question: q, history });
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: resp.answer,
          meta: resp,
        },
      ]);
    } catch (err: unknown) {
      const maybeAxios = err as { response?: { status?: number; data?: { detail?: string } }; message?: string };
      if (maybeAxios?.response?.status === 429) {
        setErrorMsg(
          maybeAxios.response.data?.detail ||
            'Chat rate limit reached. Please wait a moment before asking another question.'
        );
      } else {
        setErrorMsg(
          maybeAxios?.response?.data?.detail ||
            maybeAxios?.message ||
            'Unable to answer question right now.'
        );
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header & Grounding Banner */}
      <div className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-blue-500/10 text-blue-500 flex items-center justify-center">
              <Bot className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                <span>Ask About {ticker}</span>
                {bundle?.is_provisional && (
                  <ProvisionalBadge isProvisional={bundle.is_provisional} asOf={bundle.as_of} compact />
                )}
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Answers strictly from MarketLens AI&apos;s computed facts bundle — zero invented numbers, zero buy/sell advice.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setShowDataUsed((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition"
          >
            <Database className="w-3.5 h-3.5 text-blue-500" />
            <span>Data used ({bundle ? Object.keys(bundle.facts).length : '…'})</span>
            {showDataUsed ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
          </button>
        </div>

        {/* Suggested Chips */}
        <div className="flex flex-wrap gap-1.5">
          {SUGGESTED_QUESTIONS.map((sq) => (
            <button
              key={sq}
              type="button"
              disabled={sending}
              onClick={() => handleSend(sq)}
              className="text-[11px] px-2.5 py-1 rounded-full bg-slate-100 dark:bg-slate-800/80 hover:bg-blue-500/15 hover:text-blue-500 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 transition disabled:opacity-50"
            >
              {sq}
            </button>
          ))}
        </div>

        {/* Conversation Thread */}
        <div className="space-y-3 max-h-[420px] overflow-y-auto pr-1">
          {messages.length === 0 ? (
            <div className="rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-dashed border-slate-200 dark:border-slate-800 p-6 text-center text-xs text-slate-500 dark:text-slate-400">
              Ask a question below or pick a prompt chip above to inspect {ticker}&apos;s technicals, fundamentals, risks, or metric definitions.
            </div>
          ) : (
            messages.map((m) => (
              <div
                key={m.id}
                className={`rounded-xl p-3.5 text-xs leading-relaxed ${
                  m.role === 'user'
                    ? 'bg-blue-600 text-white ml-8 sm:ml-16'
                    : 'bg-slate-50 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-800 text-slate-800 dark:text-slate-200 mr-4 sm:mr-10 space-y-2'
                }`}
              >
                {m.role === 'assistant' && m.meta && (
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-1.5 border-b border-slate-200/70 dark:border-slate-800">
                    <div className="flex items-center gap-1.5">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                          m.meta.mode === 'gemini'
                            ? 'bg-purple-500/15 text-purple-400 border border-purple-500/30'
                            : 'bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
                        }`}
                        title={m.meta.fallback_reason || undefined}
                      >
                        <Sparkles className="w-2.5 h-2.5" />
                        {m.meta.mode === 'gemini' ? 'Gemini Grounded' : 'Deterministic Fallback'}
                      </span>
                      {m.meta.recommendation_filtered && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-blue-500/15 text-blue-400">
                          <ShieldCheck className="w-2.5 h-2.5" />
                          Non-Advisory Filter Applied
                        </span>
                      )}
                    </div>
                    <span className="text-[10px] text-slate-400 font-mono">
                      as of {m.meta.as_of}
                    </span>
                  </div>
                )}

                <p className="whitespace-pre-wrap">{m.content}</p>

                {m.meta?.verification_warning && (
                  <div className="flex items-start gap-1.5 p-2 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300 text-[11px]">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                    <span>
                      {m.meta.verification_warning}{' '}
                      {m.meta.unverified_numbers.length > 0 &&
                        `(${m.meta.unverified_numbers.join(', ')})`}
                    </span>
                  </div>
                )}

                {m.meta && m.meta.cited_fact_keys.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1 pt-1">
                    <span className="text-[10px] text-slate-400 mr-1">Cited facts:</span>
                    {m.meta.cited_fact_keys.map((fk) => (
                      <code
                        key={fk}
                        className="text-[10px] px-1.5 py-0.5 rounded bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-mono"
                      >
                        {fk}
                      </code>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>

        {errorMsg && (
          <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-500 text-xs flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {/* Input Form */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
          className="flex gap-2"
        >
          <div className="flex-1 relative">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              maxLength={500}
              placeholder={`Ask a factual question about ${ticker} (max 500 chars)…`}
              className="w-full px-3.5 py-2.5 pr-14 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <span className="absolute right-3 top-1/2 -translate-y-1/2 text-[10px] text-slate-400 font-mono">
              {question.length}/500
            </span>
          </div>
          <button
            type="submit"
            disabled={sending || !question.trim()}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-xs font-semibold transition"
          >
            <Send className="w-3.5 h-3.5" />
            <span>{sending ? 'Thinking…' : 'Ask'}</span>
          </button>
        </form>

        <p className="text-[11px] text-slate-400">
          {bundle?.disclaimer ||
            'MarketLens AI is an educational tool only, NOT financial advice. Chat questions are not stored on the server.'}
        </p>
      </div>

      {/* Collapsible "Data used" Facts Bundle Inspector */}
      {showDataUsed && (
        <div className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                Data Used — Canonical Facts Bundle ({ticker})
              </h3>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Every number the AI can cite comes from this JSON snapshot. Missing items are listed explicitly with reasons.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={factsFilter}
                onChange={(e) => setFactsFilter(e.target.value)}
                placeholder="Filter keys…"
                className="px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-xs"
              />
              <button
                type="button"
                onClick={() => refetchFacts()}
                className="text-xs text-blue-500 hover:underline font-medium"
              >
                Reload
              </button>
            </div>
          </div>

          {factsLoading ? (
            <p className="text-xs text-slate-400 animate-pulse">Loading facts bundle…</p>
          ) : factsError || !bundle ? (
            <p className="text-xs text-rose-500">Failed to load facts bundle.</p>
          ) : (
            <div className="overflow-x-auto max-h-80 overflow-y-auto rounded-xl border border-slate-200 dark:border-slate-800">
              <table className="w-full text-[11px] text-left">
                <thead className="bg-slate-50 dark:bg-slate-900/80 text-slate-500 sticky top-0">
                  <tr>
                    <th className="py-2 px-3">Fact Key</th>
                    <th className="py-2 px-3">Value</th>
                    <th className="py-2 px-3">Unit</th>
                    <th className="py-2 px-3">Missing / Note</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                  {sortedFacts.map((f) => (
                    <tr key={f.key}>
                      <td className="py-1.5 px-3 font-mono text-slate-700 dark:text-slate-300">{f.key}</td>
                      <td className="py-1.5 px-3 font-semibold text-slate-900 dark:text-white">
                        {f.value === null || f.value === undefined ? (
                          <span className="text-slate-400 font-normal">null</span>
                        ) : (
                          String(f.value)
                        )}
                      </td>
                      <td className="py-1.5 px-3 text-slate-400">{f.unit || '—'}</td>
                      <td className="py-1.5 px-3 text-slate-500 dark:text-slate-400">{f.reason || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
export default AskStockPanel;
