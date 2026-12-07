import React, { useEffect, useRef, useState } from 'react';
import {
  createChart,
  CandlestickSeries,
  LineSeries,
  HistogramSeries,
  ColorType,
  CrosshairMode,
} from 'lightweight-charts';
import type { IChartApi, Time } from 'lightweight-charts';
import type { OHLCVBar, IndicatorTimeSeriesPoint } from '../types';
import type { AdvancedIndicatorsResponse } from '../types/advanced';
import { useTheme } from '../context/ThemeContext';
import { Layers, Sparkles } from 'lucide-react';
import {
  type ChartOverlayPrefs,
  hasAnyAdvancedOverlay,
  INDICATOR_TOOLTIPS,
  loadOverlayPrefs,
  saveOverlayPrefs,
} from '../utils/advancedUtils';

interface CandlestickChartProps {
  ticker?: string;
  bars: OHLCVBar[];
  indicatorSeries?: IndicatorTimeSeriesPoint[];
  selectedRange: string;
  onRangeChange: (range: string) => void;
  advancedData?: AdvancedIndicatorsResponse;
  advancedLoading?: boolean;
  anchorDate?: string;
  onAnchorDateChange?: (date: string) => void;
  onAdvancedNeededChange?: (needed: boolean) => void;
}

export const CandlestickChart: React.FC<CandlestickChartProps> = ({
  ticker,
  bars,
  indicatorSeries = [],
  selectedRange,
  onRangeChange,
  advancedData,
  advancedLoading = false,
  anchorDate = '',
  onAnchorDateChange,
  onAdvancedNeededChange,
}) => {
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const obvContainerRef = useRef<HTMLDivElement>(null);
  const obvChartRef = useRef<IChartApi | null>(null);
  const { theme } = useTheme();

  // Persisted overlay toggle preferences (localStorage wrapped in try/catch)
  const [prefs, setPrefs] = useState<ChartOverlayPrefs>(loadOverlayPrefs);

  const togglePref = (key: keyof ChartOverlayPrefs) => {
    setPrefs((prev) => {
      const next = { ...prev, [key]: !prev[key] };
      saveOverlayPrefs(next);
      return next;
    });
  };

  useEffect(() => {
    onAdvancedNeededChange?.(hasAnyAdvancedOverlay(prefs));
  }, [prefs, onAdvancedNeededChange]);

  // Active hover data
  const [hoverData, setHoverData] = useState<{
    time?: string;
    open?: number;
    high?: number;
    low?: number;
    close?: number;
    volume?: number;
  } | null>(null);

  const ranges = ['1M', '3M', '6M', '1Y', '5Y', 'Max'];
  const currencyPrefix = ticker && (ticker.endsWith('.NS') || ticker.endsWith('.BO')) ? '₹' : '$';

  // Main Candlestick + Overlays Chart
  useEffect(() => {
    if (!chartContainerRef.current || bars.length === 0) return;

    const isDark = theme === 'dark';
    const bgColor = isDark ? '#111827' : '#FFFFFF';
    const textColor = isDark ? '#9CA3AF' : '#6B7280';
    const gridColor = isDark ? '#1F2937' : '#F3F4F6';

    if (chartRef.current) {
      chartRef.current.remove();
      chartRef.current = null;
    }

    const chart = createChart(chartContainerRef.current, {
      width: chartContainerRef.current.clientWidth,
      height: 480,
      layout: {
        background: { type: ColorType.Solid, color: bgColor },
        textColor,
        fontFamily: 'system-ui, -apple-system, sans-serif',
      },
      grid: {
        vertLines: { color: gridColor },
        horzLines: { color: gridColor },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
      },
      rightPriceScale: {
        borderColor: gridColor,
        scaleMargins: {
          top: 0.1,
          bottom: 0.25,
        },
      },
      timeScale: {
        borderColor: gridColor,
        timeVisible: true,
        secondsVisible: false,
      },
    });

    chartRef.current = chart;

    // 1. Candlestick Main Series
    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#10B981',
      downColor: '#EF4444',
      borderVisible: false,
      wickUpColor: '#10B981',
      wickDownColor: '#EF4444',
    });

    const formattedCandles = bars
      .slice()
      .sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime())
      .map((b) => ({
        time: b.date as Time,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      }));

    candleSeries.setData(formattedCandles);

    // 2. Volume Histogram Series
    const volumeSeries = chart.addSeries(HistogramSeries, {
      color: '#3B82F6',
      priceFormat: { type: 'volume' },
      priceScaleId: '',
    });

    volumeSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    });

    const formattedVolume = bars
      .slice()
      .sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime())
      .map((b) => ({
        time: b.date as Time,
        value: b.volume,
        color: b.close >= b.open ? 'rgba(16, 185, 129, 0.35)' : 'rgba(239, 68, 68, 0.35)',
      }));

    volumeSeries.setData(formattedVolume);

    // 3. Existing Moving Average & Bollinger Overlays
    const indSorted = indicatorSeries
      .slice()
      .sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime());

    if (prefs.showSMA20) {
      const s = chart.addSeries(LineSeries, { color: '#06B6D4', lineWidth: 2, title: 'SMA 20' });
      s.setData(indSorted.filter((p) => p.sma_20 != null).map((p) => ({ time: p.date as Time, value: p.sma_20! })));
    }
    if (prefs.showSMA50) {
      const s = chart.addSeries(LineSeries, { color: '#F97316', lineWidth: 2, title: 'SMA 50' });
      s.setData(indSorted.filter((p) => p.sma_50 != null).map((p) => ({ time: p.date as Time, value: p.sma_50! })));
    }
    if (prefs.showSMA200) {
      const s = chart.addSeries(LineSeries, { color: '#A855F7', lineWidth: 2, title: 'SMA 200' });
      s.setData(indSorted.filter((p) => p.sma_200 != null).map((p) => ({ time: p.date as Time, value: p.sma_200! })));
    }
    if (prefs.showEMA20) {
      const s = chart.addSeries(LineSeries, { color: '#14B8A6', lineWidth: 2, title: 'EMA 20' });
      s.setData(indSorted.filter((p) => p.ema_20 != null).map((p) => ({ time: p.date as Time, value: p.ema_20! })));
    }
    if (prefs.showEMA50) {
      const s = chart.addSeries(LineSeries, { color: '#EAB308', lineWidth: 2, title: 'EMA 50' });
      s.setData(indSorted.filter((p) => p.ema_50 != null).map((p) => ({ time: p.date as Time, value: p.ema_50! })));
    }
    if (prefs.showBollinger) {
      const bbU = chart.addSeries(LineSeries, { color: 'rgba(59, 130, 246, 0.7)', lineWidth: 1, lineStyle: 2, title: 'BB Upper' });
      bbU.setData(indSorted.filter((p) => p.bb_upper != null).map((p) => ({ time: p.date as Time, value: p.bb_upper! })));
      const bbL = chart.addSeries(LineSeries, { color: 'rgba(59, 130, 246, 0.7)', lineWidth: 1, lineStyle: 2, title: 'BB Lower' });
      bbL.setData(indSorted.filter((p) => p.bb_lower != null).map((p) => ({ time: p.date as Time, value: p.bb_lower! })));
    }

    // 4. Phase 6 Additive Advanced Overlays
    if (advancedData) {
      if (prefs.showSupertrend && advancedData.supertrend.series.length > 0) {
        const stSeries = chart.addSeries(LineSeries, {
          color: '#10B981',
          lineWidth: 2,
          title: `Supertrend (${advancedData.supertrend.atr_period}, ${advancedData.supertrend.multiplier})`,
        });
        stSeries.setData(
          advancedData.supertrend.series
            .filter((p) => p.value != null)
            .map((p) => ({
              time: p.time as Time,
              value: p.value!,
              color: p.direction >= 0 ? '#10B981' : '#EF4444',
            }))
        );
      }

      if (prefs.showParabolicSar && advancedData.parabolic_sar.series.length > 0) {
        const sarSeries = chart.addSeries(LineSeries, {
          color: '#EC4899',
          lineVisible: false,
          pointMarkersVisible: true,
          pointMarkersRadius: 2,
          title: 'PSAR',
        });
        sarSeries.setData(
          advancedData.parabolic_sar.series.map((p) => ({
            time: p.time as Time,
            value: p.value,
            color: p.trend >= 0 ? '#10B981' : '#EF4444',
          }))
        );
      }

      if (prefs.showIchimoku && advancedData.ichimoku.series.length > 0) {
        const ichi = advancedData.ichimoku.series;
        const tenkanS = chart.addSeries(LineSeries, { color: '#2563EB', lineWidth: 1, title: 'Tenkan (9)' });
        tenkanS.setData(ichi.filter((p) => p.tenkan_sen != null).map((p) => ({ time: p.time as Time, value: p.tenkan_sen! })));

        const kijunS = chart.addSeries(LineSeries, { color: '#DC2626', lineWidth: 1, title: 'Kijun (26)' });
        kijunS.setData(ichi.filter((p) => p.kijun_sen != null).map((p) => ({ time: p.time as Time, value: p.kijun_sen! })));

        const spanAS = chart.addSeries(LineSeries, { color: 'rgba(16, 185, 129, 0.85)', lineWidth: 1, lineStyle: 2, title: 'Span A (+26)' });
        spanAS.setData(ichi.filter((p) => p.senkou_span_a != null).map((p) => ({ time: p.time as Time, value: p.senkou_span_a! })));

        const spanBS = chart.addSeries(LineSeries, { color: 'rgba(249, 115, 22, 0.85)', lineWidth: 1, lineStyle: 2, title: 'Span B (+26)' });
        spanBS.setData(ichi.filter((p) => p.senkou_span_b != null).map((p) => ({ time: p.time as Time, value: p.senkou_span_b! })));

        const chikouS = chart.addSeries(LineSeries, { color: 'rgba(148, 163, 184, 0.7)', lineWidth: 1, lineStyle: 3, title: 'Chikou (-26)' });
        chikouS.setData(ichi.filter((p) => p.chikou_span != null).map((p) => ({ time: p.time as Time, value: p.chikou_span! })));
      }

      if (prefs.showAnchoredVwap && advancedData.vwap.anchored_vwap.length > 0) {
        const avwapS = chart.addSeries(LineSeries, {
          color: '#F59E0B',
          lineWidth: 2,
          title: `Anchored VWAP (${advancedData.vwap.anchor_date})`,
        });
        avwapS.setData(
          advancedData.vwap.anchored_vwap
            .filter((p) => p.value != null)
            .map((p) => ({ time: p.time as Time, value: p.value! }))
        );
      }

      if (prefs.showRollingVwap20 && advancedData.vwap.rolling_vwap_20.length > 0) {
        const r20S = chart.addSeries(LineSeries, {
          color: '#6366F1',
          lineWidth: 1,
          lineStyle: 2,
          title: 'Rolling 20D VWAP',
        });
        r20S.setData(
          advancedData.vwap.rolling_vwap_20
            .filter((p) => p.value != null)
            .map((p) => ({ time: p.time as Time, value: p.value! }))
        );
      }

      if (prefs.showRollingVwap50 && advancedData.vwap.rolling_vwap_50.length > 0) {
        const r50S = chart.addSeries(LineSeries, {
          color: '#8B5CF6',
          lineWidth: 1,
          lineStyle: 2,
          title: 'Rolling 50D VWAP',
        });
        r50S.setData(
          advancedData.vwap.rolling_vwap_50
            .filter((p) => p.value != null)
            .map((p) => ({ time: p.time as Time, value: p.value! }))
        );
      }

      if (prefs.showFibonacci && advancedData.fibonacci.available) {
        advancedData.fibonacci.levels.forEach((lv) => {
          candleSeries.createPriceLine({
            price: lv.price,
            color: '#D97706',
            lineWidth: 1,
            lineStyle: 2,
            axisLabelVisible: true,
            title: `Fib ${lv.ratio_pct.toFixed(1)}%`,
          });
        });
      }

      if (prefs.showSupportResistance && advancedData.support_resistance.zones.length > 0) {
        advancedData.support_resistance.zones.forEach((z) => {
          candleSeries.createPriceLine({
            price: z.mid_price,
            color: z.kind === 'support' ? '#059669' : '#E11D48',
            lineWidth: 1,
            lineStyle: 1,
            axisLabelVisible: true,
            title: `${z.kind === 'support' ? 'S' : 'R'} (${z.touch_count}t · ${z.last_touch_date})`,
          });
        });
      }
    }

    chart.subscribeCrosshairMove((param) => {
      if (!param.time || !param.seriesData) {
        setHoverData(null);
        return;
      }
      const candleData = param.seriesData.get(candleSeries) as
        | { open: number; high: number; low: number; close: number }
        | undefined;
      const volData = param.seriesData.get(volumeSeries) as { value: number } | undefined;

      if (candleData) {
        setHoverData({
          time: String(param.time),
          open: candleData.open,
          high: candleData.high,
          low: candleData.low,
          close: candleData.close,
          volume: volData ? volData.value : undefined,
        });
      }
    });

    chart.timeScale().fitContent();

    const handleResize = () => {
      if (chartContainerRef.current && chartRef.current) {
        chartRef.current.applyOptions({ width: chartContainerRef.current.clientWidth });
      }
    };
    window.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('resize', handleResize);
      if (chartRef.current) {
        chartRef.current.remove();
        chartRef.current = null;
      }
    };
  }, [bars, indicatorSeries, advancedData, theme, prefs]);

  // Dedicated OBV Sub-Panel when showObv is enabled
  useEffect(() => {
    if (!prefs.showObv || !obvContainerRef.current || !advancedData || advancedData.obv.length === 0) {
      if (obvChartRef.current) {
        obvChartRef.current.remove();
        obvChartRef.current = null;
      }
      return;
    }

    const isDark = theme === 'dark';
    const bgColor = isDark ? '#111827' : '#FFFFFF';
    const textColor = isDark ? '#9CA3AF' : '#6B7280';
    const gridColor = isDark ? '#1F2937' : '#F3F4F6';

    if (obvChartRef.current) {
      obvChartRef.current.remove();
      obvChartRef.current = null;
    }

    const obvChart = createChart(obvContainerRef.current, {
      width: obvContainerRef.current.clientWidth,
      height: 140,
      layout: {
        background: { type: ColorType.Solid, color: bgColor },
        textColor,
        fontFamily: 'system-ui, -apple-system, sans-serif',
      },
      grid: {
        vertLines: { color: gridColor },
        horzLines: { color: gridColor },
      },
      rightPriceScale: { borderColor: gridColor },
      timeScale: { borderColor: gridColor, timeVisible: true, secondsVisible: false },
    });

    obvChartRef.current = obvChart;
    const obvSeries = obvChart.addSeries(LineSeries, {
      color: '#0EA5E9',
      lineWidth: 2,
      priceFormat: { type: 'volume' },
      title: 'OBV',
    });
    obvSeries.setData(advancedData.obv.map((p) => ({ time: p.time as Time, value: p.value })));
    obvChart.timeScale().fitContent();

    const handleResize = () => {
      if (obvContainerRef.current && obvChartRef.current) {
        obvChartRef.current.applyOptions({ width: obvContainerRef.current.clientWidth });
      }
    };
    window.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('resize', handleResize);
      if (obvChartRef.current) {
        obvChartRef.current.remove();
        obvChartRef.current = null;
      }
    };
  }, [prefs.showObv, advancedData, theme]);

  const latestBar = bars.length > 0 ? bars[bars.length - 1] : null;
  const firstBarDate = bars.length > 0 ? bars[0].date : '';
  const lastBarDate = latestBar?.date ?? '';

  const coreButtons: Array<{ key: keyof ChartOverlayPrefs; label: string; dot: string; activeCls: string }> = [
    { key: 'showSMA20', label: 'SMA 20', dot: 'bg-cyan-500', activeCls: 'bg-cyan-500/10 border-cyan-500/40 text-cyan-600 dark:text-cyan-400' },
    { key: 'showSMA50', label: 'SMA 50', dot: 'bg-orange-500', activeCls: 'bg-orange-500/10 border-orange-500/40 text-orange-600 dark:text-orange-400' },
    { key: 'showSMA200', label: 'SMA 200', dot: 'bg-purple-500', activeCls: 'bg-purple-500/10 border-purple-500/40 text-purple-600 dark:text-purple-400' },
    { key: 'showEMA20', label: 'EMA 20', dot: 'bg-teal-500', activeCls: 'bg-teal-500/10 border-teal-500/40 text-teal-600 dark:text-teal-400' },
    { key: 'showEMA50', label: 'EMA 50', dot: 'bg-yellow-500', activeCls: 'bg-yellow-500/10 border-yellow-500/40 text-yellow-600 dark:text-yellow-400' },
    { key: 'showBollinger', label: 'Bollinger', dot: 'bg-blue-500', activeCls: 'bg-blue-500/10 border-blue-500/40 text-blue-600 dark:text-blue-400' },
  ];

  const advancedButtons: Array<{ key: keyof ChartOverlayPrefs; label: string; dot: string; activeCls: string }> = [
    { key: 'showSupertrend', label: 'Supertrend', dot: 'bg-emerald-500', activeCls: 'bg-emerald-500/10 border-emerald-500/40 text-emerald-700 dark:text-emerald-400' },
    { key: 'showParabolicSar', label: 'Parabolic SAR', dot: 'bg-pink-500', activeCls: 'bg-pink-500/10 border-pink-500/40 text-pink-600 dark:text-pink-400' },
    { key: 'showIchimoku', label: 'Ichimoku Cloud', dot: 'bg-indigo-500', activeCls: 'bg-indigo-500/10 border-indigo-500/40 text-indigo-600 dark:text-indigo-400' },
    { key: 'showObv', label: 'OBV Panel', dot: 'bg-sky-500', activeCls: 'bg-sky-500/10 border-sky-500/40 text-sky-600 dark:text-sky-400' },
    { key: 'showAnchoredVwap', label: 'Anchored VWAP', dot: 'bg-amber-500', activeCls: 'bg-amber-500/10 border-amber-500/40 text-amber-700 dark:text-amber-400' },
    { key: 'showRollingVwap20', label: 'Rolling 20D VWAP', dot: 'bg-indigo-400', activeCls: 'bg-indigo-500/10 border-indigo-400/40 text-indigo-600 dark:text-indigo-300' },
    { key: 'showRollingVwap50', label: 'Rolling 50D VWAP', dot: 'bg-violet-500', activeCls: 'bg-violet-500/10 border-violet-500/40 text-violet-600 dark:text-violet-300' },
    { key: 'showFibonacci', label: 'Fibonacci', dot: 'bg-amber-600', activeCls: 'bg-amber-600/10 border-amber-600/40 text-amber-700 dark:text-amber-300' },
    { key: 'showSupportResistance', label: 'S/R Zones (Heuristic)', dot: 'bg-rose-500', activeCls: 'bg-rose-500/10 border-rose-500/40 text-rose-600 dark:text-rose-400' },
  ];

  return (
    <div className="bg-white dark:bg-fintech-card rounded-2xl p-5 border border-slate-200 dark:border-fintech-cardBorder shadow-sm mb-6">
      {/* Top Controls: Range Buttons & Legend */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-100 dark:border-slate-800">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
          <span className="font-semibold text-slate-700 dark:text-slate-300">
            {hoverData?.time || latestBar?.date || ''}
          </span>
          <span className="text-slate-500">
            O: <strong className="text-slate-900 dark:text-white">{currencyPrefix}{(hoverData?.open ?? latestBar?.open ?? 0).toFixed(2)}</strong>
          </span>
          <span className="text-slate-500">
            H: <strong className="text-slate-900 dark:text-white">{currencyPrefix}{(hoverData?.high ?? latestBar?.high ?? 0).toFixed(2)}</strong>
          </span>
          <span className="text-slate-500">
            L: <strong className="text-slate-900 dark:text-white">{currencyPrefix}{(hoverData?.low ?? latestBar?.low ?? 0).toFixed(2)}</strong>
          </span>
          <span className="text-slate-500">
            C: <strong className="text-slate-900 dark:text-white">{currencyPrefix}{(hoverData?.close ?? latestBar?.close ?? 0).toFixed(2)}</strong>
          </span>
          {(hoverData?.volume || latestBar?.volume) && (
            <span className="text-slate-500">
              Vol: <strong className="text-slate-900 dark:text-white">{(hoverData?.volume ?? latestBar?.volume ?? 0).toLocaleString()}</strong>
            </span>
          )}
        </div>

        <div className="flex items-center space-x-1 bg-slate-100 dark:bg-slate-800/80 p-1 rounded-xl">
          {ranges.map((r) => (
            <button
              key={r}
              onClick={() => onRangeChange(r.toLowerCase())}
              className={`px-2.5 py-1 text-xs font-bold rounded-lg transition ${
                selectedRange.toUpperCase() === r.toUpperCase()
                  ? 'bg-blue-600 text-white shadow-sm'
                  : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              {r}
            </button>
          ))}
        </div>
      </div>

      {/* Core Overlays Row */}
      <div className="flex flex-wrap items-center gap-2 pt-3 pb-2 text-xs">
        <span className="flex items-center text-slate-400 font-semibold mr-1">
          <Layers className="w-3.5 h-3.5 mr-1" /> Overlays:
        </span>
        {coreButtons.map((b) => (
          <button
            key={b.key}
            type="button"
            title={INDICATOR_TOOLTIPS[b.key]}
            onClick={() => togglePref(b.key)}
            className={`px-2.5 py-1 rounded-md font-semibold border transition flex items-center space-x-1.5 ${
              prefs[b.key]
                ? b.activeCls
                : 'border-slate-200 dark:border-slate-800 text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-800'
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${b.dot} inline-block`} />
            <span>{b.label}</span>
          </button>
        ))}
      </div>

      {/* Phase 6 Advanced Overlays Row (with beginner tooltips & persisted state) */}
      <div className="flex flex-wrap items-center gap-2 pb-3 text-xs">
        <span className="flex items-center text-slate-400 font-semibold mr-1" title="Additive indicators — hover any toggle for a plain-English explanation">
          <Sparkles className="w-3.5 h-3.5 mr-1" /> Advanced:
        </span>
        {advancedButtons.map((b) => (
          <button
            key={b.key}
            type="button"
            title={INDICATOR_TOOLTIPS[b.key]}
            onClick={() => togglePref(b.key)}
            className={`px-2.5 py-1 rounded-md font-semibold border transition flex items-center space-x-1.5 ${
              prefs[b.key]
                ? b.activeCls
                : 'border-slate-200 dark:border-slate-800 text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-800'
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${b.dot} inline-block`} />
            <span>{b.label}</span>
          </button>
        ))}
        {advancedLoading && <span className="text-[11px] text-slate-400 animate-pulse">Loading overlays…</span>}
      </div>

      {/* Contextual captions for active Anchored VWAP / Fibonacci / Heuristic S&R */}
      {(prefs.showAnchoredVwap || prefs.showRollingVwap20 || prefs.showRollingVwap50 || prefs.showFibonacci || prefs.showSupportResistance) && (
        <div className="mb-3 p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-800 text-[11px] text-slate-600 dark:text-slate-300 space-y-1.5">
          {prefs.showAnchoredVwap && onAnchorDateChange && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-amber-700 dark:text-amber-300">VWAP Anchor Date:</span>
              <input
                type="date"
                value={anchorDate || advancedData?.vwap.anchor_date || firstBarDate}
                min={firstBarDate}
                max={lastBarDate}
                onChange={(e) => onAnchorDateChange(e.target.value)}
                className="px-2 py-0.5 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono text-[11px]"
              />
              {anchorDate && (
                <button
                  type="button"
                  onClick={() => onAnchorDateChange('')}
                  className="text-blue-600 dark:text-blue-400 underline"
                >
                  Reset to range start
                </button>
              )}
              <span className="text-slate-400">
                (Multi-day Anchored/Rolling VWAP — NOT daily-reset intraday VWAP)
              </span>
            </div>
          )}
          {!prefs.showAnchoredVwap && (prefs.showRollingVwap20 || prefs.showRollingVwap50) && (
            <div className="text-slate-500">
              Rolling 20D/50D VWAP uses trailing daily bars (NOT intraday daily-reset VWAP).
            </div>
          )}
          {prefs.showFibonacci && advancedData?.fibonacci.available && (
            <div>
              <strong className="text-amber-700 dark:text-amber-300">Fibonacci ({advancedData.fibonacci.direction}):</strong>{' '}
              Swing Low {currencyPrefix}{advancedData.fibonacci.swing_low_price?.toFixed(2)} ({advancedData.fibonacci.swing_low_date}) &rarr; Swing High {currencyPrefix}{advancedData.fibonacci.swing_high_price?.toFixed(2)} ({advancedData.fibonacci.swing_high_date}) &middot; {advancedData.fibonacci.swing_window_bars}-bar window.
            </div>
          )}
          {prefs.showSupportResistance && advancedData && (
            <div>
              <strong className="text-rose-600 dark:text-rose-400">Heuristic Support/Resistance:</strong>{' '}
              {advancedData.support_resistance.heuristic_note}
            </div>
          )}
        </div>
      )}

      {/* Main Candlestick Chart Viewport */}
      <div ref={chartContainerRef} className="w-full h-[480px] rounded-xl overflow-hidden" />

      {/* Optional OBV Sub-Panel */}
      {prefs.showObv && (
        <div className="mt-3 pt-3 border-t border-slate-100 dark:border-slate-800 space-y-1">
          <div className="flex items-center justify-between text-[11px] text-slate-500">
            <span className="font-bold text-sky-600 dark:text-sky-400">On-Balance Volume (OBV)</span>
            <span>Cumulative volume flow (+ on up closes, &minus; on down closes)</span>
          </div>
          <div ref={obvContainerRef} className="w-full h-[140px] rounded-xl overflow-hidden" />
        </div>
      )}
    </div>
  );
};
