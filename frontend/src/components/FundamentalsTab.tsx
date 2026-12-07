import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import {
  Award,
  TrendingUp,
  ShieldAlert,
  ShieldCheck,
  Percent,
  Layers,
  HelpCircle,
  RefreshCw,
  AlertTriangle,
  Info,
  CheckCircle2,
  XCircle,
  Clock,
  PieChart as PieIcon,
  Compass,
} from 'lucide-react';
import { getStockFundamentals } from '../api/client';
import { ProvisionalBadge } from './ProvisionalBadge';
import { StaleDataBanner } from './StaleDataBanner';
import { getGlossaryTooltip } from '../utils/glossary';
import { downloadFundamentalsExport } from '../api/exports';
import { isIndianTicker, getCurrencySymbol } from '../utils/formatters';
import type {
  StockFundamentalsResponse,
  RatioItem,
  ScorePillar,
} from '../types';

interface FundamentalsTabProps {
  ticker: string;
}

export const FundamentalsTab: React.FC<FundamentalsTabProps> = ({ ticker }) => {
  const [ratioCategory, setRatioCategory] = useState<string>('all');
  const [trendView, setTrendView] = useState<'annual' | 'quarterly'>('annual');
  const isIndian = isIndianTicker(ticker);
  const currSym = getCurrencySymbol(undefined, ticker);

  const {
    data: fundamentals,
    isLoading,
    isError,
    error,
    refetch,
    isFetching,
  } = useQuery<StockFundamentalsResponse>({
    queryKey: ['stockFundamentals', ticker],
    queryFn: () => getStockFundamentals(ticker),
    staleTime: 1000 * 60 * 60 * 12, // 12-hour frontend cache (backend caches 24h)
    retry: 2,
  });

  if (isLoading) {
    return (
      <div className="space-y-6 animate-pulse py-4">
        <div className="h-28 bg-slate-200 dark:bg-fintech-card rounded-2xl w-full" />
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-32 bg-slate-200 dark:bg-fintech-card rounded-2xl" />
          ))}
        </div>
        <div className="h-64 bg-slate-200 dark:bg-fintech-card rounded-2xl w-full" />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="h-56 bg-slate-200 dark:bg-fintech-card rounded-2xl" />
          <div className="h-56 bg-slate-200 dark:bg-fintech-card rounded-2xl" />
        </div>
      </div>
    );
  }

  if (isError || !fundamentals) {
    return (
      <div className="bg-rose-50 dark:bg-rose-950/20 border border-rose-200 dark:border-rose-900/50 rounded-2xl p-8 text-center my-6 max-w-2xl mx-auto shadow-sm">
        <AlertTriangle className="w-12 h-12 text-rose-500 mx-auto mb-4" />
        <h2 className="text-xl font-bold text-rose-900 dark:text-rose-200 mb-2">
          Unable to Load Fundamentals for {ticker}
        </h2>
        <p className="text-sm text-rose-600 dark:text-rose-400 max-w-md mx-auto mb-6">
          {error instanceof Error
            ? error.message
            : 'Financial statements or accounting metrics are currently unavailable for this symbol.'}
        </p>
        <button
          onClick={() => refetch()}
          className="inline-flex items-center space-x-2 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-sm font-semibold transition"
        >
          <RefreshCw className="w-4 h-4" />
          <span>Retry Loading Fundamentals</span>
        </button>
      </div>
    );
  }

  const {
    fundamental_score,
    combined_verdict,
    piotroski_f_score,
    altman_z_score,
    valuation_percentile,
    shareholding,
    ratios,
    annual_trends,
    quarterly_trends,
    is_financial_sector,
    earnings_quality,
    last_refreshed,
  } = fundamentals;

  // Filter ratios by selected category
  const filteredRatios =
    ratioCategory === 'all'
      ? ratios
      : ratios.filter((r) => r.category.toLowerCase() === ratioCategory.toLowerCase());

  // Format currency amounts (₹ Cr for India, $B/M for US)
  const formatAmount = (val?: number | null) => {
    if (val === null || val === undefined || isNaN(val)) return '—';
    if (isIndian) {
      if (Math.abs(val) >= 1e7) {
        return `₹${(val / 1e7).toFixed(2)} Cr`;
      } else if (Math.abs(val) >= 1e5) {
        return `₹${(val / 1e5).toFixed(2)} L`;
      }
      return `₹${val.toLocaleString('en-IN')}`;
    } else {
      if (Math.abs(val) >= 1e9) {
        return `$${(val / 1e9).toFixed(2)}B`;
      } else if (Math.abs(val) >= 1e6) {
        return `$${(val / 1e6).toFixed(2)}M`;
      }
      return `$${val.toLocaleString('en-US')}`;
    }
  };

  // Score color helper
  const getScoreColor = (score: number) => {
    if (score >= 70) return 'text-emerald-500 border-emerald-500/30 bg-emerald-50 dark:bg-emerald-950/20';
    if (score >= 50) return 'text-blue-500 border-blue-500/30 bg-blue-50 dark:bg-blue-950/20';
    if (score >= 35) return 'text-amber-500 border-amber-500/30 bg-amber-50 dark:bg-amber-950/20';
    return 'text-rose-500 border-rose-500/30 bg-rose-50 dark:bg-rose-950/20';
  };

  // Chart data preparation for Annual Trends
  const annualChartData = [...(annual_trends || [])]
    .reverse()
    .map((item) => ({
      name: item.year,
      Revenue: item.revenue ? (isIndian ? item.revenue / 1e7 : item.revenue / 1e9) : 0,
      'Net Income': item.net_income ? (isIndian ? item.net_income / 1e7 : item.net_income / 1e9) : 0,
      'Operating Cash Flow': item.operating_cash_flow
        ? isIndian
          ? item.operating_cash_flow / 1e7
          : item.operating_cash_flow / 1e9
        : 0,
    }));

  return (
    <div className="space-y-6">
      <StaleDataBanner isStale={fundamentals.is_stale} asOf={fundamentals.as_of || last_refreshed} />
      {/* 1. Header Toolbar with Refresh & Sector Context */}
      <div className="bg-white dark:bg-fintech-card p-4 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          <span className="font-semibold text-slate-900 dark:text-slate-200 text-sm">
            {fundamentals.company_name} ({fundamentals.ticker})
          </span>
          {fundamentals.sector && (
            <span className="px-2.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-medium">
              {fundamentals.sector}
            </span>
          )}
          {fundamentals.industry && (
            <span className="px-2.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
              {fundamentals.industry}
            </span>
          )}
          <span className="flex items-center space-x-1 text-slate-400 ml-auto sm:ml-2">
            <Clock className="w-3.5 h-3.5" />
            <span>Refreshed: {last_refreshed} UTC (24h TTL)</span>
          </span>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => downloadFundamentalsExport(ticker, 'xlsx')}
            className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition"
            title="Export Fundamental Ratios to Excel (.xlsx)"
          >
            <span>Excel</span>
          </button>
          <button
            onClick={() => refetch()}
            disabled={isFetching}
            className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition shrink-0"
            title="Force refresh financial statements and ratios"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? 'animate-spin text-blue-500' : ''}`} />
            <span>{isFetching ? 'Refreshing...' : 'Refresh Data'}</span>
          </button>
        </div>
      </div>

      {/* Financial Sector Alert Banner */}
      {is_financial_sector && (
        <div className="bg-amber-50 dark:bg-amber-950/20 border border-amber-200 dark:border-amber-900/50 rounded-2xl p-4 flex items-start space-x-3 text-xs text-amber-900 dark:text-amber-200">
          <Info className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-bold">
              Financial Sector Profile (Banking / NBFC / Insurance)
            </p>
            <p className="text-amber-800 dark:text-amber-300 leading-relaxed">
              Banks and lending institutions treat customer deposits as liabilities and financial intermediation as their core business.
              Traditional industrial solvency formulas (Debt-to-Equity, ROCE, Current Ratio, Piotroski F-score, and Altman Z-score)
              are marked <b>Not Applicable</b>. The composite Fundamental Score is automatically re-weighted to bank profitability
              (ROE, ROA), growth, and valuation.
            </p>
          </div>
        </div>
      )}

      {/* 2. Top Metric Cards: Fundamental Score & Combined Verdict */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        
        {/* Composite Fundamental Score Card */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm lg:col-span-1 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center space-x-2 text-xs font-semibold text-slate-400">
                <Award className="w-4 h-4 text-blue-500" />
                <span>Fundamental Score</span>
              </div>
              <span className={`px-2.5 py-0.5 rounded-full text-xs font-bold border ${getScoreColor(fundamental_score.total_score)}`}>
                {fundamental_score.rating}
              </span>
            </div>

            <div className="flex items-baseline space-x-2 my-2">
              <span className="text-4xl font-extrabold text-slate-900 dark:text-white tracking-tight">
                {fundamental_score.total_score.toFixed(1)}
              </span>
              <span className="text-slate-400 text-sm font-semibold">/ 100</span>
            </div>

            {/* Progress bar */}
            <div className="w-full h-2.5 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden my-3">
              <div
                className={`h-full rounded-full transition-all duration-500 ${
                  fundamental_score.total_score >= 70
                    ? 'bg-emerald-500'
                    : fundamental_score.total_score >= 50
                    ? 'bg-blue-500'
                    : fundamental_score.total_score >= 35
                    ? 'bg-amber-500'
                    : 'bg-rose-500'
                }`}
                style={{ width: `${Math.min(100, Math.max(0, fundamental_score.total_score))}%` }}
              />
            </div>

            {fundamental_score.methodology_note && (
              <p className="text-[11px] text-amber-600 dark:text-amber-400 mt-2 font-medium">
                {fundamental_score.methodology_note}
              </p>
            )}
          </div>

          {/* Mini Pillars Overview */}
          <div className="grid grid-cols-2 gap-2 mt-4 pt-4 border-t border-slate-100 dark:border-slate-800 text-xs">
            {fundamental_score.pillars.map((pillar) => (
              <div key={pillar.name} className="p-2 rounded-xl bg-slate-50 dark:bg-slate-900/50">
                <div className="flex justify-between items-center text-slate-500 dark:text-slate-400 text-[11px]">
                  <span>{pillar.name}</span>
                  <span className="font-bold text-slate-900 dark:text-slate-200">
                    {pillar.score.toFixed(0)}
                  </span>
                </div>
                <div className="w-full h-1 bg-slate-200 dark:bg-slate-800 rounded-full mt-1.5 overflow-hidden">
                  <div
                    className="h-full bg-blue-500 rounded-full"
                    style={{ width: `${Math.min(100, Math.max(0, pillar.score))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Combined Verdict Card (2D Taxonomy) */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm lg:col-span-2 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center space-x-2 text-xs font-semibold text-slate-400">
                <Compass className="w-4 h-4 text-purple-500" />
                <span>Combined Verdict (Technical + Fundamental)</span>
                <ProvisionalBadge
                  isProvisional={combined_verdict.is_provisional}
                  asOf={combined_verdict.as_of}
                />
              </div>
              <span className="text-[11px] font-medium text-slate-400">
                Descriptive Taxonomy • Non-Prescriptive
              </span>
            </div>

            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 my-2">
              <div>
                <h3 className="text-xl font-bold text-slate-900 dark:text-white">
                  {combined_verdict.quadrant_label}
                </h3>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-1 max-w-xl leading-relaxed">
                  {combined_verdict.quadrant_description}
                </p>
              </div>

              {/* Coordinates Pill */}
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-800 flex items-center space-x-4 shrink-0 text-center">
                <div>
                  <div className="text-[10px] text-slate-400 font-bold uppercase">Fundamental</div>
                  <div className="text-base font-extrabold text-blue-600 dark:text-blue-400">
                    {combined_verdict.fundamental_score.toFixed(0)}/100
                  </div>
                </div>
                <div className="w-px h-8 bg-slate-200 dark:bg-slate-700" />
                <div>
                  <div className="text-[10px] text-slate-400 font-bold uppercase">Technical</div>
                  <div className={`text-base font-extrabold ${combined_verdict.technical_score >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                    {combined_verdict.technical_score >= 0 ? '+' : ''}
                    {combined_verdict.technical_score.toFixed(0)}
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 text-[11px] text-slate-400 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <span>Thresholds: {combined_verdict.thresholds_used}</span>
            <span className="italic text-slate-500 dark:text-slate-400">
              {combined_verdict.disclaimer}
            </span>
          </div>
        </div>
      </div>

      {/* 3. Four Score Pillars Detail Grid */}
      <div>
        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-3">
          Fundamental Score Breakdown (4 Pillars)
        </h4>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          {fundamental_score.pillars.map((pillar: ScorePillar) => (
            <div
              key={pillar.name}
              className="bg-white dark:bg-fintech-card p-4 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm"
            >
              <div className="flex justify-between items-center mb-2">
                <span className="text-xs font-bold text-slate-800 dark:text-slate-200">
                  {pillar.name}
                </span>
                <span className="text-[11px] font-semibold text-slate-400">
                  Weight: {Math.round(pillar.weight * 100)}%
                </span>
              </div>

              <div className="flex items-baseline space-x-1.5 my-1">
                <span className="text-2xl font-black text-slate-900 dark:text-white">
                  {pillar.score.toFixed(1)}
                </span>
                <span className="text-xs text-slate-400 font-semibold">/ 100</span>
              </div>

              <div className="w-full h-1.5 bg-slate-100 dark:bg-slate-800 rounded-full my-2 overflow-hidden">
                <div
                  className="h-full bg-blue-500 rounded-full"
                  style={{ width: `${Math.min(100, Math.max(0, pillar.score))}%` }}
                />
              </div>

              {/* Components breakdown */}
              <div className="space-y-1.5 mt-3 pt-2 border-t border-slate-100 dark:border-slate-800">
                {pillar.components.map((comp) => (
                  <div key={comp.name} className="text-[11px] flex justify-between items-center text-slate-500 dark:text-slate-400">
                    <span className="truncate max-w-[140px]" title={comp.reason}>
                      {comp.name}
                    </span>
                    <span className="font-semibold text-slate-700 dark:text-slate-300">
                      {comp.score}/{comp.max_score}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 4. Solvency & Quality Intelligence: Piotroski F-Score & Altman Z''-Score */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        
        {/* Piotroski F-Score Card */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center space-x-2 text-xs font-semibold text-slate-400">
              <ShieldCheck className="w-4 h-4 text-emerald-500" />
              <span>Piotroski F-Score (0-9)</span>
            </div>
            {piotroski_f_score.is_applicable && (
              <span className={`px-2.5 py-0.5 rounded-full text-xs font-bold border ${
                (piotroski_f_score.score || 0) >= 7
                  ? 'text-emerald-500 border-emerald-500/30 bg-emerald-50 dark:bg-emerald-950/20'
                  : (piotroski_f_score.score || 0) >= 5
                  ? 'text-amber-500 border-amber-500/30 bg-amber-50 dark:bg-amber-950/20'
                  : 'text-rose-500 border-rose-500/30 bg-rose-50 dark:bg-rose-950/20'
              }`}>
                {piotroski_f_score.category}
              </span>
            )}
          </div>

          {!piotroski_f_score.is_applicable ? (
            <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-900/50 text-xs text-slate-500 dark:text-slate-400 space-y-1">
              <span className="font-bold text-slate-700 dark:text-slate-300">
                Not Applicable (Financial Sector)
              </span>
              <p>{piotroski_f_score.note || piotroski_f_score.description}</p>
            </div>
          ) : (
            <div>
              <div className="flex items-baseline space-x-2 my-1">
                <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
                  {piotroski_f_score.score ?? '—'}
                </span>
                <span className="text-slate-400 text-sm font-semibold">/ 9 Signals</span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
                {piotroski_f_score.description}
              </p>

              {/* 9 Signals List */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                {piotroski_f_score.signals.map((sig) => (
                  <div
                    key={sig.id}
                    className="flex items-center space-x-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-900/50"
                  >
                    {sig.passed ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
                    ) : (
                      <XCircle className="w-4 h-4 text-slate-400 dark:text-slate-600 shrink-0" />
                    )}
                    <div className="truncate">
                      <p className={`font-semibold text-[11px] truncate ${sig.passed ? 'text-slate-900 dark:text-slate-200' : 'text-slate-500'}`}>
                        {sig.name}
                      </p>
                      <p className="text-[10px] text-slate-400 truncate" title={sig.reason}>
                        {sig.reason}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Altman Z''-Score Card */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center space-x-2 text-xs font-semibold text-slate-400">
              <ShieldAlert className="w-4 h-4 text-blue-500" />
              <span>Altman Z-Score</span>
            </div>
            {altman_z_score.is_applicable && (
              <span className={`px-2.5 py-0.5 rounded-full text-xs font-bold border ${
                altman_z_score.zone === 'Safe Zone'
                  ? 'text-emerald-500 border-emerald-500/30 bg-emerald-50 dark:bg-emerald-950/20'
                  : altman_z_score.zone === 'Grey Zone'
                  ? 'text-amber-500 border-amber-500/30 bg-amber-50 dark:bg-amber-950/20'
                  : 'text-rose-500 border-rose-500/30 bg-rose-50 dark:bg-rose-950/20'
              }`}>
                {altman_z_score.zone}
              </span>
            )}
          </div>

          {!altman_z_score.is_applicable ? (
            <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-900/50 text-xs text-slate-500 dark:text-slate-400 space-y-1">
              <span className="font-bold text-slate-700 dark:text-slate-300">
                Not Applicable (Financial Sector)
              </span>
              <p>{altman_z_score.note || altman_z_score.description}</p>
            </div>
          ) : (
            <div>
              <div className="flex items-baseline space-x-2 my-1">
                <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
                  {altman_z_score.score !== null && altman_z_score.score !== undefined
                    ? altman_z_score.score.toFixed(2)
                    : '—'}
                </span>
                <span className="text-slate-400 text-xs font-medium">
                  ({altman_z_score.variant})
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
                {altman_z_score.description}
              </p>

              {/* Zone Threshold Legend */}
              <div className="space-y-2 mt-4 p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 text-xs">
                <div className="flex justify-between items-center text-[11px]">
                  <span className="text-emerald-600 dark:text-emerald-400 font-semibold flex items-center space-x-1">
                    <span className="w-2 h-2 rounded-full bg-emerald-500" />
                    <span>Safe Zone (Z'' &gt; 2.60)</span>
                  </span>
                  <span className="text-slate-400">Minimal bankruptcy probability</span>
                </div>
                <div className="flex justify-between items-center text-[11px]">
                  <span className="text-amber-600 dark:text-amber-400 font-semibold flex items-center space-x-1">
                    <span className="w-2 h-2 rounded-full bg-amber-500" />
                    <span>Grey Zone (1.10 - 2.60)</span>
                  </span>
                  <span className="text-slate-400">Moderate credit/solvency watch</span>
                </div>
                <div className="flex justify-between items-center text-[11px]">
                  <span className="text-rose-600 dark:text-rose-400 font-semibold flex items-center space-x-1">
                    <span className="w-2 h-2 rounded-full bg-rose-500" />
                    <span>Distress Zone (Z'' &lt; 1.10)</span>
                  </span>
                  <span className="text-slate-400">High financial distress risk</span>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 5. Key Ratios Grid */}
      <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-6">
          <div className="flex items-center space-x-2 text-xs font-semibold text-slate-400">
            <Percent className="w-4 h-4 text-blue-500" />
            <span>Comprehensive Financial Ratios</span>
          </div>

          {/* Category Filter Tabs */}
          <div className="flex flex-wrap gap-1 p-1 bg-slate-100 dark:bg-slate-900 rounded-xl text-xs">
            {['all', 'valuation', 'profitability', 'solvency', 'efficiency'].map((cat) => (
              <button
                key={cat}
                onClick={() => setRatioCategory(cat)}
                className={`px-3 py-1 rounded-lg font-semibold capitalize transition ${
                  ratioCategory === cat
                    ? 'bg-white dark:bg-fintech-card text-blue-600 dark:text-blue-400 shadow-sm'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>
        </div>

        {/* Ratios Table / Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {filteredRatios.map((r: RatioItem) => (
            <div
              key={r.key}
              className="p-4 rounded-xl border border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-900/30 flex flex-col justify-between"
            >
              <div>
                <div className="flex justify-between items-start mb-1.5">
                  <span
                    className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center space-x-1"
                    title={getGlossaryTooltip(r.key) || r.description}
                  >
                    <span>{r.name}</span>
                    {getGlossaryTooltip(r.key) && (
                      <HelpCircle className="w-3 h-3 text-slate-400 shrink-0" />
                    )}
                  </span>
                  <span
                    className={`text-[10px] font-bold px-2 py-0.5 rounded-md ${
                      !r.is_applicable
                        ? 'bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-400'
                        : r.status === 'good'
                        ? 'bg-emerald-100 dark:bg-emerald-950/40 text-emerald-600 dark:text-emerald-400'
                        : r.status === 'poor'
                        ? 'bg-rose-100 dark:bg-rose-950/40 text-rose-600 dark:text-rose-400'
                        : 'bg-amber-100 dark:bg-amber-950/40 text-amber-600 dark:text-amber-400'
                    }`}
                  >
                    {!r.is_applicable ? 'N/A (Financial)' : r.status ? r.status.toUpperCase() : 'NEUTRAL'}
                  </span>
                </div>

                <div className="my-1">
                  {!r.is_applicable ? (
                    <span className="text-xs text-slate-400 italic">
                      {r.status_message || 'Not applicable'}
                    </span>
                  ) : r.value !== null && r.value !== undefined ? (
                    <span className="text-xl font-bold text-slate-900 dark:text-white tracking-tight">
                      {r.value.toFixed(2)}
                      <span className="text-xs text-slate-500 ml-0.5">{r.unit}</span>
                    </span>
                  ) : (
                    <span className="text-sm text-slate-400">N/A</span>
                  )}
                </div>
              </div>

              <div className="mt-2 pt-2 border-t border-slate-200/60 dark:border-slate-800/60 text-[11px] text-slate-500 dark:text-slate-400 space-y-1.5">
                {earnings_quality?.has_warning && (r.key === 'trailing_pe' || r.key === 'roe') && (
                  <div
                    className="flex items-start gap-1.5 p-1.5 rounded-md bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800/60 text-amber-800 dark:text-amber-300 text-[10px] leading-snug"
                    title={earnings_quality.message}
                  >
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
                    <span>{earnings_quality.message}</span>
                  </div>
                )}
                <span className="truncate block" title={r.description}>
                  {r.benchmark ? `Benchmark: ${r.benchmark}` : r.description}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 6. Multi-Year Financial Trends (Annual & Quarterly) */}
      <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-6">
          <div className="flex items-center space-x-2 text-xs font-semibold text-slate-400">
            <TrendingUp className="w-4 h-4 text-emerald-500" />
            <span>Financial Statements & Trend Analysis</span>
          </div>

          {/* Trend Toggle */}
          <div className="flex gap-1 p-1 bg-slate-100 dark:bg-slate-900 rounded-xl text-xs">
            <button
              onClick={() => setTrendView('annual')}
              className={`px-3 py-1 rounded-lg font-semibold transition ${
                trendView === 'annual'
                  ? 'bg-white dark:bg-fintech-card text-blue-600 dark:text-blue-400 shadow-sm'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              Annual Trends
            </button>
            <button
              onClick={() => setTrendView('quarterly')}
              className={`px-3 py-1 rounded-lg font-semibold transition ${
                trendView === 'quarterly'
                  ? 'bg-white dark:bg-fintech-card text-blue-600 dark:text-blue-400 shadow-sm'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              Quarterly Trends (YoY/QoQ)
            </button>
          </div>
        </div>

        {trendView === 'annual' ? (
          <div className="space-y-6">
            {/* Visual Recharts Bar Chart */}
            {annualChartData.length > 0 && (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={annualChartData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                    <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                    <YAxis
                      tick={{ fontSize: 11 }}
                      tickFormatter={(val) => `${val}${isIndian ? ' Cr' : 'B'}`}
                    />
                    <Tooltip
                      formatter={(val: any) => [
                        `${currSym}${Number(val).toFixed(2)}${isIndian ? ' Cr' : 'B'}`,
                      ]}
                      contentStyle={{
                        backgroundColor: '#1e293b',
                        borderColor: '#334155',
                        borderRadius: '0.75rem',
                        fontSize: '12px',
                        color: '#fff',
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '8px' }} />
                    <Bar dataKey="Revenue" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="Net Income" fill="#10b981" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="Operating Cash Flow" fill="#8b5cf6" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}

            {/* Annual Table */}
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-400 font-semibold">
                    <th className="py-2.5 px-3">Fiscal Year</th>
                    <th className="py-2.5 px-3">Revenue</th>
                    <th className="py-2.5 px-3">Net Income</th>
                    <th className="py-2.5 px-3">Net Margin</th>
                    <th className="py-2.5 px-3">Operating Cash Flow</th>
                    <th className="py-2.5 px-3">Diluted EPS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60 font-medium text-slate-700 dark:text-slate-300">
                  {annual_trends.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-4 text-center text-slate-400">
                        Insufficient annual financial statement history from provider.
                      </td>
                    </tr>
                  ) : (
                    annual_trends.map((item) => (
                      <tr key={item.year} className="hover:bg-slate-50/50 dark:hover:bg-slate-900/30">
                        <td className="py-2.5 px-3 font-bold text-slate-900 dark:text-white">
                          {item.year}
                        </td>
                        <td className="py-2.5 px-3">{formatAmount(item.revenue)}</td>
                        <td className="py-2.5 px-3">{formatAmount(item.net_income)}</td>
                        <td className="py-2.5 px-3">
                          {item.net_margin_pct !== null && item.net_margin_pct !== undefined
                            ? `${item.net_margin_pct.toFixed(2)}%`
                            : '—'}
                        </td>
                        <td className="py-2.5 px-3">{formatAmount(item.operating_cash_flow)}</td>
                        <td className="py-2.5 px-3">
                          {item.diluted_eps !== null && item.diluted_eps !== undefined
                            ? `${currSym}${item.diluted_eps.toFixed(2)}`
                            : '—'}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          /* Quarterly Table with YoY/QoQ Growth */
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-400 font-semibold">
                  <th className="py-2.5 px-3">Quarter</th>
                  <th className="py-2.5 px-3">Revenue</th>
                  <th className="py-2.5 px-3">YoY Rev Growth</th>
                  <th className="py-2.5 px-3">QoQ Rev Growth</th>
                  <th className="py-2.5 px-3">Net Income</th>
                  <th className="py-2.5 px-3">YoY Net Income</th>
                  <th className="py-2.5 px-3">Diluted EPS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60 font-medium text-slate-700 dark:text-slate-300">
                {quarterly_trends.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-4 text-center text-slate-400">
                      Insufficient quarterly statement history from provider.
                    </td>
                  </tr>
                ) : (
                  quarterly_trends.map((q) => (
                    <tr key={q.quarter} className="hover:bg-slate-50/50 dark:hover:bg-slate-900/30">
                      <td className="py-2.5 px-3 font-bold text-slate-900 dark:text-white">
                        {q.quarter}
                      </td>
                      <td className="py-2.5 px-3">{formatAmount(q.revenue)}</td>
                      <td className="py-2.5 px-3">
                        {q.yoy_revenue_growth_pct !== null && q.yoy_revenue_growth_pct !== undefined ? (
                          <span
                            className={
                              q.yoy_revenue_growth_pct >= 0 ? 'text-emerald-500 font-bold' : 'text-rose-500 font-bold'
                            }
                          >
                            {q.yoy_revenue_growth_pct >= 0 ? '+' : ''}
                            {q.yoy_revenue_growth_pct.toFixed(1)}%
                          </span>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td className="py-2.5 px-3">
                        {q.qoq_revenue_growth_pct !== null && q.qoq_revenue_growth_pct !== undefined ? (
                          <span
                            className={
                              q.qoq_revenue_growth_pct >= 0 ? 'text-emerald-500' : 'text-rose-500'
                            }
                          >
                            {q.qoq_revenue_growth_pct >= 0 ? '+' : ''}
                            {q.qoq_revenue_growth_pct.toFixed(1)}%
                          </span>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td className="py-2.5 px-3">{formatAmount(q.net_income)}</td>
                      <td className="py-2.5 px-3">
                        {q.yoy_net_income_growth_pct !== null && q.yoy_net_income_growth_pct !== undefined ? (
                          <span
                            className={
                              q.yoy_net_income_growth_pct >= 0 ? 'text-emerald-500 font-bold' : 'text-rose-500 font-bold'
                            }
                          >
                            {q.yoy_net_income_growth_pct >= 0 ? '+' : ''}
                            {q.yoy_net_income_growth_pct.toFixed(1)}%
                          </span>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td className="py-2.5 px-3">
                        {q.diluted_eps !== null && q.diluted_eps !== undefined
                          ? `${currSym}${q.diluted_eps.toFixed(2)}`
                          : '—'}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 7. Valuation Percentile & Shareholding Pattern */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        
        {/* Approximate Valuation Percentile Card */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center space-x-2 text-xs font-semibold text-slate-400">
                <Layers className="w-4 h-4 text-blue-500" />
                <span>Historical Valuation Percentile</span>
              </div>
              <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300">
                APPROXIMATE
              </span>
            </div>

            <div className="flex items-baseline space-x-2 my-2">
              <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
                {valuation_percentile.percentile !== null && valuation_percentile.percentile !== undefined
                  ? `${valuation_percentile.percentile.toFixed(0)}th`
                  : 'N/A'}
              </span>
              <span className="text-slate-400 text-xs font-semibold">
                Percentile vs Stock's 1-2 Year History
              </span>
            </div>

            {/* Visual Min / Median / Max Bar */}
            {valuation_percentile.current_pe && (
              <div className="my-4 space-y-2">
                <div className="flex justify-between text-[11px] text-slate-500">
                  <span>Low: {valuation_percentile.min_pe?.toFixed(1)}x</span>
                  <span>Median: {valuation_percentile.median_pe?.toFixed(1)}x</span>
                  <span>High: {valuation_percentile.max_pe?.toFixed(1)}x</span>
                </div>
                <div className="w-full h-2 bg-slate-100 dark:bg-slate-800 rounded-full relative overflow-hidden">
                  <div
                    className="h-full bg-blue-500 rounded-full"
                    style={{
                      width: `${Math.min(100, Math.max(0, valuation_percentile.percentile || 50))}%`,
                    }}
                  />
                </div>
                <div className="text-[11px] font-semibold text-slate-700 dark:text-slate-300 text-center">
                  Current Trailing P/E: {valuation_percentile.current_pe.toFixed(2)}x
                </div>
              </div>
            )}
          </div>

          <div className="mt-4 p-3 rounded-xl bg-slate-50 dark:bg-slate-900/40 border border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400">
            <span className="font-semibold block mb-0.5 text-slate-700 dark:text-slate-300">
              Methodological Notice:
            </span>
            <p>
              {valuation_percentile.caveat ||
                'This valuation percentile is mathematically approximated from 1-year daily price history and trailing EPS, not point-in-time P/E from accounting balance sheets. Historical point-in-time P/E is not provided by the current data source; treat this metric as an indicative relative benchmark.'}
            </p>
          </div>
        </div>

        {/* Shareholding Pattern Card */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center space-x-2 text-xs font-semibold text-slate-400">
                <PieIcon className="w-4 h-4 text-purple-500" />
                <span>Shareholding Pattern & Promoter Pledging</span>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3 my-3">
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 text-center">
                <div className="text-[10px] text-slate-400 font-bold uppercase">Insiders</div>
                <div className="text-lg font-bold text-slate-900 dark:text-white mt-0.5">
                  {shareholding.insiders_pct !== null && shareholding.insiders_pct !== undefined
                    ? `${shareholding.insiders_pct.toFixed(1)}%`
                    : 'N/A'}
                </div>
              </div>

              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 text-center">
                <div className="text-[10px] text-slate-400 font-bold uppercase">Institutions</div>
                <div className="text-lg font-bold text-slate-900 dark:text-white mt-0.5">
                  {shareholding.institutions_pct !== null && shareholding.institutions_pct !== undefined
                    ? `${shareholding.institutions_pct.toFixed(1)}%`
                    : 'N/A'}
                </div>
              </div>

              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/50 text-center">
                <div className="text-[10px] text-slate-400 font-bold uppercase">Public / Other</div>
                <div className="text-lg font-bold text-slate-900 dark:text-white mt-0.5">
                  {shareholding.public_other_pct !== null && shareholding.public_other_pct !== undefined
                    ? `${shareholding.public_other_pct.toFixed(1)}%`
                    : 'N/A'}
                </div>
              </div>
            </div>

            {/* Provider Data Boundary Notice for FII/DII/Pledging */}
            <div className="space-y-2 mt-4">
              <div className="flex justify-between items-center text-xs p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900/40">
                <span className="font-semibold text-slate-600 dark:text-slate-400">FII Holding:</span>
                <span className="text-[11px] text-slate-500 italic font-medium">
                  {shareholding.fii_status || 'Not available from current data source'}
                </span>
              </div>
              <div className="flex justify-between items-center text-xs p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900/40">
                <span className="font-semibold text-slate-600 dark:text-slate-400">DII Holding:</span>
                <span className="text-[11px] text-slate-500 italic font-medium">
                  {shareholding.dii_status || 'Not available from current data source'}
                </span>
              </div>
              <div className="flex justify-between items-center text-xs p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900/40">
                <span className="font-semibold text-slate-600 dark:text-slate-400">Promoter Pledged:</span>
                <span className="text-[11px] text-slate-500 italic font-medium">
                  {shareholding.promoter_pledging_status || 'Not available from current data source'}
                </span>
              </div>
            </div>
          </div>

          <div className="mt-4 text-[10px] text-slate-400 leading-tight">
            {shareholding.note}
          </div>
        </div>
      </div>

      {/* 8. Educational Disclaimer Footer */}
      <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/20 text-xs text-amber-800 dark:text-amber-200 flex items-start space-x-3">
        <HelpCircle className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
        <div className="space-y-1">
          <p className="font-bold">
            EDUCATIONAL AND QUANTITATIVE RESEARCH TOOL ONLY • NOT FINANCIAL ADVICE
          </p>
          <p className="text-[11px] leading-relaxed text-amber-900/80 dark:text-amber-200/80">
            {fundamentals.disclaimer}
          </p>
        </div>
      </div>

    </div>
  );
};
