import React, { useState, useEffect, Suspense } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { getStockInfo, getStockHistory, getStockIndicators, getStockTrend } from '../api/client';
import { StockHeader } from '../components/StockHeader';
import { CandlestickChart } from '../components/CandlestickChart';
import { TechnicalSubCharts } from '../components/TechnicalSubCharts';
import { KeyStatsPanel } from '../components/KeyStatsPanel';
import { TrendAnalysisPanel } from '../components/TrendAnalysisPanel';
import { ForecastPanel } from '../components/ForecastPanel';
import { AIInsightsPanel } from '../components/AIInsightsPanel';
import { NewsSentimentPanel } from '../components/NewsSentimentPanel';
import { RelativeStrengthChart } from '../components/RelativeStrengthChart';
import { PeerSelector } from '../components/PeerSelector';
import { StaleDataBanner } from '../components/StaleDataBanner';
// Heavy tabs & Phase 6 widgets are lazy-loaded to keep StockDetailPage bundle lean
const FundamentalsTab = React.lazy(() =>
  import('../components/FundamentalsTab').then((m) => ({ default: m.FundamentalsTab }))
);
const AdvancedAnalysisPanel = React.lazy(() =>
  import('../components/AdvancedAnalysisPanel').then((m) => ({ default: m.AdvancedAnalysisPanel }))
);
const MarketContextStrip = React.lazy(() =>
  import('../components/MarketContextStrip').then((m) => ({ default: m.MarketContextStrip }))
);
const AskStockPanel = React.lazy(() =>
  import('../components/ai/AskStockPanel').then((m) => ({ default: m.AskStockPanel }))
);
const BullBearPanel = React.lazy(() =>
  import('../components/ai/BullBearPanel').then((m) => ({ default: m.BullBearPanel }))
);
const SentimentTrendChart = React.lazy(() =>
  import('../components/ai/SentimentTrendChart').then((m) => ({ default: m.SentimentTrendChart }))
);
import { getAdvancedIndicators } from '../api/advanced';
import { detectTickerMarket } from '../utils/advancedUtils';
import { checkClientMarketOpen } from '../hooks/useLiveTicker';
import { BarChart3, Cpu, FileText, Newspaper, AlertCircle, RefreshCw, Layers, ArrowRight, HelpCircle, Award, Compass, Bot } from 'lucide-react';

function readCachedJson<T>(key: string): T | undefined {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return undefined;
    return JSON.parse(raw) as T;
  } catch {
    return undefined;
  }
}

function writeCachedJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

export const StockDetailPage: React.FC = () => {
  const { ticker: paramTicker } = useParams<{ ticker: string }>();
  const navigate = useNavigate();
  const ticker = (paramTicker || 'AAPL').toUpperCase();
  const isMarketOpen = checkClientMarketOpen(ticker);

  const [activeTab, setActiveTab] = useState<'overview' | 'technicals' | 'advanced' | 'fundamentals' | 'forecast' | 'insights' | 'ask' | 'news'>('overview');
  const [selectedRange, setSelectedRange] = useState('1y');
  const [selectedPeers, setSelectedPeers] = useState<string[]>([]);
  const [advancedNeeded, setAdvancedNeeded] = useState(false);
  const [vwapAnchorDate, setVwapAnchorDate] = useState('');
  const tickerMarket = detectTickerMarket(ticker);

  // Queries
  const {
    data: info,
    isLoading: isInfoLoading,
    isFetching: isInfoFetching,
    dataUpdatedAt: infoUpdatedAt,
    isError: isInfoError,
    refetch: refetchInfo,
  } = useQuery({
    queryKey: ['stockInfo', ticker],
    queryFn: async () => {
      const res = await getStockInfo(ticker);
      writeCachedJson(`ml_cache_info_${ticker}`, res);
      return res;
    },
    placeholderData: () => readCachedJson(`ml_cache_info_${ticker}`),
    refetchInterval: isMarketOpen ? 15000 : false, // Only poll real-time market quotes when market is open
    staleTime: 30000,
    retry: 1,
  });

  const {
    data: history,
    isLoading: isHistoryLoading,
    isError: isHistoryError,
    refetch: refetchHistory,
  } = useQuery({
    queryKey: ['stockHistory', ticker, selectedRange],
    queryFn: async () => {
      const res = await getStockHistory(ticker, selectedRange);
      writeCachedJson(`ml_cache_hist_${ticker}_${selectedRange}`, res);
      return res;
    },
    placeholderData: () => readCachedJson(`ml_cache_hist_${ticker}_${selectedRange}`),
    staleTime: 120000,
    retry: 1,
  });

  const {
    data: indicators,
    isLoading: isIndicatorsLoading,
    isError: isIndicatorsError,
    refetch: refetchIndicators,
  } = useQuery({
    queryKey: ['stockIndicators', ticker, selectedRange],
    queryFn: async () => {
      const res = await getStockIndicators(ticker, selectedRange);
      writeCachedJson(`ml_cache_ind_${ticker}_${selectedRange}`, res);
      return res;
    },
    placeholderData: () => readCachedJson(`ml_cache_ind_${ticker}_${selectedRange}`),
    staleTime: 120000,
    retry: 1,
  });

  const {
    data: trend,
    isLoading: isTrendLoading,
    isError: isTrendError,
    refetch: refetchTrend,
  } = useQuery({
    queryKey: ['stockTrend', ticker, selectedRange],
    queryFn: () => getStockTrend(ticker, selectedRange),
    staleTime: 120000,
    retry: 1,
  });

  const {
    data: advancedData,
    isLoading: isAdvancedLoading,
  } = useQuery({
    queryKey: ['advancedIndicators', ticker, selectedRange, vwapAnchorDate],
    queryFn: () =>
      getAdvancedIndicators(ticker, selectedRange, {
        anchorDate: vwapAnchorDate || undefined,
      }),
    enabled: advancedNeeded,
    staleTime: 120000,
    retry: 1,
  });

  // Render overview as soon as core data arrives; trend loads non-blockingly for the Technicals tab
  const isLoading = isInfoLoading || isHistoryLoading || isIndicatorsLoading;
  const isError = isInfoError || isHistoryError || isIndicatorsError;

  // Auto-recovery: If a BSE (.BO) ticker fails due to Yahoo Finance missing historical bars,
  // automatically redirect to the active National Stock Exchange (.NS) symbol where complete data is available.
  useEffect(() => {
    if (isError && ticker.endsWith('.BO')) {
      const nseTicker = ticker.replace(/\.BO$/, '.NS');
      console.warn(`BSE ticker ${ticker} encountered incomplete data on financial provider. Redirecting to NSE (${nseTicker})...`);
      navigate(`/stock/${nseTicker}`, { replace: true });
    }
  }, [isError, ticker, navigate]);

  const handleRetryAll = () => {
    refetchInfo();
    refetchHistory();
    refetchIndicators();
    refetchTrend();
  };

  // Alternate ticker suggestion calculation
  const getAlternateTickerSuggestion = () => {
    if (ticker.endsWith('.BO')) {
      return {
        ticker: ticker.replace(/\.BO$/, '.NS'),
        label: 'Switch to NSE Symbol (Full History)',
        description: 'BSE (.BO) tickers often have incomplete historical bars on Yahoo Finance. The National Stock Exchange (NSE) symbol provides full history.',
      };
    }
    if (ticker.endsWith('.NS')) {
      return {
        ticker: ticker.replace(/\.NS$/, '.BO'),
        label: 'Try BSE Symbol (.BO)',
        description: 'Try checking the Bombay Stock Exchange (BSE) symbol.',
      };
    }
    if (!ticker.includes('.') && !ticker.startsWith('^')) {
      return {
        ticker: `${ticker}.NS`,
        label: `Try Indian NSE (${ticker}.NS)`,
        description: 'If this is an Indian stock, it must include the exchange suffix (.NS for NSE).',
      };
    }
    return null;
  };

  const altSuggestion = getAlternateTickerSuggestion();

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      
      {/* Loading Skeleton State */}
      {isLoading && (
        <div className="space-y-6">
          <div className="bg-blue-900/30 border border-blue-500/30 rounded-2xl p-4 flex items-center justify-between text-blue-200 text-sm">
            <div className="flex items-center space-x-3">
              <RefreshCw className="w-5 h-5 animate-spin text-blue-400 shrink-0" />
              <div>
                <span className="font-semibold">Loading live market data for {ticker}...</span>
                <p className="text-xs text-blue-300/80 mt-0.5">
                  Connecting to cloud server. If waking from idle, please allow ~30 seconds.
                </p>
              </div>
            </div>
          </div>
          <div className="space-y-6 animate-pulse">
            <div className="h-40 bg-slate-200 dark:bg-fintech-card rounded-2xl w-full" />
            <div className="h-10 bg-slate-200 dark:bg-fintech-card rounded-xl w-72" />
            <div className="h-[480px] bg-slate-200 dark:bg-fintech-card rounded-2xl w-full" />
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              {[1, 2, 3, 4].map((i) => (
                <div key={i} className="h-32 bg-slate-200 dark:bg-fintech-card rounded-2xl" />
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Error State */}
      {!isLoading && isError && (
        <div className="bg-rose-50 dark:bg-rose-950/20 border border-rose-200 dark:border-rose-900/50 rounded-2xl p-8 text-center my-12 max-w-2xl mx-auto shadow-sm">
          <AlertCircle className="w-12 h-12 text-rose-500 mx-auto mb-4" />
          <h2 className="text-xl font-bold text-rose-900 dark:text-rose-200 mb-2">
            Failed to Load Stock Data for {ticker}
          </h2>
          <p className="text-sm text-rose-600 dark:text-rose-400 max-w-md mx-auto mb-6">
            The symbol might be invalid, or the financial data provider may lack sufficient historical bars for this specific exchange.
          </p>

          {/* Alternate exchange suggestion chip */}
          {altSuggestion && (
            <div className="mb-6 p-4 rounded-xl bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-900/60 text-left">
              <div className="flex items-start space-x-3">
                <HelpCircle className="w-5 h-5 text-blue-600 dark:text-blue-400 shrink-0 mt-0.5" />
                <div className="space-y-2 flex-1">
                  <p className="text-xs text-blue-900 dark:text-blue-200">
                    {altSuggestion.description}
                  </p>
                  <button
                    onClick={() => navigate(`/stock/${altSuggestion.ticker}`)}
                    className="inline-flex items-center space-x-1.5 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold transition shadow-sm"
                  >
                    <span>{altSuggestion.label}</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-center gap-3">
            <button
              onClick={handleRetryAll}
              className="px-5 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold text-sm inline-flex items-center space-x-2 transition shadow-md"
            >
              <RefreshCw className="w-4 h-4" />
              <span>Retry Connection</span>
            </button>
            <button
              onClick={() => navigate('/stock/AAPL')}
              className="px-4 py-2.5 rounded-xl bg-slate-200 hover:bg-slate-300 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 font-semibold text-sm transition"
            >
              Back to AAPL
            </button>
          </div>
        </div>
      )}

      {/* Loaded State */}
      {!isLoading && !isError && info && history && indicators && (
        <>
          <StaleDataBanner
            isStale={Boolean(info.is_stale || history.is_stale || trend?.is_stale)}
            asOf={info.as_of || history.as_of || trend?.as_of}
          />
          {/* Real-time Header */}
          <StockHeader 
            info={info} 
            isFetching={isInfoFetching} 
            onRefresh={() => refetchInfo()} 
            lastUpdated={infoUpdatedAt} 
          />

          {/* Navigation Tabs */}
          <div className="flex items-center space-x-2 border-b border-slate-200 dark:border-fintech-cardBorder mb-6 overflow-x-auto pb-px">
            <button
              onClick={() => setActiveTab('overview')}
              className={`px-4 py-3 text-sm font-bold border-b-2 transition flex items-center space-x-2 whitespace-nowrap ${
                activeTab === 'overview'
                  ? 'border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-300'
              }`}
            >
              <BarChart3 className="w-4 h-4" />
              <span>Overview & Chart</span>
            </button>

            <button
              onClick={() => setActiveTab('technicals')}
              className={`px-4 py-3 text-sm font-bold border-b-2 transition flex items-center space-x-2 whitespace-nowrap ${
                activeTab === 'technicals'
                  ? 'border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-300'
              }`}
            >
              <Layers className="w-4 h-4" />
              <span>Technicals & Signal Score</span>
            </button>

            <button
              onClick={() => setActiveTab('advanced')}
              className={`px-4 py-3 text-sm font-bold border-b-2 transition flex items-center space-x-2 whitespace-nowrap ${
                activeTab === 'advanced'
                  ? 'border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-300'
              }`}
            >
              <Compass className="w-4 h-4" />
              <span>Advanced (MTF &amp; Seasonality)</span>
            </button>

            <button
              onClick={() => setActiveTab('fundamentals')}
              className={`px-4 py-3 text-sm font-bold border-b-2 transition flex items-center space-x-2 whitespace-nowrap ${
                activeTab === 'fundamentals'
                  ? 'border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-300'
              }`}
            >
              <Award className="w-4 h-4" />
              <span>Fundamentals & Valuation</span>
            </button>

            <button
              onClick={() => setActiveTab('forecast')}
              className={`px-4 py-3 text-sm font-bold border-b-2 transition flex items-center space-x-2 whitespace-nowrap ${
                activeTab === 'forecast'
                  ? 'border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-300'
              }`}
            >
              <Cpu className="w-4 h-4" />
              <span>ML Forecasts</span>
            </button>

            <button
              onClick={() => setActiveTab('insights')}
              className={`px-4 py-3 text-sm font-bold border-b-2 transition flex items-center space-x-2 whitespace-nowrap ${
                activeTab === 'insights'
                  ? 'border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-300'
              }`}
            >
              <FileText className="w-4 h-4" />
              <span>AI Insights</span>
            </button>

            <button
              onClick={() => setActiveTab('ask')}
              className={`px-4 py-3 text-sm font-bold border-b-2 transition flex items-center space-x-2 whitespace-nowrap ${
                activeTab === 'ask'
                  ? 'border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-300'
              }`}
            >
              <Bot className="w-4 h-4" />
              <span>Ask AI</span>
            </button>

            <button
              onClick={() => setActiveTab('news')}
              className={`px-4 py-3 text-sm font-bold border-b-2 transition flex items-center space-x-2 whitespace-nowrap ${
                activeTab === 'news'
                  ? 'border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-300'
              }`}
            >
              <Newspaper className="w-4 h-4" />
              <span>News Sentiment</span>
            </button>
          </div>

          {/* Tab 1: Overview View */}
          {activeTab === 'overview' && (
            <div>
              {/* Market Context Strip for this ticker's market (India or US) */}
              <Suspense fallback={null}>
                <MarketContextStrip market={tickerMarket} compact />
              </Suspense>

              {/* Candlestick Main Chart with Additive Phase 6 Overlays */}
              <CandlestickChart
                ticker={ticker}
                bars={history.bars}
                indicatorSeries={indicators.series}
                selectedRange={selectedRange}
                onRangeChange={(r) => {
                  setSelectedRange(r);
                  setVwapAnchorDate('');
                }}
                advancedData={advancedData}
                advancedLoading={isAdvancedLoading}
                anchorDate={vwapAnchorDate}
                onAnchorDateChange={setVwapAnchorDate}
                onAdvancedNeededChange={setAdvancedNeeded}
              />

              {/* Key Stats Cards */}
              <KeyStatsPanel 
                snapshot={indicators.snapshot} 
                currency={info?.currency} 
                ticker={ticker} 
              />

              {/* Technical Sub-Charts: RSI, MACD, Stochastic */}
              <TechnicalSubCharts
                series={indicators.series}
                snapshot={indicators.snapshot}
              />
            </div>
          )}

          {/* Tab 2: Technicals & Signal Score View */}
          {activeTab === 'technicals' && (
            <div>
              {isTrendLoading && (
                <div className="flex items-center justify-center min-h-[30vh] text-slate-400 text-sm animate-pulse">
                  Loading Technicals &amp; Signal Score…
                </div>
              )}
              {!isTrendLoading && isTrendError && (
                <div className="p-6 rounded-xl bg-rose-50 dark:bg-rose-950/20 border border-rose-200 dark:border-rose-900/50 text-center text-sm text-rose-600 dark:text-rose-400">
                  Failed to load trend analysis.{' '}
                  <button onClick={() => refetchTrend()} className="underline font-semibold ml-1">
                    Retry
                  </button>
                </div>
              )}
              {!isTrendLoading && trend && <TrendAnalysisPanel trend={trend} />}
            </div>
          )}

          {/* Tab 2b: Advanced Analysis (Multi-Timeframe, Seasonality, Fib & S/R) */}
          {activeTab === 'advanced' && (
            <Suspense fallback={<div className="flex items-center justify-center min-h-[30vh] text-slate-400 text-sm animate-pulse">Loading Advanced Analysis…</div>}>
              <AdvancedAnalysisPanel ticker={ticker} selectedRange={selectedRange} />
            </Suspense>
          )}

          {/* Tab: Fundamentals & Valuation View */}
          {activeTab === 'fundamentals' && (
            <div className="space-y-6">
              <Suspense fallback={<div className="flex items-center justify-center min-h-[40vh] text-slate-400 text-sm animate-pulse">Loading Fundamentals…</div>}>
                <FundamentalsTab ticker={ticker} />
              </Suspense>

              {/* Relative Strength Chart */}
              <RelativeStrengthChart
                ticker={ticker}
                sector={info?.sector}
              />

              {/* Peer Selector */}
              <PeerSelector
                ticker={ticker}
                sector={info?.sector}
                industry={info?.industry}
                selectedPeers={selectedPeers}
                onPeersChange={setSelectedPeers}
              />
            </div>
          )}

          {/* Tab 3: ML Forecasts View */}
          {activeTab === 'forecast' && (
            <div>
              <ForecastPanel ticker={ticker} recentBars={history.bars} />
            </div>
          )}

          {/* Tab 4: AI Insights & Deterministic Bull vs Bear View */}
          {activeTab === 'insights' && (
            <div className="space-y-6">
              <Suspense fallback={<div className="p-6 text-xs text-slate-400 animate-pulse">Loading Bull vs Bear…</div>}>
                <BullBearPanel ticker={ticker} />
              </Suspense>
              <AIInsightsPanel ticker={ticker} />
            </div>
          )}

          {/* Tab 5: Ask AI (Grounded Chat + Facts Viewer) */}
          {activeTab === 'ask' && (
            <Suspense fallback={<div className="p-6 text-xs text-slate-400 animate-pulse">Loading Ask AI…</div>}>
              <AskStockPanel ticker={ticker} />
            </Suspense>
          )}

          {/* Tab 6: News Sentiment & History Trend View */}
          {activeTab === 'news' && (
            <div className="space-y-6">
              <Suspense fallback={<div className="p-6 text-xs text-slate-400 animate-pulse">Loading Sentiment Trend…</div>}>
                <SentimentTrendChart ticker={ticker} />
              </Suspense>
              <NewsSentimentPanel ticker={ticker} />
            </div>
          )}
        </>
      )}

    </div>
  );
};
