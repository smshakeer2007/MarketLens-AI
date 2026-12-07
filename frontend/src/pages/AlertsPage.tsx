import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  Bell,
  Check,
  CheckCheck,
  Clock,
  Info,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import {
  checkAlertsNow,
  createAlert,
  deleteAlert,
  getAlertEvents,
  getAlerts,
  getAlertsStatus,
  markAlertEventRead,
  markAllAlertEventsRead,
  updateAlert,
} from '../api/alerts';
import { searchStocks } from '../api/client';
import { AccessKeyGate } from '../components/AccessKeyGate';
import { BackupReminderBanner } from '../components/BackupReminderBanner';
import type { AlertResponse, AlertType } from '../types/alerts';
import type { StockSearchItem } from '../types';
import {
  ALERT_TYPE_LABELS,
  describeAlertCondition,
  getAlertEvaluationBasis,
  validateAlertForm,
} from '../utils/alertsUtils';

function defaultParamsForType(alertType: AlertType, prefillPrice?: number): Record<string, unknown> {
  switch (alertType) {
    case 'price_above':
      return { threshold: prefillPrice ? Number((prefillPrice * 1.05).toFixed(2)) : 100 };
    case 'price_below':
      return { threshold: prefillPrice ? Number((prefillPrice * 0.95).toFixed(2)) : 100 };
    case 'signal_score_cross':
      return { threshold: 20, direction: 'up' };
    case 'rsi_cross':
      return { level: 30, direction: 'down' };
    case 'golden_death_cross':
      return { cross_type: 'golden_cross' };
    case 'sma_cross':
      return { sma_period: 50, direction: 'up' };
    case 'week52_high_touch':
    case 'week52_low_touch':
      return { tolerance_pct: 1.0 };
    case 'earnings_dividend_within_days':
      return { event_kind: 'earnings', days: 7 };
  }
}

const AlertsContent: React.FC = () => {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const initialTicker = (searchParams.get('ticker') || '').toUpperCase();
  const initialPriceRaw = searchParams.get('price');
  const initialPrice = initialPriceRaw ? Number(initialPriceRaw) : undefined;

  // Create form state
  const [ticker, setTicker] = useState<string>(initialTicker);
  const [tickerSuggestions, setTickerSuggestions] = useState<StockSearchItem[]>([]);
  const [showSuggestions, setShowSuggestions] = useState<boolean>(false);
  const [alertType, setAlertType] = useState<AlertType>('price_above');
  const [params, setParams] = useState<Record<string, unknown>>(() =>
    defaultParamsForType('price_above', initialPrice && !Number.isNaN(initialPrice) ? initialPrice : undefined)
  );
  const [cooldownMinutes, setCooldownMinutes] = useState<number>(60);
  const [oneShot, setOneShot] = useState<boolean>(true);
  const [note, setNote] = useState<string>('');
  const [formError, setFormError] = useState<string | null>(null);

  // List & Events filters
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [unreadOnly, setUnreadOnly] = useState<boolean>(false);
  const [eventsPage, setEventsPage] = useState<number>(1);
  const [checkNowFeedback, setCheckNowFeedback] = useState<string | null>(null);

  // Sync URL query params if navigated from Stock Detail shortcut
  useEffect(() => {
    if (initialTicker) {
      setTicker(initialTicker);
      if (initialPrice && !Number.isNaN(initialPrice)) {
        setParams(defaultParamsForType(alertType, initialPrice));
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialTicker, initialPriceRaw]);

  // Debounced ticker autocomplete
  useEffect(() => {
    const q = ticker.trim();
    if (q.length < 2 || !showSuggestions) {
      setTickerSuggestions([]);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const res = await searchStocks(q);
        setTickerSuggestions(res.slice(0, 6));
      } catch {
        setTickerSuggestions([]);
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [ticker, showSuggestions]);

  // Queries
  const { data: statusData, isLoading: statusLoading } = useQuery({
    queryKey: ['alertsStatus'],
    queryFn: getAlertsStatus,
    refetchInterval: 30_000,
  });

  const {
    data: alerts = [],
    isLoading: alertsLoading,
    error: alertsError,
  } = useQuery({
    queryKey: ['alertsList', statusFilter],
    queryFn: () => getAlerts(statusFilter === 'all' ? undefined : statusFilter),
  });

  const {
    data: eventsData,
    isLoading: eventsLoading,
  } = useQuery({
    queryKey: ['alertEvents', unreadOnly, eventsPage],
    queryFn: () => getAlertEvents(unreadOnly, eventsPage, 15),
    refetchInterval: 30_000,
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ['alertsList'] });
    queryClient.invalidateQueries({ queryKey: ['alertEvents'] });
    queryClient.invalidateQueries({ queryKey: ['alertsStatus'] });
    queryClient.invalidateQueries({ queryKey: ['navbarUnreadAlerts'] });
  };

  // Mutations
  const createMut = useMutation({
    mutationFn: createAlert,
    onSuccess: () => {
      invalidateAll();
      setNote('');
      setFormError(null);
    },
    onError: (err: unknown) => {
      setFormError(err instanceof Error ? err.message : 'Failed to create alert.');
    },
  });

  const toggleStatusMut = useMutation({
    mutationFn: ({ id, nextStatus }: { id: number; nextStatus: 'active' | 'paused' }) =>
      updateAlert(id, { status: nextStatus }),
    onSuccess: invalidateAll,
  });

  const deleteMut = useMutation({
    mutationFn: deleteAlert,
    onSuccess: invalidateAll,
  });

  const markReadMut = useMutation({
    mutationFn: markAlertEventRead,
    onSuccess: invalidateAll,
  });

  const markAllReadMut = useMutation({
    mutationFn: markAllAlertEventsRead,
    onSuccess: invalidateAll,
  });

  const checkNowMut = useMutation({
    mutationFn: () => checkAlertsNow(true),
    onSuccess: (res) => {
      invalidateAll();
      setCheckNowFeedback(
        `Checked ${res.alerts_checked} active alert(s): ${res.events_created} event(s) triggered` +
          (res.errors.length > 0 ? ` (${res.errors.length} ticker error(s)).` : '.')
      );
    },
    onError: (err: unknown) => {
      setCheckNowFeedback(err instanceof Error ? err.message : 'Manual check failed.');
    },
  });

  const handleTypeChange = (nextType: AlertType) => {
    setAlertType(nextType);
    setParams(
      defaultParamsForType(
        nextType,
        initialPrice && !Number.isNaN(initialPrice) ? initialPrice : undefined
      )
    );
    setFormError(null);
  };

  const handleCreateSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const err = validateAlertForm(ticker, alertType, params, cooldownMinutes);
    if (err) {
      setFormError(err);
      return;
    }
    setFormError(null);
    createMut.mutate({
      ticker: ticker.trim().toUpperCase(),
      alert_type: alertType,
      params,
      cooldown_minutes: cooldownMinutes,
      one_shot: oneShot,
      note: note.trim() || null,
    });
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <Bell className="w-6 h-6 text-blue-600 dark:text-blue-400" />
            Market Alerts &amp; Notifications
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-0.5">
            Single-user in-app notifications with optional Telegram and SMTP email delivery.
          </p>
        </div>

        <button
          type="button"
          onClick={() => checkNowMut.mutate()}
          disabled={checkNowMut.isPending}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 text-sm font-semibold rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white transition self-start sm:self-auto"
        >
          <RefreshCw className={`w-4 h-4 ${checkNowMut.isPending ? 'animate-spin' : ''}`} />
          {checkNowMut.isPending ? 'Checking Alerts…' : 'Check Now'}
        </button>
      </div>

      {/* Scheduler Status + Delivery Channels Banner */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-2 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-semibold text-slate-800 dark:text-slate-100">
              <Clock className="w-4 h-4 text-blue-500" />
              <span>Scheduler Status:</span>
              {statusLoading ? (
                <span className="text-slate-400">Loading…</span>
              ) : statusData?.scheduler_running ? (
                <span className="px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 font-bold">
                  Running (every {statusData.check_interval_minutes}m)
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded-full bg-amber-100 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 font-bold">
                  Stopped / Disabled
                </span>
              )}
            </div>
            <div className="text-slate-500 dark:text-slate-400">
              Active alerts: <strong>{statusData?.active_alerts_count ?? 0}</strong> &bull; Unread events:{' '}
              <strong>{statusData?.unread_events_count ?? 0}</strong>
            </div>
          </div>

          <div className="flex flex-wrap gap-x-5 gap-y-1 text-slate-500 dark:text-slate-400">
            <span>
              Last cycle:{' '}
              <strong>
                {statusData?.last_cycle_at
                  ? new Date(statusData.last_cycle_at).toLocaleString()
                  : 'Not yet run'}
              </strong>
            </span>
            <span>
              Next cycle:{' '}
              <strong>
                {statusData?.next_cycle_at
                  ? new Date(statusData.next_cycle_at).toLocaleString()
                  : '—'}
              </strong>
            </span>
            <span>
              Last checked: <strong>{statusData?.last_cycle_alerts_checked ?? 0}</strong>
            </span>
          </div>

          {checkNowFeedback && (
            <div className="p-2 rounded-lg bg-blue-50 dark:bg-blue-950/40 text-blue-800 dark:text-blue-200 font-medium">
              {checkNowFeedback}
            </div>
          )}
        </div>

        {/* Delivery Settings Area */}
        <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 text-xs space-y-2">
          <div className="font-semibold text-slate-800 dark:text-slate-100">Delivery Channels</div>
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-slate-600 dark:text-slate-300">In-App Notifications</span>
              <span className="px-2 py-0.5 rounded bg-emerald-100 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 font-semibold">
                Enabled
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600 dark:text-slate-300">Telegram Bot</span>
              {statusData?.channels.telegram_configured ? (
                <span className="px-2 py-0.5 rounded bg-emerald-100 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 font-semibold">
                  Configured
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400">
                  Telegram not configured
                </span>
              )}
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-600 dark:text-slate-300">Email (SMTP)</span>
              {statusData?.channels.email_configured ? (
                <span className="px-2 py-0.5 rounded bg-emerald-100 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 font-semibold">
                  Configured
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400">
                  Email not configured
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Honesty Notes Banner */}
      <BackupReminderBanner />
      <div className="p-3.5 rounded-xl bg-amber-50/80 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800/60 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
        <Info className="w-4 h-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
        <div className="space-y-1">
          <p>
            <strong>How alert checks work:</strong> Alerts are evaluated only while the MarketLens AI server is running and during market trading hours (NSE 09:15–15:30 IST; US 09:30–16:00 ET, plus one final check after close). Notifications may be delayed by the configured check interval ({statusData?.check_interval_minutes ?? 15} minutes).
          </p>
          <p className="text-[11px] opacity-90">
            Educational and analytical tool only — not financial advice or a recommendation to buy or sell securities.
          </p>
        </div>
      </div>

      {/* Create Alert Form */}
      <form
        onSubmit={handleCreateSubmit}
        className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-5 space-y-4"
      >
        <div className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
          <Plus className="w-4 h-4 text-blue-500" />
          Create New Alert
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Ticker Input with Autocomplete */}
          <div className="relative">
            <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1">
              Ticker Symbol
            </label>
            <input
              type="text"
              value={ticker}
              onFocus={() => setShowSuggestions(true)}
              onBlur={() => setTimeout(() => setShowSuggestions(false), 180)}
              onChange={(e) => {
                setTicker(e.target.value.toUpperCase());
                setShowSuggestions(true);
              }}
              placeholder="e.g. AAPL, NRBBEARING.NS"
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
            />
            {showSuggestions && tickerSuggestions.length > 0 && (
              <div className="absolute z-20 mt-1 w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-lg overflow-hidden">
                {tickerSuggestions.map((item) => (
                  <button
                    key={item.ticker}
                    type="button"
                    onMouseDown={() => {
                      setTicker(item.ticker);
                      setShowSuggestions(false);
                    }}
                    className="w-full text-left px-3 py-2 text-xs hover:bg-slate-100 dark:hover:bg-slate-800 flex justify-between"
                  >
                    <span className="font-bold text-slate-900 dark:text-white">{item.ticker}</span>
                    <span className="text-slate-500 truncate ml-2">{item.name}</span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Alert Type Picker */}
          <div>
            <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1">
              Alert Type
            </label>
            <select
              aria-label="Alert type"
              value={alertType}
              onChange={(e) => handleTypeChange(e.target.value as AlertType)}
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
            >
              {(Object.keys(ALERT_TYPE_LABELS) as AlertType[]).map((t) => (
                <option key={t} value={t}>
                  {ALERT_TYPE_LABELS[t]}
                </option>
              ))}
            </select>
            <span
              className={`mt-1 inline-block text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                getAlertEvaluationBasis(alertType).isCompletedBars
                  ? 'bg-blue-500/15 text-blue-600 dark:text-blue-300'
                  : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
              }`}
            >
              Basis: {getAlertEvaluationBasis(alertType).label}
            </span>
          </div>

          {/* Type-specific Parameter Controls */}
          <div>
            <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1">
              Trigger Parameters
            </label>

            {(alertType === 'price_above' || alertType === 'price_below') && (
              <input
                type="number"
                step="any"
                aria-label="Price threshold"
                value={String(params.threshold ?? '')}
                onChange={(e) => setParams({ threshold: e.target.value === '' ? '' : Number(e.target.value) })}
                placeholder="Target price"
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
              />
            )}

            {alertType === 'signal_score_cross' && (
              <div className="flex gap-2">
                <select
                  aria-label="Signal cross direction"
                  value={String(params.direction ?? 'up')}
                  onChange={(e) => setParams({ ...params, direction: e.target.value })}
                  className="px-2.5 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                >
                  <option value="up">Crosses Up</option>
                  <option value="down">Crosses Down</option>
                </select>
                <input
                  type="number"
                  step="any"
                  aria-label="Signal threshold"
                  value={String(params.threshold ?? '')}
                  onChange={(e) => setParams({ ...params, threshold: Number(e.target.value) })}
                  placeholder="-100 to 100"
                  className="flex-1 px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                />
              </div>
            )}

            {alertType === 'rsi_cross' && (
              <div className="flex gap-2">
                <select
                  aria-label="RSI cross direction"
                  value={String(params.direction ?? 'down')}
                  onChange={(e) => setParams({ ...params, direction: e.target.value })}
                  className="px-2.5 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                >
                  <option value="down">Crosses Below (Oversold)</option>
                  <option value="up">Crosses Above (Overbought)</option>
                </select>
                <input
                  type="number"
                  step="any"
                  aria-label="RSI level"
                  value={String(params.level ?? '')}
                  onChange={(e) => setParams({ ...params, level: Number(e.target.value) })}
                  placeholder="30 or 70"
                  className="w-24 px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                />
              </div>
            )}

            {alertType === 'golden_death_cross' && (
              <select
                aria-label="Cross type"
                value={String(params.cross_type ?? 'golden_cross')}
                onChange={(e) => setParams({ cross_type: e.target.value })}
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
              >
                <option value="golden_cross">Golden Cross (SMA 50 above SMA 200)</option>
                <option value="death_cross">Death Cross (SMA 50 below SMA 200)</option>
              </select>
            )}

            {alertType === 'sma_cross' && (
              <div className="flex gap-2">
                <select
                  aria-label="SMA period"
                  value={String(params.sma_period ?? 50)}
                  onChange={(e) => setParams({ ...params, sma_period: Number(e.target.value) })}
                  className="px-2.5 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                >
                  <option value={50}>SMA 50</option>
                  <option value={200}>SMA 200</option>
                </select>
                <select
                  aria-label="SMA cross direction"
                  value={String(params.direction ?? 'up')}
                  onChange={(e) => setParams({ ...params, direction: e.target.value })}
                  className="flex-1 px-2.5 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                >
                  <option value="up">Crosses Above</option>
                  <option value="down">Crosses Below</option>
                </select>
              </div>
            )}

            {(alertType === 'week52_high_touch' || alertType === 'week52_low_touch') && (
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  step="0.1"
                  aria-label="Tolerance percent"
                  value={String(params.tolerance_pct ?? 1.0)}
                  onChange={(e) => setParams({ tolerance_pct: Number(e.target.value) })}
                  className="w-28 px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                />
                <span className="text-xs text-slate-500">% tolerance</span>
              </div>
            )}

            {alertType === 'earnings_dividend_within_days' && (
              <div className="space-y-1.5">
                <div className="flex gap-2">
                  <select
                    aria-label="Calendar event kind"
                    value={String(params.event_kind ?? 'earnings')}
                    onChange={(e) => setParams({ ...params, event_kind: e.target.value })}
                    className="px-2.5 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                  >
                    <option value="earnings">Earnings Date</option>
                    <option value="dividend">Ex-Dividend Date</option>
                  </select>
                  <input
                    type="number"
                    min={1}
                    max={60}
                    aria-label="Days window"
                    value={String(params.days ?? 7)}
                    onChange={(e) => setParams({ ...params, days: Number(e.target.value) })}
                    className="w-20 px-2.5 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                  />
                  <span className="text-xs text-slate-500 self-center">days</span>
                </div>
                <p className="text-[10px] text-amber-700 dark:text-amber-300">
                  Depends on yfinance calendar availability (many NSE tickers report Earnings Date as &ldquo;Not available&rdquo;).
                </p>
              </div>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
          <div>
            <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1">
              Cooldown (minutes, for repeating alerts)
            </label>
            <input
              type="number"
              min={0}
              max={10080}
              value={cooldownMinutes}
              onChange={(e) => setCooldownMinutes(Number(e.target.value))}
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1">
              Frequency
            </label>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setOneShot(true)}
                className={`flex-1 py-2 text-xs font-semibold rounded-lg border transition ${
                  oneShot
                    ? 'border-blue-500 bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300'
                    : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-400'
                }`}
              >
                One-shot
              </button>
              <button
                type="button"
                onClick={() => setOneShot(false)}
                className={`flex-1 py-2 text-xs font-semibold rounded-lg border transition ${
                  !oneShot
                    ? 'border-blue-500 bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300'
                    : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-400'
                }`}
              >
                Repeating
              </button>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1">
              Optional Note
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Personal research note"
                className="flex-1 px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
              />
              <button
                type="submit"
                disabled={createMut.isPending}
                className="px-4 py-2 text-sm font-semibold rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white transition whitespace-nowrap"
              >
                {createMut.isPending ? 'Saving…' : 'Create Alert'}
              </button>
            </div>
          </div>
        </div>

        {formError && (
          <div className="text-xs text-rose-600 dark:text-rose-400 font-medium">{formError}</div>
        )}
      </form>

      {/* Two-Column Lower Section: Active Alerts + Event History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Configured Alerts List */}
        <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-900 dark:text-white">
              Configured Alerts ({alerts.length})
            </h2>
            <div className="flex gap-1 text-xs">
              {['all', 'active', 'paused', 'triggered'].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStatusFilter(st)}
                  className={`px-2.5 py-1 rounded-md capitalize font-semibold ${
                    statusFilter === st
                      ? 'bg-blue-600 text-white'
                      : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>
          </div>

          {alertsLoading ? (
            <div className="py-8 text-center text-xs text-slate-400 animate-pulse">Loading alerts…</div>
          ) : alertsError ? (
            <div className="py-6 text-center text-xs text-rose-500">Failed to load alerts.</div>
          ) : alerts.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">
              No alerts configured yet. Create one above to begin monitoring.
            </div>
          ) : (
            <div className="space-y-2.5">
              {alerts.map((a: AlertResponse) => {
                const dataUnavailable = a.last_state?.data_available === false;
                return (
                  <div
                    key={a.id}
                    className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/50 space-y-1.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <Link
                            to={`/stock/${encodeURIComponent(a.ticker)}`}
                            className="font-bold text-sm text-blue-600 dark:text-blue-400 hover:underline"
                          >
                            {a.ticker}
                          </Link>
                          <span
                            className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${
                              a.status === 'active'
                                ? 'bg-emerald-100 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300'
                                : a.status === 'paused'
                                ? 'bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
                                : 'bg-blue-100 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300'
                            }`}
                          >
                            {a.status}
                          </span>
                          <span className="text-[10px] text-slate-400">
                            {a.one_shot ? 'One-shot' : `Repeating (${a.cooldown_minutes}m cooldown)`}
                          </span>
                          <span
                            className={`text-[10px] font-semibold px-1.5 py-0.5 rounded ${
                              getAlertEvaluationBasis(a.alert_type).isCompletedBars
                                ? 'bg-blue-500/15 text-blue-600 dark:text-blue-300'
                                : 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400'
                            }`}
                          >
                            {getAlertEvaluationBasis(a.alert_type).label}
                          </span>
                        </div>
                        <div className="text-xs font-medium text-slate-700 dark:text-slate-200 mt-0.5">
                          {describeAlertCondition(a.alert_type, a.params)}
                        </div>
                        {a.note && (
                          <div className="text-[11px] text-slate-500 dark:text-slate-400 italic">
                            {a.note}
                          </div>
                        )}
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        {a.status === 'active' ? (
                          <button
                            type="button"
                            title="Pause alert"
                            onClick={() => toggleStatusMut.mutate({ id: a.id, nextStatus: 'paused' })}
                            className="p-1.5 rounded-md bg-slate-200/70 dark:bg-slate-800 hover:bg-amber-100 dark:hover:bg-amber-900/40 text-slate-600 dark:text-slate-300"
                          >
                            <Pause className="w-3.5 h-3.5" />
                          </button>
                        ) : (
                          <button
                            type="button"
                            title="Resume / Re-activate alert"
                            onClick={() => toggleStatusMut.mutate({ id: a.id, nextStatus: 'active' })}
                            className="p-1.5 rounded-md bg-slate-200/70 dark:bg-slate-800 hover:bg-emerald-100 dark:hover:bg-emerald-900/40 text-emerald-600 dark:text-emerald-400"
                          >
                            <Play className="w-3.5 h-3.5" />
                          </button>
                        )}
                        <button
                          type="button"
                          title="Delete alert"
                          onClick={() => deleteMut.mutate(a.id)}
                          className="p-1.5 rounded-md bg-slate-200/70 dark:bg-slate-800 hover:bg-rose-100 dark:hover:bg-rose-900/40 text-slate-500 hover:text-rose-600"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    {dataUnavailable && (
                      <div className="flex items-center gap-1 text-[11px] text-amber-700 dark:text-amber-300">
                        <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                        <span>
                          {String(a.last_state?.last_note || 'Not available from current data source')}
                        </span>
                      </div>
                    )}

                    <div className="flex flex-wrap gap-x-4 text-[10px] text-slate-400">
                      <span>
                        Last checked:{' '}
                        {a.last_checked_at ? new Date(a.last_checked_at).toLocaleString() : 'Never'}
                      </span>
                      {a.last_triggered_at && (
                        <span>
                          Last triggered: {new Date(a.last_triggered_at).toLocaleString()}
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Triggered Event History */}
        <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-900 dark:text-white">
              Event History ({eventsData?.total ?? 0})
            </h2>
            <div className="flex items-center gap-2 text-xs">
              <label className="inline-flex items-center gap-1.5 text-slate-600 dark:text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={unreadOnly}
                  onChange={(e) => {
                    setUnreadOnly(e.target.checked);
                    setEventsPage(1);
                  }}
                  className="rounded"
                />
                Unread only
              </label>
              {(eventsData?.unread_count ?? 0) > 0 && (
                <button
                  type="button"
                  onClick={() => markAllReadMut.mutate()}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-100 dark:bg-slate-800 hover:bg-blue-50 dark:hover:bg-blue-950/40 text-blue-600 dark:text-blue-400 font-semibold"
                >
                  <CheckCheck className="w-3.5 h-3.5" /> Mark all read
                </button>
              )}
            </div>
          </div>

          {eventsLoading ? (
            <div className="py-8 text-center text-xs text-slate-400 animate-pulse">
              Loading events…
            </div>
          ) : !eventsData || eventsData.items.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">
              {unreadOnly
                ? 'No unread alert events.'
                : 'No alerts have triggered yet. Click "Check Now" above to run an immediate evaluation.'}
            </div>
          ) : (
            <div className="space-y-2">
              {eventsData.items.map((ev) => (
                <div
                  key={ev.id}
                  className={`p-3 rounded-lg border text-xs space-y-1 ${
                    ev.read
                      ? 'border-slate-200 dark:border-slate-800 bg-slate-50/40 dark:bg-slate-900/30 opacity-80'
                      : 'border-blue-200 dark:border-blue-900/70 bg-blue-50/50 dark:bg-blue-950/20'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <Link
                        to={`/stock/${encodeURIComponent(ev.ticker)}`}
                        className="font-bold text-blue-600 dark:text-blue-400 hover:underline mr-2"
                      >
                        {ev.ticker}
                      </Link>
                      <span className="text-[10px] text-slate-400">
                        {new Date(ev.triggered_at).toLocaleString()}
                      </span>
                    </div>
                    {!ev.read && (
                      <button
                        type="button"
                        onClick={() => markReadMut.mutate(ev.id)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-blue-600 hover:bg-blue-700 text-white text-[10px] font-semibold"
                      >
                        <Check className="w-3 h-3" /> Read
                      </button>
                    )}
                  </div>
                  <p className="text-slate-800 dark:text-slate-200">{ev.message}</p>
                </div>
              ))}

              {eventsData.total_pages > 1 && (
                <div className="pt-2 flex items-center justify-between text-xs text-slate-500">
                  <span>
                    Page {eventsData.page} of {eventsData.total_pages}
                  </span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={eventsPage <= 1}
                      onClick={() => setEventsPage((p) => Math.max(1, p - 1))}
                      className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-40"
                    >
                      Prev
                    </button>
                    <button
                      type="button"
                      disabled={eventsPage >= eventsData.total_pages}
                      onClick={() => setEventsPage((p) => p + 1)}
                      className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export const AlertsPage: React.FC = () => (
  <AccessKeyGate sectionName="Alerts">
    <AlertsContent />
  </AccessKeyGate>
);
