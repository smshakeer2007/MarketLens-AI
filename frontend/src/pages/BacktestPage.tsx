import React, { Suspense, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  CartesianGrid,
} from 'recharts';
import {
  Play,
  Award,
  BarChart3,
  AlertTriangle,
  ArrowUpRight,
  ArrowDownRight,
  RotateCcw,
  Info,
  Shield,
  Sliders,
  ChevronDown,
  ChevronRight,
  Briefcase,
} from 'lucide-react';
import { runBacktestV2 } from '../api/backtestV2';
import { downloadBacktestExport } from '../api/exports';
import type { BacktestResponse } from '../types';
import type { BacktestRequestV2, CostModel, FillRule, RiskExitType, SizingMode } from '../types/backtestV2';
import { getCurrencySymbol, isIndianTicker, formatPnL } from '../utils/formatters';

// Lazy-load heavy Phase 7 chart & analytics components
const BacktestReportsSection = React.lazy(() =>
  import('../components/backtest/BacktestReportsSection').then((m) => ({ default: m.BacktestReportsSection }))
);
const BacktestAnalyticsPanels = React.lazy(() =>
  import('../components/backtest/BacktestAnalyticsPanels').then((m) => ({ default: m.BacktestAnalyticsPanels }))
);
const BasketBacktestTab = React.lazy(() =>
  import('../components/backtest/BasketBacktestTab').then((m) => ({ default: m.BasketBacktestTab }))
);

const POPULAR_TICKERS = ['AAPL', 'TSLA', 'NVDA', 'RELIANCE.NS', 'NRBBEARING.NS', 'HDFCBANK.NS'];

export const BacktestPage: React.FC = () => {
  const [pageTab, setPageTab] = useState<'single' | 'basket'>('single');

  // Core Strategy Controls
  const [ticker, setTicker] = useState('AAPL');
  const [inputTicker, setInputTicker] = useState('AAPL');
  const [strategy, setStrategy] = useState('signal_score');
  const [range, setRange] = useState('2y');
  const [initialCapital, setInitialCapital] = useState(10000);
  const [buyThreshold, setBuyThreshold] = useState(20);
  const [sellThreshold, setSellThreshold] = useState(-10);
  const [commissionPct] = useState(0.001);
  const [costModel, setCostModel] = useState<CostModel>('standard');
  const [fillRule, setFillRule] = useState<FillRule>('next_open');

  // Collapsible Risk Exits Controls (off by default)
  const [openRiskExits, setOpenRiskExits] = useState(false);
  const [stopLossType, setStopLossType] = useState<RiskExitType>('none');
  const [stopLossVal, setStopLossVal] = useState(5);
  const [takeProfitType, setTakeProfitType] = useState<RiskExitType>('none');
  const [takeProfitVal, setTakeProfitVal] = useState(15);
  const [trailingStopType, setTrailingStopType] = useState<RiskExitType>('none');
  const [trailingStopVal, setTrailingStopVal] = useState(8);

  // Collapsible Position Sizing Controls (all_in default)
  const [openSizing, setOpenSizing] = useState(false);
  const [sizingMode, setSizingMode] = useState<SizingMode>('all_in');
  const [fixedFractionPct, setFixedFractionPct] = useState(50);
  const [riskPerTradePct, setRiskPerTradePct] = useState(1.0);
  const [atrRiskMultiple, setAtrRiskMultiple] = useState(2.0);
  const [wholeShares, setWholeShares] = useState(false);

  const currSym = getCurrencySymbol(undefined, ticker);
  const isIndian = isIndianTicker(ticker);

  const requestConfig: BacktestRequestV2 = useMemo(
    () => ({
      ticker,
      strategy,
      range,
      initial_capital: initialCapital,
      buy_threshold: buyThreshold,
      sell_threshold: sellThreshold,
      commission_pct: commissionPct,
      cost_model: costModel,
      fill_rule: fillRule,
      stop_loss_type: stopLossType,
      stop_loss_value: stopLossType === 'none' ? null : stopLossVal,
      take_profit_type: takeProfitType,
      take_profit_value: takeProfitType === 'none' ? null : takeProfitVal,
      trailing_stop_type: trailingStopType,
      trailing_stop_value: trailingStopType === 'none' ? null : trailingStopVal,
      sizing_mode: sizingMode,
      fixed_fraction_pct: fixedFractionPct,
      risk_per_trade_pct: riskPerTradePct,
      atr_risk_multiple: atrRiskMultiple,
      whole_shares: wholeShares,
    }),
    [
      ticker,
      strategy,
      range,
      initialCapital,
      buyThreshold,
      sellThreshold,
      commissionPct,
      costModel,
      fillRule,
      stopLossType,
      stopLossVal,
      takeProfitType,
      takeProfitVal,
      trailingStopType,
      trailingStopVal,
      sizingMode,
      fixedFractionPct,
      riskPerTradePct,
      atrRiskMultiple,
      wholeShares,
    ]
  );

  const { data, isLoading, isError, error, refetch } = useQuery<BacktestResponse>({
    queryKey: ['backtestV2', requestConfig],
    queryFn: () => runBacktestV2(requestConfig),
    enabled: pageTab === 'single',
  });

  const handleApplyTicker = (t: string) => {
    const clean = t.trim().toUpperCase();
    if (!clean) return;
    setInputTicker(clean);
    setTicker(clean);
    if (isIndianTicker(clean)) {
      setCostModel('india_realistic');
      if (initialCapital === 10000) {
        setInitialCapital(50000);
      }
    } else {
      setCostModel('standard');
    }
  };

  const handleFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    handleApplyTicker(inputTicker);
  };

  const summary = data?.summary;
  const isOutperforming = summary ? summary.strategy_return_pct > summary.buy_and_hold_return_pct : false;
  const anyRiskExitOn = stopLossType !== 'none' || takeProfitType !== 'none' || trailingStopType !== 'none';

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      {/* Page Header & Tabs */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <span className="p-2 rounded-lg bg-indigo-100 dark:bg-indigo-950 text-indigo-600 dark:text-indigo-400">
              <BarChart3 className="w-5 h-5" />
            </span>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
              Quantitative Strategy Backtester
            </h1>
          </div>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Historical simulation with realistic next-open execution, risk exits, sizing, walk-forward validation, sweeps, Monte Carlo, and basket runs.
          </p>
        </div>

        <div className="flex items-center gap-1 p-1 rounded-xl bg-slate-100 dark:bg-slate-800/80 self-start">
          <button
            type="button"
            onClick={() => setPageTab('single')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-bold transition flex items-center gap-1.5 ${
              pageTab === 'single'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <BarChart3 className="w-3.5 h-3.5" /> Single Ticker
          </button>
          <button
            type="button"
            onClick={() => setPageTab('basket')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-bold transition flex items-center gap-1.5 ${
              pageTab === 'basket'
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Briefcase className="w-3.5 h-3.5" /> Basket Backtest
          </button>
        </div>
      </div>

      {/* Shared Strategy & Execution Control Panel */}
      <div className="p-6 rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder shadow-sm space-y-5">
        <form onSubmit={handleFormSubmit} className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4">
          {/* Ticker Symbol (shown for Single mode) */}
          {pageTab === 'single' && (
            <div className="space-y-1.5">
              <label className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Stock Ticker
              </label>
              <div className="flex space-x-2">
                <input
                  type="text"
                  value={inputTicker}
                  onChange={(e) => setInputTicker(e.target.value)}
                  placeholder="AAPL, RELIANCE.NS"
                  className="w-full px-3 py-2 text-sm rounded-lg bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-900 dark:text-white uppercase focus:ring-2 focus:ring-indigo-500 font-bold"
                />
                <button
                  type="submit"
                  className="px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold transition flex items-center"
                >
                  <Play className="w-3.5 h-3.5 fill-current" />
                </button>
              </div>
              <div className="flex flex-wrap gap-1 pt-1">
                {POPULAR_TICKERS.map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => handleApplyTicker(t)}
                    className={`text-[10px] px-2 py-0.5 rounded transition ${
                      ticker === t
                        ? 'bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300 font-bold'
                        : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-200'
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Strategy & Range */}
          <div className="space-y-1.5">
            <label className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Strategy &amp; Range
            </label>
            <div className="grid grid-cols-2 gap-2">
              <select
                value={strategy}
                onChange={(e) => setStrategy(e.target.value)}
                className="px-2.5 py-2 text-xs rounded-lg bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-900 dark:text-white font-medium"
              >
                <option value="signal_score">Signal Score</option>
                <option value="sma_cross">SMA 20/50</option>
              </select>
              <select
                value={range}
                onChange={(e) => setRange(e.target.value)}
                className="px-2.5 py-2 text-xs rounded-lg bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-900 dark:text-white font-medium"
              >
                <option value="6m">6 Months</option>
                <option value="1y">1 Year</option>
                <option value="2y">2 Years</option>
                <option value="3y">3 Years</option>
                <option value="5y">5 Years</option>
              </select>
            </div>
            <p className="text-[10px] text-slate-400">Split- &amp; dividend-adjusted daily bars.</p>
          </div>

          {/* Buy & Sell Thresholds */}
          <div className="space-y-1.5">
            <div className="flex justify-between items-center text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              <span>Entry &ge; {buyThreshold}</span>
              <span>Exit &le; {sellThreshold}</span>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <input
                  type="number"
                  value={buyThreshold}
                  onChange={(e) => setBuyThreshold(Number(e.target.value))}
                  step="5"
                  className="w-full px-2.5 py-2 text-xs rounded-lg bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-emerald-600 dark:text-emerald-400 font-bold"
                />
                <span className="text-[10px] text-slate-400">Buy Score</span>
              </div>
              <div>
                <input
                  type="number"
                  value={sellThreshold}
                  onChange={(e) => setSellThreshold(Number(e.target.value))}
                  step="5"
                  className="w-full px-2.5 py-2 text-xs rounded-lg bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-rose-600 dark:text-rose-400 font-bold"
                />
                <span className="text-[10px] text-slate-400">Sell Score</span>
              </div>
            </div>
          </div>

          {/* Capital & Cost Model */}
          <div className="space-y-1.5">
            <label className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Capital &amp; Costs
            </label>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <input
                  type="number"
                  value={initialCapital}
                  onChange={(e) => setInitialCapital(Number(e.target.value))}
                  step={isIndian ? '10000' : '1000'}
                  className="w-full px-2.5 py-2 text-xs rounded-lg bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-900 dark:text-white font-medium"
                />
                <span className="text-[10px] text-slate-400">Initial ({currSym})</span>
              </div>
              <div>
                <select
                  value={costModel}
                  onChange={(e) => setCostModel(e.target.value as CostModel)}
                  className="w-full px-2 py-2 text-xs rounded-lg bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-900 dark:text-white font-medium"
                >
                  <option value="standard">Standard (0.1%)</option>
                  <option value="india_realistic">India Realistic</option>
                </select>
                <span className="text-[10px] text-slate-400">Cost Model</span>
              </div>
            </div>
          </div>

          {/* Fill Rule (Execution Realism) */}
          <div className="space-y-1.5">
            <label className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Fill Rule
            </label>
            <select
              value={fillRule}
              onChange={(e) => setFillRule(e.target.value as FillRule)}
              className="w-full px-2.5 py-2 text-xs rounded-lg bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-900 dark:text-white font-medium"
            >
              <option value="next_open">Next Trading Day Open (Default)</option>
              <option value="same_close">Legacy Same-Bar Close (Optimistic)</option>
            </select>
            <p className="text-[10px] text-slate-400">
              {fillRule === 'next_open'
                ? 'Day T close signal executes at Day T+1 open.'
                : 'Reproduces pre-Phase-7 same-bar close fills.'}
            </p>
          </div>
        </form>

        {/* Collapsible Risk Exits & Position Sizing Controls */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 pt-2 border-t border-slate-100 dark:border-slate-800">
          {/* Risk Exits Collapsible */}
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden">
            <button
              type="button"
              onClick={() => setOpenRiskExits(!openRiskExits)}
              className="w-full px-3.5 py-2.5 flex items-center justify-between text-xs font-bold bg-slate-50/70 dark:bg-slate-900/50 text-slate-700 dark:text-slate-200"
            >
              <span className="flex items-center gap-1.5">
                {openRiskExits ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                <Shield className="w-3.5 h-3.5 text-rose-500" />
                Risk Exits (Stop-Loss / Take-Profit / Trailing Stop)
              </span>
              <span className="text-[10px] font-mono text-slate-400">
                {anyRiskExitOn ? 'ACTIVE' : 'OFF'}
              </span>
            </button>
            {openRiskExits && (
              <div className="p-3.5 space-y-3 text-xs">
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="block text-[10px] text-slate-400 mb-1">Stop-Loss</label>
                    <select
                      value={stopLossType}
                      onChange={(e) => setStopLossType(e.target.value as RiskExitType)}
                      className="w-full px-2 py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 mb-1"
                    >
                      <option value="none">Off</option>
                      <option value="pct">Percent (%)</option>
                      <option value="atr">ATR Multiple</option>
                    </select>
                    {stopLossType !== 'none' && (
                      <input
                        type="number"
                        min={0.5}
                        step={0.5}
                        value={stopLossVal}
                        onChange={(e) => setStopLossVal(Number(e.target.value))}
                        className="w-full px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono"
                      />
                    )}
                  </div>
                  <div>
                    <label className="block text-[10px] text-slate-400 mb-1">Take-Profit</label>
                    <select
                      value={takeProfitType}
                      onChange={(e) => setTakeProfitType(e.target.value as RiskExitType)}
                      className="w-full px-2 py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 mb-1"
                    >
                      <option value="none">Off</option>
                      <option value="pct">Percent (%)</option>
                      <option value="atr">ATR Multiple</option>
                    </select>
                    {takeProfitType !== 'none' && (
                      <input
                        type="number"
                        min={0.5}
                        step={0.5}
                        value={takeProfitVal}
                        onChange={(e) => setTakeProfitVal(Number(e.target.value))}
                        className="w-full px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono"
                      />
                    )}
                  </div>
                  <div>
                    <label className="block text-[10px] text-slate-400 mb-1">Trailing Stop</label>
                    <select
                      value={trailingStopType}
                      onChange={(e) => setTrailingStopType(e.target.value as RiskExitType)}
                      className="w-full px-2 py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 mb-1"
                    >
                      <option value="none">Off</option>
                      <option value="pct">Percent (%)</option>
                      <option value="atr">ATR Multiple</option>
                    </select>
                    {trailingStopType !== 'none' && (
                      <input
                        type="number"
                        min={0.5}
                        step={0.5}
                        value={trailingStopVal}
                        onChange={(e) => setTrailingStopVal(Number(e.target.value))}
                        className="w-full px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono"
                      />
                    )}
                  </div>
                </div>
                <p className="text-[10px] text-slate-500">
                  <strong>Gap &amp; Same-Bar Assumptions:</strong> If a bar opens beyond your stop, exit fills at the bar Open (worse than the stop). If both stop and target touch inside the same daily bar, the stop is assumed hit first (conservative).
                </p>
              </div>
            )}
          </div>

          {/* Position Sizing Collapsible */}
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden">
            <button
              type="button"
              onClick={() => setOpenSizing(!openSizing)}
              className="w-full px-3.5 py-2.5 flex items-center justify-between text-xs font-bold bg-slate-50/70 dark:bg-slate-900/50 text-slate-700 dark:text-slate-200"
            >
              <span className="flex items-center gap-1.5">
                {openSizing ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                <Sliders className="w-3.5 h-3.5 text-indigo-500" />
                Position Sizing (No Leverage, Whole Shares)
              </span>
              <span className="text-[10px] font-mono text-slate-400 uppercase">{sizingMode}</span>
            </button>
            {openSizing && (
              <div className="p-3.5 space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[10px] text-slate-400 mb-1">Sizing Mode</label>
                    <select
                      value={sizingMode}
                      onChange={(e) => setSizingMode(e.target.value as SizingMode)}
                      className="w-full px-2 py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    >
                      <option value="all_in">All-In (100% Cash)</option>
                      <option value="fixed_fraction">Fixed Fraction of Equity (%)</option>
                      <option value="atr_risk">Volatility-Targeted (ATR Risk %)</option>
                    </select>
                  </div>
                  {sizingMode === 'fixed_fraction' && (
                    <div>
                      <label className="block text-[10px] text-slate-400 mb-1">Allocation % (max 100%)</label>
                      <input
                        type="number"
                        min={5}
                        max={100}
                        value={fixedFractionPct}
                        onChange={(e) => setFixedFractionPct(Number(e.target.value))}
                        className="w-full px-2 py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono"
                      />
                    </div>
                  )}
                  {sizingMode === 'atr_risk' && (
                    <div className="grid grid-cols-2 gap-1.5">
                      <div>
                        <label className="block text-[10px] text-slate-400 mb-1">Risk %</label>
                        <input
                          type="number"
                          min={0.25}
                          max={20}
                          step={0.25}
                          value={riskPerTradePct}
                          onChange={(e) => setRiskPerTradePct(Number(e.target.value))}
                          className="w-full px-2 py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono"
                        />
                      </div>
                      <div>
                        <label className="block text-[10px] text-slate-400 mb-1">ATR Mult</label>
                        <input
                          type="number"
                          min={0.5}
                          max={10}
                          step={0.5}
                          value={atrRiskMultiple}
                          onChange={(e) => setAtrRiskMultiple(Number(e.target.value))}
                          className="w-full px-2 py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono"
                        />
                      </div>
                    </div>
                  )}
                  {sizingMode === 'all_in' && (
                    <label className="flex items-center gap-2 pt-4 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={wholeShares}
                        onChange={(e) => setWholeShares(e.target.checked)}
                      />
                      <span>Whole shares only (min 1)</span>
                    </label>
                  )}
                </div>
                <p className="text-[10px] text-slate-500">
                  Strictly no leverage (never allocates &gt; 100% of cash). Fixed-fraction and ATR risk sizing floor to whole shares (min 1 share).
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Cost Model & Execution Realism Note */}
        <div className="flex items-start space-x-2 text-[11px] p-2.5 rounded-lg bg-slate-50 dark:bg-slate-900/40 border border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
          <Info className="w-3.5 h-3.5 shrink-0 mt-0.5 text-indigo-500" />
          <span>
            {costModel === 'india_realistic'
              ? 'India Realistic Delivery (Nov 2024): ₹0 brokerage, STT 0.1% buy & sell, Stamp 0.015% buy, NSE 0.00297% + SEBI 0.0001% + 18% GST, ₹15.34 DP on sell — applied to every fill including stops/targets.'
              : 'Standard cost model: 0.1% commission/slippage per leg applied to every fill including stops and targets.'}{' '}
            Prices use yfinance split- &amp; dividend-adjusted daily OHLCV (<code>auto_adjust=True</code>).
          </span>
        </div>
      </div>

      {/* BASKET TAB */}
      {pageTab === 'basket' ? (
        <Suspense
          fallback={
            <div className="p-12 text-center text-xs text-slate-400 animate-pulse">
              Loading Basket Backtester…
            </div>
          }
        >
          <BasketBacktestTab baseConfig={requestConfig} />
        </Suspense>
      ) : (
        <>
          {isLoading && (
            <div className="p-16 flex flex-col items-center justify-center space-y-4 rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder">
              <div className="w-10 h-10 border-4 border-indigo-600 border-t-transparent rounded-full animate-spin" />
              <p className="text-sm font-medium text-slate-500">
                Running historical simulation on {ticker} ({range}, {fillRule})…
              </p>
            </div>
          )}

          {isError && (
            <div className="p-6 rounded-2xl bg-red-50 dark:bg-red-950/30 border border-red-200 dark:border-red-900 text-red-700 dark:text-red-400 flex items-center justify-between">
              <div className="flex items-center space-x-3">
                <AlertTriangle className="w-5 h-5 shrink-0" />
                <p className="text-sm font-medium">
                  {(error as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
                    'Failed to execute backtest simulation.'}
                </p>
              </div>
              <button
                onClick={() => refetch()}
                className="px-3 py-1.5 text-xs font-semibold rounded-lg bg-red-600 text-white hover:bg-red-700 transition"
              >
                Retry
              </button>
            </div>
          )}

          {data && summary && !isLoading && (
            <>
              {/* Outcome Banner */}
              <div
                className={`p-5 rounded-2xl border flex items-center justify-between ${
                  isOutperforming
                    ? 'bg-emerald-50 dark:bg-emerald-950/20 border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-300'
                    : 'bg-amber-50 dark:bg-amber-950/20 border-amber-200 dark:border-amber-800 text-amber-800 dark:text-amber-300'
                }`}
              >
                <div className="flex items-center space-x-3">
                  <span className="p-2 rounded-xl bg-white dark:bg-slate-900 shadow-sm">
                    {isOutperforming ? (
                      <Award className="w-5 h-5 text-emerald-600" />
                    ) : (
                      <RotateCcw className="w-5 h-5 text-amber-600" />
                    )}
                  </span>
                  <div>
                    <h3 className="text-sm font-bold">
                      {isOutperforming
                        ? `Strategy Outperformed Buy & Hold by ${(summary.strategy_return_pct - summary.buy_and_hold_return_pct).toFixed(2)}%`
                        : `Buy & Hold Outperformed Strategy by ${(summary.buy_and_hold_return_pct - summary.strategy_return_pct).toFixed(2)}%`}
                    </h3>
                    <p className="text-xs opacity-80">
                      {summary.same_bar_assumption_note ||
                        `Strategy max drawdown ${summary.strategy_max_drawdown_pct.toFixed(1)}% vs ${summary.buy_and_hold_max_drawdown_pct.toFixed(1)}% B&H.`}
                    </p>
                  </div>
                </div>

                <div className="text-right hidden sm:block">
                  <span className="text-xs font-semibold block uppercase tracking-wider text-slate-400">
                    Total Trades
                  </span>
                  <span className="text-lg font-bold">{summary.total_trades}</span>
                </div>
              </div>

              {/* Performance Summary Cards Grid */}
              <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
                <div className="p-4 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
                  <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">Final Value</span>
                  <div className="mt-1">
                    <span className="text-base font-extrabold text-slate-900 dark:text-white">
                      {currSym}{summary.final_strategy_value.toLocaleString()}
                    </span>
                  </div>
                  <span className="text-[10px] text-slate-400 block mt-0.5">
                    B&amp;H: {currSym}{summary.final_buy_and_hold_value.toLocaleString()}
                  </span>
                </div>

                <div className="p-4 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
                  <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">Net Return</span>
                  <div className="mt-1 flex items-center space-x-1">
                    {summary.strategy_return_pct >= 0 ? (
                      <ArrowUpRight className="w-4 h-4 text-emerald-500" />
                    ) : (
                      <ArrowDownRight className="w-4 h-4 text-rose-500" />
                    )}
                    <span className={`text-base font-extrabold ${summary.strategy_return_pct >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                      {summary.strategy_return_pct >= 0 ? '+' : ''}{summary.strategy_return_pct.toFixed(2)}%
                    </span>
                  </div>
                  <span className="text-[10px] text-slate-400 block mt-0.5">
                    Gross: {summary.gross_strategy_return_pct?.toFixed(2) ?? summary.strategy_return_pct.toFixed(2)}% &middot; B&amp;H: {summary.buy_and_hold_return_pct.toFixed(1)}%
                  </span>
                </div>

                <div className="p-4 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
                  <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">Max Drawdown</span>
                  <div className="mt-1">
                    <span className="text-base font-extrabold text-rose-500">
                      {summary.strategy_max_drawdown_pct.toFixed(1)}%
                    </span>
                  </div>
                  <span className="text-[10px] text-slate-400 block mt-0.5">
                    B&amp;H: {summary.buy_and_hold_max_drawdown_pct.toFixed(1)}%
                  </span>
                </div>

                <div className="p-4 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
                  <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                    Sharpe (Rf={summary.risk_free_rate_used ?? (isIndian ? 6.75 : 4.5)}%)
                  </span>
                  <div className="mt-1">
                    <span className="text-base font-extrabold text-indigo-500">
                      {summary.strategy_sharpe_ratio.toFixed(2)}
                    </span>
                  </div>
                  <span className="text-[10px] text-slate-400 block mt-0.5">
                    B&amp;H: {summary.buy_and_hold_sharpe_ratio.toFixed(2)}
                  </span>
                </div>

                <div className="p-4 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
                  <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                    {summary.benchmark_name || 'Market Bench'}
                  </span>
                  <div className="mt-1">
                    <span className="text-base font-extrabold text-purple-600 dark:text-purple-400">
                      {summary.benchmark_return_pct != null
                        ? `${summary.benchmark_return_pct >= 0 ? '+' : ''}${summary.benchmark_return_pct.toFixed(1)}%`
                        : '---'}
                    </span>
                  </div>
                  <span className="text-[10px] text-slate-400 block mt-0.5">
                    Sharpe: {summary.benchmark_sharpe_ratio != null ? summary.benchmark_sharpe_ratio.toFixed(2) : '---'}
                  </span>
                </div>

                <div className="p-4 rounded-xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder shadow-sm">
                  <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">Win Rate &amp; PF</span>
                  <div className="mt-1">
                    <span className="text-base font-extrabold text-slate-900 dark:text-white">
                      {summary.win_rate_pct.toFixed(0)}%{' '}
                      <span className="text-xs font-normal text-slate-400">({summary.profit_factor.toFixed(2)} PF)</span>
                    </span>
                  </div>
                  <span className="text-[10px] text-slate-400 block mt-0.5">
                    {summary.total_trades} Trades &middot; Fees {currSym}{summary.total_commissions_paid?.toFixed(0) || '0'}
                  </span>
                </div>
              </div>

              {/* Equity Curve Chart */}
              <div className="p-6 rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder shadow-sm space-y-4">
                <div>
                  <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                    Historical Equity Curve ({currSym})
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Compounded trajectory vs Buy &amp; Hold and {summary.benchmark_name || 'Market Benchmark'} ({summary.fill_rule} fills).
                  </p>
                </div>

                <div className="h-80 w-full pt-2">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={data.equity_curve} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                      <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#94a3b8' }} tickFormatter={(val) => (val ? val.slice(5) : '')} />
                      <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} domain={['auto', 'auto']} tickFormatter={(val) => `${currSym}${Math.round(val)}`} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: 'rgba(15, 23, 42, 0.95)',
                          borderColor: '#334155',
                          borderRadius: '8px',
                          color: '#fff',
                          fontSize: '12px',
                        }}
                        formatter={(value, name) => [
                          `${currSym}${Number(value).toLocaleString()}`,
                          name === 'strategy_equity'
                            ? 'Strategy Equity'
                            : name === 'buy_and_hold_equity'
                            ? 'Buy & Hold'
                            : summary.benchmark_name || 'Index Benchmark',
                        ]}
                      />
                      <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '10px' }} />
                      <Line type="monotone" dataKey="strategy_equity" name="Signal Strategy" stroke="#10b981" strokeWidth={2.5} dot={false} isAnimationActive={false} />
                      <Line type="monotone" dataKey="buy_and_hold_equity" name="Buy & Hold" stroke="#f59e0b" strokeWidth={2} strokeDasharray="4 4" dot={false} isAnimationActive={false} />
                      {data.equity_curve.some((pt) => pt.benchmark_equity != null) && (
                        <Line type="monotone" dataKey="benchmark_equity" name={summary.benchmark_name || 'Benchmark'} stroke="#8b5cf6" strokeWidth={1.8} strokeDasharray="2 2" dot={false} isAnimationActive={false} />
                      )}
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Lazy-Loaded Reports (Underwater Drawdown, Monthly Table, Extended Trade Stats) */}
              <Suspense fallback={<div className="p-8 text-center text-xs text-slate-400 animate-pulse">Loading reports &amp; drawdown…</div>}>
                <BacktestReportsSection data={data} currSym={currSym} />
              </Suspense>

              {/* Lazy-Loaded Collapsible Walk-Forward, Sweep Heatmap & Monte Carlo */}
              <Suspense fallback={null}>
                <BacktestAnalyticsPanels baseConfig={requestConfig} currSym={currSym} />
              </Suspense>

              {/* Trade Execution Log */}
              <div className="p-6 rounded-2xl bg-white dark:bg-fintech-card border border-slate-200 dark:border-fintech-cardBorder shadow-sm space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                      Completed Trades Log ({data.trades.length})
                    </h2>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      Individual round-trip fills with signal date, fill date, gap indicator, and exit reason.
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        downloadBacktestExport(
                          ticker,
                          data.trades as unknown as Array<Record<string, unknown>>,
                          (data.monthly_returns || []) as unknown as Array<Record<string, unknown>>,
                          'csv'
                        )
                      }
                      className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold hover:bg-slate-50 dark:hover:bg-slate-800 transition"
                    >
                      CSV
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        downloadBacktestExport(
                          ticker,
                          data.trades as unknown as Array<Record<string, unknown>>,
                          (data.monthly_returns || []) as unknown as Array<Record<string, unknown>>,
                          'xlsx'
                        )
                      }
                      className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold hover:bg-slate-50 dark:hover:bg-slate-800 transition"
                    >
                      Excel
                    </button>
                  </div>
                </div>

                {data.trades.length === 0 ? (
                  <div className="p-8 text-center text-xs text-slate-500">
                    No trades were triggered during this period with the current parameters.
                  </div>
                ) : (
                  <div className="overflow-x-auto max-h-96 overflow-y-auto">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="sticky top-0 bg-slate-50 dark:bg-fintech-card z-10">
                        <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-400 uppercase tracking-wider">
                          <th className="py-2.5 px-3">#</th>
                          <th className="py-2.5 px-3">Signal &rarr; Entry</th>
                          <th className="py-2.5 px-3">Exit Date</th>
                          <th className="py-2.5 px-3 text-right">Entry</th>
                          <th className="py-2.5 px-3 text-right">Exit</th>
                          <th className="py-2.5 px-3 text-right">Shares</th>
                          <th className="py-2.5 px-3 text-right">PnL ({currSym})</th>
                          <th className="py-2.5 px-3 text-right">Return %</th>
                          <th className="py-2.5 px-3 text-right">Hold</th>
                          <th className="py-2.5 px-3 text-right">Exit Reason</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60 font-medium">
                        {data.trades.map((t) => {
                          const pnlInfo = formatPnL(t.pnl, undefined, ticker);
                          return (
                            <tr key={t.trade_num} className="hover:bg-slate-50 dark:hover:bg-slate-800/30 transition">
                              <td className="py-2.5 px-3 text-slate-400 font-bold">{t.trade_num}</td>
                              <td className="py-2.5 px-3 text-slate-700 dark:text-slate-300 font-mono">
                                {t.signal_date && t.signal_date !== t.entry_date ? `${t.signal_date} → ${t.entry_date}` : t.entry_date}
                              </td>
                              <td className="py-2.5 px-3 text-slate-700 dark:text-slate-300 font-mono">{t.exit_date}</td>
                              <td className="py-2.5 px-3 text-right font-mono font-semibold">
                                {currSym}{t.entry_price.toFixed(2)}
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono font-semibold">
                                {currSym}{t.exit_price.toFixed(2)}
                                {t.gap_filled && (
                                  <span className="ml-1 text-[9px] px-1 py-0.5 rounded bg-amber-500/15 text-amber-600 font-sans font-bold">
                                    GAP
                                  </span>
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono text-slate-500">{t.shares.toFixed(2)}</td>
                              <td className={`py-2.5 px-3 text-right font-mono font-bold ${pnlInfo.isPositive ? 'text-emerald-500' : 'text-rose-500'}`}>
                                {pnlInfo.text}
                              </td>
                              <td className={`py-2.5 px-3 text-right font-mono font-bold ${t.return_pct >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                                {t.return_pct >= 0 ? '+' : ''}{t.return_pct.toFixed(2)}%
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono text-slate-500">{t.holding_days}d</td>
                              <td className="py-2.5 px-3 text-right text-[11px] text-slate-400">
                                <span>{t.exit_reason}</span>
                                {t.commission_paid ? (
                                  <span className="block text-[10px] text-slate-400/80">
                                    Fees: {currSym}{t.commission_paid.toFixed(2)}
                                  </span>
                                ) : null}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </>
          )}
        </>
      )}

      {/* Mandatory Simulation & Educational Disclaimer */}
      <div className="p-4 rounded-xl bg-slate-100 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400">
        <strong>Historical Simulation Disclaimer:</strong> Backtests are historical simulations under simplified daily-bar execution assumptions — they are{' '}
        <strong>not predictions and not investment advice</strong>. Past simulated performance does not guarantee future results.
      </div>
    </div>
  );
};
