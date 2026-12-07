import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  Download,
  Filter,
  Info,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
} from 'lucide-react';
import {
  getScreenerFields,
  getScreenerPresets,
  getScreenerStatus,
  getScreenerUniverses,
  parseScreenerNL,
  refreshScreener,
  runScreenerQuery,
} from '../api/screener';
import { ProvisionalBadge } from '../components/ProvisionalBadge';
import { downloadScreenerExport } from '../api/exports';
import type {
  FilterOperator,
  ScreenerFieldSpec,
  ScreenerFilter,
  ScreenerNLResponse,
  ScreenerPreset,
  ScreenerStockRow,
  SortDirection,
} from '../types/screener';
import { formatMarketCap, formatPrice } from '../utils/formatters';
import {
  buildScreenerCsv,
  formatFilterSummary,
  validateClientFilter,
} from '../utils/screenerUtils';

const SECTOR_OPTIONS = [
  'Technology',
  'Financial Services',
  'Healthcare',
  'Consumer Cyclical',
  'Consumer Defensive',
  'Energy',
  'Basic Materials',
  'Industrials',
  'Real Estate',
  'Communication Services',
  'Utilities',
];

const OPERATOR_LABELS: Record<FilterOperator, string> = {
  gt: '>',
  lt: '<',
  between: 'between',
  eq: '=',
};

const fmtNum = (val: number | null | undefined, suffix = '', dp = 2): string => {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  return `${val.toFixed(dp)}${suffix}`;
};

export const ScreenerPage: React.FC = () => {
  const [universe, setUniverse] = useState<string>('nifty50');
  const [draftFilters, setDraftFilters] = useState<ScreenerFilter[]>([]);
  const [appliedFilters, setAppliedFilters] = useState<ScreenerFilter[]>([]);
  const [activePresetId, setActivePresetId] = useState<string | null>(null);
  const [sortBy, setSortBy] = useState<string>('fundamental_score');
  const [sortDir, setSortDir] = useState<SortDirection>('desc');
  const [page, setPage] = useState<number>(1);
  const [pageSize] = useState<number>(25);
  const [filterError, setFilterError] = useState<string | null>(null);

  // Natural-language query state
  const [nlQuery, setNlQuery] = useState<string>('');
  const [nlLoading, setNlLoading] = useState<boolean>(false);
  const [nlResult, setNlResult] = useState<ScreenerNLResponse | null>(null);
  const [nlError, setNlError] = useState<string | null>(null);

  // Refresh trigger state
  const [refreshTriggering, setRefreshTriggering] = useState<boolean>(false);
  const [showFailures, setShowFailures] = useState<boolean>(false);

  // Metadata queries
  const { data: universes = [], refetch: refetchUniverses } = useQuery({
    queryKey: ['screenerUniverses'],
    queryFn: getScreenerUniverses,
    staleTime: 60_000,
  });

  const { data: presets = [] } = useQuery({
    queryKey: ['screenerPresets'],
    queryFn: getScreenerPresets,
    staleTime: 1000 * 60 * 60,
  });

  const { data: fields = [] } = useQuery({
    queryKey: ['screenerFields'],
    queryFn: getScreenerFields,
    staleTime: 1000 * 60 * 60,
  });

  const fieldsMap = useMemo<Record<string, ScreenerFieldSpec>>(() => {
    const map: Record<string, ScreenerFieldSpec> = {};
    for (const f of fields) map[f.field] = f;
    return map;
  }, [fields]);

  // Status query (polls every 2s while refresh is running)
  const {
    data: statusData,
    refetch: refetchStatus,
  } = useQuery({
    queryKey: ['screenerStatus', universe],
    queryFn: () => getScreenerStatus(universe),
    refetchInterval: (query) => (query.state.data?.status === 'running' ? 2000 : false),
  });

  // Main snapshot screener query
  const {
    data: screenData,
    isLoading: screenLoading,
    isFetching: screenFetching,
    error: screenError,
    refetch: refetchScreen,
  } = useQuery({
    queryKey: ['screenerResults', universe, appliedFilters, sortBy, sortDir, page, pageSize],
    queryFn: () =>
      runScreenerQuery({
        universe,
        filters: appliedFilters,
        sort_by: sortBy,
        sort_dir: sortDir,
        page,
        page_size: pageSize,
      }),
    retry: 1,
  });

  // Refetch results automatically when a running refresh completes
  const prevStatusRef = React.useRef<string | undefined>(undefined);
  useEffect(() => {
    const cur = statusData?.status;
    if (prevStatusRef.current === 'running' && cur === 'completed') {
      refetchScreen();
      refetchUniverses();
    }
    prevStatusRef.current = cur;
  }, [statusData?.status, refetchScreen, refetchUniverses]);

  // Poll status if screenData indicates auto-refresh kicked off
  useEffect(() => {
    if (screenData?.refresh_in_progress && statusData?.status !== 'running') {
      refetchStatus();
    }
  }, [screenData?.refresh_in_progress, statusData?.status, refetchStatus]);

  const handleUniverseChange = (newUniverse: string) => {
    setUniverse(newUniverse);
    setPage(1);
    setShowFailures(false);
  };

  const handleAddFilterRow = () => {
    const defaultField = fields[0]?.field ?? 'pe_ratio';
    setDraftFilters((prev) => [
      ...prev,
      { field: defaultField, operator: 'lt', value: 25 },
    ]);
    setActivePresetId(null);
    setFilterError(null);
  };

  const handleRemoveFilterRow = (idx: number) => {
    setDraftFilters((prev) => prev.filter((_, i) => i !== idx));
    setActivePresetId(null);
    setFilterError(null);
  };

  const handleUpdateFilter = (idx: number, patch: Partial<ScreenerFilter>) => {
    setDraftFilters((prev) =>
      prev.map((row, i) => {
        if (i !== idx) return row;
        const next: ScreenerFilter = { ...row, ...patch };
        if (patch.field && patch.field !== row.field) {
          const spec = fieldsMap[patch.field];
          const allowedOps = spec?.allowed_operators ?? ['gt', 'lt', 'between', 'eq'];
          next.operator = allowedOps[0];
          if (spec?.type === 'string') {
            next.value = spec.options?.[0] ?? SECTOR_OPTIONS[0];
            next.min_value = undefined;
            next.max_value = undefined;
          } else {
            next.value = 0;
            next.min_value = undefined;
            next.max_value = undefined;
          }
        }
        if (patch.operator && patch.operator !== row.operator) {
          if (patch.operator === 'between') {
            next.value = undefined;
            next.min_value = next.min_value ?? 0;
            next.max_value = next.max_value ?? 25;
          } else {
            next.min_value = undefined;
            next.max_value = undefined;
            const spec = fieldsMap[next.field];
            next.value = spec?.type === 'string' ? (spec.options?.[0] ?? SECTOR_OPTIONS[0]) : 0;
          }
        }
        return next;
      })
    );
    setActivePresetId(null);
    setFilterError(null);
  };

  const handleRunFilters = () => {
    for (const flt of draftFilters) {
      const err = validateClientFilter(flt, fieldsMap);
      if (err) {
        setFilterError(err);
        return;
      }
    }
    setFilterError(null);
    setPage(1);
    setAppliedFilters(draftFilters.map((f) => ({ ...f })));
  };

  const handleClearFilters = () => {
    setDraftFilters([]);
    setAppliedFilters([]);
    setActivePresetId(null);
    setNlResult(null);
    setFilterError(null);
    setPage(1);
  };

  const handleApplyPreset = (preset: ScreenerPreset) => {
    const cloned = preset.filters.map((f) => ({ ...f }));
    setDraftFilters(cloned);
    setAppliedFilters(cloned);
    setActivePresetId(preset.id);
    setFilterError(null);
    setNlResult(null);
    setPage(1);
  };

  const handleParseNL = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nlQuery.trim()) return;
    setNlLoading(true);
    setNlError(null);
    try {
      const resp = await parseScreenerNL(nlQuery.trim());
      setNlResult(resp);
      if (resp.filters.length > 0) {
        // Populate draft filters so user can inspect & edit before clicking Run Screen
        setDraftFilters(resp.filters.map((f) => ({ ...f })));
        setActivePresetId(null);
        setFilterError(null);
      }
    } catch (err: unknown) {
      setNlError(err instanceof Error ? err.message : 'Failed to parse query.');
    } finally {
      setNlLoading(false);
    }
  };

  const handleTriggerRefresh = async () => {
    setRefreshTriggering(true);
    try {
      await refreshScreener(universe);
      await refetchStatus();
    } finally {
      setRefreshTriggering(false);
    }
  };

  const handleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortBy(col);
      setSortDir('desc');
    }
    setPage(1);
  };

  const handleExportCsv = () => {
    if (!screenData?.items.length) return;
    const csv = buildScreenerCsv(screenData.items);
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `marketlens-screener-${universe}-p${page}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const renderSortIcon = (col: string) => {
    if (sortBy !== col) return null;
    return sortDir === 'desc' ? (
      <ArrowDown className="w-3 h-3 inline ml-1" />
    ) : (
      <ArrowUp className="w-3 h-3 inline ml-1" />
    );
  };

  const isRefreshing = statusData?.status === 'running';
  const snapshotAsOf = screenData?.snapshot_updated_at ?? statusData?.snapshot_updated_at ?? null;
  const activeUniverseMeta = universes.find((u) => u.id === universe);
  const universeAsOf = screenData?.as_of ?? activeUniverseMeta?.as_of ?? null;
  const universeConstituentNote = screenData?.constituent_note ?? activeUniverseMeta?.constituent_note ?? null;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
      {/* Header + Universe Picker + Refresh */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <Filter className="w-6 h-6 text-blue-600 dark:text-blue-400" />
            Stock Screener
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-0.5">
            Filter verified Indian &amp; US equity universes against a cached technical + fundamental snapshot.
          </p>
          {universeAsOf && (
            <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1" title={universeConstituentNote ?? undefined}>
              <span className="font-semibold text-slate-700 dark:text-slate-300">
                {activeUniverseMeta?.name ?? screenData?.universe_name ?? universe}
              </span>{' '}
              &bull; Constituents as of <span className="font-mono">{universeAsOf}</span>
              {universeConstituentNote ? ` (${universeConstituentNote})` : ''}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select stock universe"
            value={universe}
            onChange={(e) => handleUniverseChange(e.target.value)}
            className="px-3 py-2 text-sm font-medium rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
          >
            {universes.length > 0 ? (
              universes.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} — {u.market === 'IN' ? 'India' : 'US'}
                </option>
              ))
            ) : (
              <>
                <option value="nifty50">NIFTY 50 (50)</option>
                <option value="nifty_next50">NIFTY Next 50 (50)</option>
                <option value="india_mid_small">India Curated Mid &amp; Small Cap (50)</option>
                <option value="us_largecap">US Top Large Caps (90)</option>
              </>
            )}
          </select>

          <button
            type="button"
            onClick={handleTriggerRefresh}
            disabled={isRefreshing || refreshTriggering}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-semibold rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white transition"
          >
            <RefreshCw className={`w-4 h-4 ${isRefreshing ? 'animate-spin' : ''}`} />
            {isRefreshing ? 'Refreshing…' : 'Refresh Snapshot'}
          </button>

          <button
            type="button"
            onClick={handleExportCsv}
            disabled={!screenData?.items.length}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-semibold rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-40 text-slate-700 dark:text-slate-200 transition"
          >
            <Download className="w-4 h-4" />
            CSV
          </button>

          <button
            type="button"
            onClick={() =>
              downloadScreenerExport(
                {
                  universe,
                  filters: appliedFilters,
                  sort_by: sortBy,
                  sort_dir: sortDir,
                  page: 1,
                  page_size: 100,
                },
                'xlsx'
              )
            }
            disabled={!screenData?.items.length}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-semibold rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-40 text-slate-700 dark:text-slate-200 transition"
          >
            <Download className="w-4 h-4" />
            Excel
          </button>
        </div>
      </div>

      {/* Snapshot-as-of Banner + Refresh Progress */}
      <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2 text-slate-600 dark:text-slate-300">
            <Info className="w-4 h-4 text-blue-500 shrink-0" />
            <span>
              <strong>Snapshot as of:</strong>{' '}
              {snapshotAsOf ? new Date(snapshotAsOf).toLocaleString() : 'Not yet built — click Refresh Snapshot'}
            </span>
            {screenData?.snapshot_stale && (
              <span className="px-2 py-0.5 rounded-full bg-amber-100 dark:bg-amber-900/40 text-amber-800 dark:text-amber-300 font-semibold">
                Stale / Refreshing
              </span>
            )}
          </div>
          <div className="text-slate-500 dark:text-slate-400 flex items-center gap-3">
            {statusData && statusData.duration_seconds !== null && statusData.status === 'completed' && (
              <span>Last refresh: {statusData.duration_seconds.toFixed(1)}s</span>
            )}
            {statusData && statusData.failed_tickers > 0 && (
              <button
                type="button"
                onClick={() => setShowFailures((s) => !s)}
                className="text-amber-600 dark:text-amber-400 underline font-medium"
              >
                {statusData.failed_tickers} ticker warning{statusData.failed_tickers > 1 ? 's' : ''}
              </button>
            )}
          </div>
        </div>

        {isRefreshing && statusData && (
          <div className="space-y-1">
            <div className="flex justify-between text-xs text-blue-600 dark:text-blue-400 font-medium">
              <span>
                Computing snapshot ({statusData.processed_tickers}/{statusData.total_tickers} tickers)…
              </span>
              <span>{statusData.progress_pct.toFixed(0)}%</span>
            </div>
            <div className="w-full h-2 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
              <div
                className="h-full bg-blue-600 transition-all duration-300"
                style={{ width: `${Math.min(100, statusData.progress_pct)}%` }}
              />
            </div>
          </div>
        )}

        {showFailures && statusData && statusData.failures.length > 0 && (
          <div className="mt-2 p-2.5 rounded-lg bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800/50 text-xs space-y-1 max-h-40 overflow-y-auto">
            {statusData.failures.map((f, idx) => (
              <div key={`${f.ticker}-${idx}`} className="text-amber-900 dark:text-amber-200">
                <span className="font-mono font-semibold">{f.ticker}:</span> {f.reason}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Natural-Language Filter Bar */}
      <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-800 dark:text-slate-100">
          <Sparkles className="w-4 h-4 text-purple-500" />
          Natural-Language Filter Builder
          <span className="text-[11px] font-normal text-slate-500 dark:text-slate-400">
            (Converts text into whitelisted filter rules only — never stock picks)
          </span>
        </div>

        <form onSubmit={handleParseNL} className="flex flex-col sm:flex-row gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={nlQuery}
              onChange={(e) => setNlQuery(e.target.value)}
              placeholder='Try: "low debt, high ROE, PE under 25" or "oversold quality stocks"'
              className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-purple-500"
            />
          </div>
          <button
            type="submit"
            disabled={nlLoading || !nlQuery.trim()}
            className="px-4 py-2 text-sm font-semibold rounded-lg bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white transition"
          >
            {nlLoading ? 'Parsing…' : 'Parse Filters'}
          </button>
        </form>

        {nlError && (
          <p className="text-xs text-rose-600 dark:text-rose-400">{nlError}</p>
        )}

        {nlResult && (
          <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-800 text-xs space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`px-2 py-0.5 rounded-full font-semibold ${
                  nlResult.parser_mode === 'gemini'
                    ? 'bg-purple-100 dark:bg-purple-900/40 text-purple-700 dark:text-purple-300'
                    : 'bg-amber-100 dark:bg-amber-900/40 text-amber-800 dark:text-amber-300'
                }`}
              >
                {nlResult.parser_mode === 'gemini' ? 'Gemini Parser' : 'Deterministic Fallback Parser'}
              </span>
              <span className="text-slate-600 dark:text-slate-300">{nlResult.parser_note}</span>
            </div>
            {nlResult.rejected_clauses.length > 0 && (
              <div className="text-amber-700 dark:text-amber-300">
                {nlResult.rejected_clauses.join(' ')}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Presets */}
      <div className="space-y-2">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          Transparent Presets
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          {presets.map((preset) => {
            const isActive = activePresetId === preset.id;
            return (
              <button
                key={preset.id}
                type="button"
                onClick={() => handleApplyPreset(preset)}
                className={`text-left p-3 rounded-xl border transition ${
                  isActive
                    ? 'border-blue-500 bg-blue-50/70 dark:bg-blue-950/40'
                    : 'border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card hover:border-blue-400'
                }`}
              >
                <div className="text-xs font-bold text-slate-900 dark:text-white">
                  {preset.name}
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {preset.filters.map((flt, i) => (
                    <span
                      key={i}
                      className="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-mono"
                    >
                      {formatFilterSummary(flt, fieldsMap)}
                    </span>
                  ))}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Interactive Filter Builder */}
      <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm font-semibold text-slate-800 dark:text-slate-100">
            Active Filter Rules ({draftFilters.length})
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleAddFilterRow}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-200"
            >
              <Plus className="w-3.5 h-3.5" /> Add Filter
            </button>
            {draftFilters.length > 0 && (
              <button
                type="button"
                onClick={handleClearFilters}
                className="px-2.5 py-1.5 text-xs font-semibold rounded-lg text-slate-500 hover:text-rose-600"
              >
                Clear All
              </button>
            )}
            <button
              type="button"
              onClick={handleRunFilters}
              className="px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white transition"
            >
              Run Screen
            </button>
          </div>
        </div>

        {draftFilters.length === 0 ? (
          <p className="text-xs text-slate-500 dark:text-slate-400">
            No filters set — showing all stocks in the selected universe snapshot. Add a filter, choose a preset, or parse a natural-language query above.
          </p>
        ) : (
          <div className="space-y-2">
            {draftFilters.map((flt, idx) => {
              const spec = fieldsMap[flt.field];
              const allowedOps = spec?.allowed_operators ?? ['gt', 'lt', 'between', 'eq'];
              return (
                <div
                  key={idx}
                  className="flex flex-wrap items-center gap-2 p-2.5 rounded-lg bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-800"
                >
                  <select
                    aria-label={`Filter ${idx + 1} field`}
                    value={flt.field}
                    onChange={(e) => handleUpdateFilter(idx, { field: e.target.value })}
                    className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100"
                  >
                    {fields.map((f) => (
                      <option key={f.field} value={f.field}>
                        {f.label} {f.unit ? `(${f.unit})` : ''}
                      </option>
                    ))}
                  </select>

                  <select
                    aria-label={`Filter ${idx + 1} operator`}
                    value={flt.operator}
                    onChange={(e) =>
                      handleUpdateFilter(idx, { operator: e.target.value as FilterOperator })
                    }
                    className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100"
                  >
                    {allowedOps.map((op) => (
                      <option key={op} value={op}>
                        {OPERATOR_LABELS[op]}
                      </option>
                    ))}
                  </select>

                  {flt.operator === 'between' ? (
                    <div className="flex items-center gap-1.5">
                      <input
                        type="number"
                        step="any"
                        aria-label={`Filter ${idx + 1} min`}
                        value={flt.min_value ?? ''}
                        onChange={(e) =>
                          handleUpdateFilter(idx, {
                            min_value: e.target.value === '' ? undefined : Number(e.target.value),
                          })
                        }
                        placeholder="Min"
                        className="w-24 px-2 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100"
                      />
                      <span className="text-xs text-slate-400">and</span>
                      <input
                        type="number"
                        step="any"
                        aria-label={`Filter ${idx + 1} max`}
                        value={flt.max_value ?? ''}
                        onChange={(e) =>
                          handleUpdateFilter(idx, {
                            max_value: e.target.value === '' ? undefined : Number(e.target.value),
                          })
                        }
                        placeholder="Max"
                        className="w-24 px-2 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100"
                      />
                    </div>
                  ) : spec?.type === 'string' ? (
                    <select
                      aria-label={`Filter ${idx + 1} value`}
                      value={String(flt.value ?? '')}
                      onChange={(e) => handleUpdateFilter(idx, { value: e.target.value })}
                      className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100"
                    >
                      {(spec.options ?? SECTOR_OPTIONS).map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="number"
                      step="any"
                      aria-label={`Filter ${idx + 1} value`}
                      value={flt.value ?? ''}
                      onChange={(e) =>
                        handleUpdateFilter(idx, {
                          value: e.target.value === '' ? undefined : Number(e.target.value),
                        })
                      }
                      className="w-28 px-2 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100"
                    />
                  )}

                  <button
                    type="button"
                    aria-label={`Remove filter ${idx + 1}`}
                    onClick={() => handleRemoveFilterRow(idx)}
                    className="ml-auto p-1 text-slate-400 hover:text-rose-500"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              );
            })}
          </div>
        )}

        {filterError && (
          <div className="text-xs text-rose-600 dark:text-rose-400 font-medium">{filterError}</div>
        )}
      </div>

      {/* Results Summary + Missing Data Count */}
      {screenData && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 dark:text-slate-300">
          <div>
            Matched <strong>{screenData.total_matched}</strong> of{' '}
            <strong>{screenData.total_scanned}</strong> cached stocks in{' '}
            <strong>{screenData.universe_name}</strong>
            <span className="ml-2 px-2 py-0.5 rounded-full bg-blue-500/10 text-blue-600 dark:text-blue-300 text-[10px] font-semibold">
              Scores basis: {screenData.score_basis === 'completed' ? 'Completed daily bars' : screenData.score_basis}
            </span>
            {screenFetching && <span className="ml-2 text-blue-500 animate-pulse">Updating…</span>}
          </div>
          {screenData.missing_data_excluded_count > 0 && (
            <div className="px-2.5 py-1 rounded-lg bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800/50 text-amber-800 dark:text-amber-200">
              Excluded <strong>{screenData.missing_data_excluded_count}</strong> stock
              {screenData.missing_data_excluded_count > 1 ? 's' : ''} due to missing/N/A data on filtered fields (
              {Object.entries(screenData.missing_by_field)
                .map(([f, cnt]) => `${fieldsMap[f]?.label ?? f}: ${cnt}`)
                .join(', ')}
              )
            </div>
          )}
        </div>
      )}

      {/* Results Table / Loading / Empty / Error States */}
      <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card overflow-hidden">
        {screenLoading ? (
          <div className="p-10 text-center text-sm text-slate-500 animate-pulse">
            Loading cached screener snapshot…
          </div>
        ) : screenError ? (
          <div className="p-8 text-center space-y-2">
            <AlertTriangle className="w-6 h-6 text-rose-500 mx-auto" />
            <p className="text-sm font-medium text-rose-600 dark:text-rose-400">
              Failed to load screener results.
            </p>
            <button
              type="button"
              onClick={() => refetchScreen()}
              className="text-xs text-blue-600 underline"
            >
              Retry
            </button>
          </div>
        ) : !screenData || screenData.total_scanned === 0 ? (
          <div className="p-10 text-center space-y-3">
            <p className="text-sm text-slate-600 dark:text-slate-300 font-medium">
              No snapshot cached yet for this universe.
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {isRefreshing
                ? 'A background snapshot refresh is currently running — results will load automatically when complete.'
                : 'Click "Refresh Snapshot" above to build the cached snapshot.'}
            </p>
          </div>
        ) : screenData.items.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-sm font-medium text-slate-700 dark:text-slate-200">
              No stocks matched all active filters.
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Try relaxing a threshold or clearing filters to inspect the full universe.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-xs divide-y divide-slate-200 dark:divide-slate-800">
              <thead className="bg-slate-50 dark:bg-slate-900/70 text-slate-600 dark:text-slate-300">
                <tr>
                  {[
                    { key: 'ticker', label: 'Ticker' },
                    { key: 'price', label: 'Price' },
                    { key: 'change_pct_1d', label: '1D %' },
                    { key: 'signal_score', label: 'Signal' },
                    { key: 'rsi_14', label: 'RSI(14)' },
                    { key: 'price_vs_sma50_pct', label: 'vs SMA50' },
                    { key: 'price_vs_sma200_pct', label: 'vs SMA200' },
                    { key: 'pct_from_52w_high', label: '52W High' },
                    { key: 'volume_spike_ratio', label: 'Vol Spike' },
                    { key: 'pe_ratio', label: 'P/E' },
                    { key: 'pb_ratio', label: 'P/B' },
                    { key: 'roe', label: 'ROE' },
                    { key: 'debt_to_equity', label: 'D/E' },
                    { key: 'dividend_yield', label: 'Div Yield' },
                    { key: 'revenue_growth', label: 'Rev Gr' },
                    { key: 'fundamental_score', label: 'Fund Score' },
                    { key: 'market_cap', label: 'Mkt Cap' },
                  ].map((col) => (
                    <th
                      key={col.key}
                      onClick={() => handleSort(col.key)}
                      className={`px-3 py-2.5 font-semibold whitespace-nowrap cursor-pointer select-none hover:text-blue-600 dark:hover:text-blue-400 ${
                        col.key === 'ticker'
                          ? 'text-left sticky left-0 bg-slate-50 dark:bg-slate-900 z-10'
                          : 'text-right'
                      }`}
                    >
                      {col.label}
                      {renderSortIcon(col.key)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                {screenData.items.map((row: ScreenerStockRow) => (
                  <tr
                    key={row.ticker}
                    className="hover:bg-slate-50 dark:hover:bg-slate-800/40 transition-colors"
                  >
                    <td className="px-3 py-2.5 sticky left-0 bg-white dark:bg-fintech-card z-10 whitespace-nowrap">
                      <Link
                        to={`/stock/${encodeURIComponent(row.ticker)}`}
                        className="font-bold text-blue-600 dark:text-blue-400 hover:underline block"
                      >
                        {row.ticker}
                      </Link>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400 truncate max-w-[150px] block">
                        {row.company_name}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {row.price !== null ? formatPrice(row.price, row.currency, row.ticker) : 'N/A'}
                    </td>
                    <td
                      className={`px-3 py-2.5 text-right font-mono whitespace-nowrap ${
                        row.change_pct_1d === null
                          ? 'text-slate-400'
                          : row.change_pct_1d >= 0
                          ? 'text-emerald-600 dark:text-emerald-400'
                          : 'text-rose-600 dark:text-rose-400'
                      }`}
                    >
                      {row.change_pct_1d !== null
                        ? `${row.change_pct_1d >= 0 ? '+' : ''}${row.change_pct_1d.toFixed(2)}%`
                        : 'N/A'}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      <span className="inline-flex items-center justify-end gap-1">
                        <span>{fmtNum(row.signal_score, '', 1)}</span>
                        {row.live_signal_score !== null && row.live_signal_score !== undefined && (
                          <span
                            title={`Provisional live intraday Signal Score: ${row.live_signal_score.toFixed(1)}`}
                            className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-400"
                          >
                            Live {row.live_signal_score.toFixed(1)}
                          </span>
                        )}
                        {row.is_provisional && (
                          <ProvisionalBadge isProvisional={row.is_provisional} asOf={row.as_of} compact />
                        )}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {fmtNum(row.rsi_14, '', 1)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {fmtNum(row.price_vs_sma50_pct, '%', 1)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {fmtNum(row.price_vs_sma200_pct, '%', 1)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {fmtNum(row.pct_from_52w_high, '%', 1)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {fmtNum(row.volume_spike_ratio, 'x', 2)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      <span className="inline-flex items-center justify-end gap-1">
                        {fmtNum(row.pe_ratio, 'x', 2)}
                        {row.earnings_quality_warning && (
                          <span
                            title={row.earnings_quality_note || 'Earnings include large non-operating gains, so P/E and ROE may overstate profitability.'}
                            aria-label="Earnings quality notice"
                          >
                            <AlertTriangle className="w-3.5 h-3.5 text-amber-500 inline" />
                          </span>
                        )}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {fmtNum(row.pb_ratio, 'x', 2)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      <span className="inline-flex items-center justify-end gap-1">
                        {fmtNum(row.roe, '%', 1)}
                        {row.earnings_quality_warning && (
                          <span
                            title={row.earnings_quality_note || 'Earnings include large non-operating gains, so P/E and ROE may overstate profitability.'}
                            aria-label="Earnings quality notice"
                          >
                            <AlertTriangle className="w-3.5 h-3.5 text-amber-500 inline" />
                          </span>
                        )}
                      </span>
                    </td>
                    <td
                      className="px-3 py-2.5 text-right font-mono whitespace-nowrap text-slate-600 dark:text-slate-300"
                      title={row.is_financial_sector ? 'Not applicable (financial sector)' : undefined}
                    >
                      {row.is_financial_sector ? 'N/A (Fin)' : fmtNum(row.debt_to_equity, 'x', 2)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {fmtNum(row.dividend_yield, '%', 2)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {fmtNum(row.revenue_growth, '%', 1)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono font-semibold whitespace-nowrap">
                      {row.fundamental_score !== null ? `${row.fundamental_score.toFixed(1)}/100` : 'N/A'}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      {formatMarketCap(row.market_cap, row.currency, row.ticker)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Footer */}
        {screenData && screenData.total_matched > 0 && (
          <div className="px-4 py-3 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between text-xs text-slate-600 dark:text-slate-400">
            <span>
              Page <strong>{screenData.page}</strong> of <strong>{screenData.total_pages}</strong> ({screenData.total_matched} matches)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-40 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <ChevronLeft className="w-3.5 h-3.5" /> Prev
              </button>
              <button
                type="button"
                disabled={page >= screenData.total_pages}
                onClick={() => setPage((p) => Math.min(screenData.total_pages, p + 1))}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-40 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                Next <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Mandatory Educational Disclaimer */}
      <div className="p-3.5 rounded-xl bg-slate-100 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
        <strong>Educational Disclaimer:</strong>{' '}
        {screenData?.disclaimer ??
          'Screener results are computed from a cached historical snapshot sourced via yfinance. Missing fields are excluded from matching filters rather than estimated. EDUCATIONAL AND ANALYTICAL TOOL ONLY — NOT INVESTMENT ADVICE OR A RECOMMENDATION TO BUY OR SELL.'}
      </div>
    </div>
  );
};
