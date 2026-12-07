import React, { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Briefcase,
  ChevronDown,
  ChevronRight,
  Download,
  Info,
  PieChart as PieIcon,
  Plus,
  ShieldAlert,
  Sliders,
  Trash2,
  Upload,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AccessKeyGate } from '../components/AccessKeyGate';
import { BackupReminderBanner } from '../components/BackupReminderBanner';
import { downloadPortfolioExport } from '../api/exports';
import { recordBackupExport } from '../utils/backupReminder';
import { searchStocks } from '../api/client';
import {
  addPortfolioTransaction,
  commitPortfolioCsv,
  deletePortfolioHolding,
  deletePortfolioTransaction,
  exportPortfolioBackup,
  getPortfolioAllocation,
  getPortfolioOptimize,
  getPortfolioRisk,
  getPortfolioSummary,
  importPortfolioBackup,
  previewPortfolioCsv,
} from '../api/portfolio';
import type { StockSearchItem } from '../types';
import type {
  BackupHolding,
  CsvCommitRow,
  CsvPreviewResponse,
  CsvPreviewRow,
  CurrencyCode,
  PortfolioHoldingResponse,
  TxType,
} from '../types/portfolio';
import {
  corrCellColor,
  formatCurrencyAmount,
  switchTickerExchange,
  validateTransactionForm,
} from '../utils/portfolioUtils';

const PIE_COLORS = ['#2563eb', '#10b981', '#8b5cf6', '#f59e0b', '#ef4444', '#06b6d4', '#ec4899', '#84cc16'];

type TabKey = 'overview' | 'risk_allocation' | 'csv_import' | 'optimizer';

const PortfolioContent: React.FC = () => {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const prefillTicker = (searchParams.get('add') || '').toUpperCase();
  const prefillPrice = searchParams.get('price') || '';

  const [activeTab, setActiveTab] = useState<TabKey>('overview');
  const [baseCurrency, setBaseCurrency] = useState<CurrencyCode | ''>('');
  const [expandedHoldings, setExpandedHoldings] = useState<Record<number, boolean>>({});
  const [sortBy, setSortBy] = useState<'ticker' | 'current_value' | 'unrealized_pnl_pct' | 'weight_pct' | 'xirr_pct'>('current_value');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  // Add Transaction Form
  const [txTicker, setTxTicker] = useState<string>(prefillTicker);
  const [suggestions, setSuggestions] = useState<StockSearchItem[]>([]);
  const [showSug, setShowSug] = useState<boolean>(false);
  const [txType, setTxType] = useState<TxType>('buy');
  const [txDate, setTxDate] = useState<string>(() => new Date().toISOString().slice(0, 10));
  const [txQty, setTxQty] = useState<string>('');
  const [txPrice, setTxPrice] = useState<string>(prefillPrice);
  const [txFees, setTxFees] = useState<string>('0');
  const [txNote, setTxNote] = useState<string>('');
  const [txError, setTxError] = useState<string | null>(null);

  // Risk & Allocation controls
  const [riskLookback, setRiskLookback] = useState<'6mo' | '1y' | '3y'>('1y');
  const [analyticsBaseCurrency, setAnalyticsBaseCurrency] = useState<CurrencyCode | ''>('');
  const [stockThreshold, setStockThreshold] = useState<number>(25);
  const [sectorThreshold, setSectorThreshold] = useState<number>(40);

  // Optimizer controls
  const [optLookback, setOptLookback] = useState<'6mo' | '1y' | '3y'>('1y');
  const [optMaxWeight, setOptMaxWeight] = useState<number>(30);

  // CSV Import Wizard state
  const [csvText, setCsvText] = useState<string>('');
  const [csvExchange, setCsvExchange] = useState<'NS' | 'BO' | 'NONE'>('NS');
  const [csvImportDate, setCsvImportDate] = useState<string>(() => new Date().toISOString().slice(0, 10));
  const [csvMapping, setCsvMapping] = useState<Record<string, string | null>>({});
  const [csvPreview, setCsvPreview] = useState<CsvPreviewResponse | null>(null);
  const [editableRows, setEditableRows] = useState<CsvPreviewRow[]>([]);
  const [skipDuplicates, setSkipDuplicates] = useState<boolean>(true);
  const [csvStatusMsg, setCsvStatusMsg] = useState<string | null>(null);
  const [csvError, setCsvError] = useState<string | null>(null);

  // Backup Import/Export state
  const [backupMsg, setBackupMsg] = useState<string | null>(null);
  const [backupMode, setBackupMode] = useState<'merge' | 'replace'>('merge');
  const [pendingReplaceHoldings, setPendingReplaceHoldings] = useState<BackupHolding[] | null>(null);
  const [replaceInFlight, setReplaceInFlight] = useState<boolean>(false);

  useEffect(() => {
    if (prefillTicker) {
      setTxTicker(prefillTicker);
      if (prefillPrice) setTxPrice(prefillPrice);
    }
  }, [prefillTicker, prefillPrice]);

  useEffect(() => {
    if (txTicker.trim().length < 2 || !showSug) {
      setSuggestions([]);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const res = await searchStocks(txTicker.trim());
        setSuggestions(res.slice(0, 6));
      } catch {
        setSuggestions([]);
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [txTicker, showSug]);

  // Queries
  const {
    data: summary,
    isLoading: summaryLoading,
    error: summaryError,
  } = useQuery({
    queryKey: ['portfolioSummary', baseCurrency],
    queryFn: () => getPortfolioSummary(baseCurrency || null),
    retry: false,
  });

  const { data: allocation, isLoading: allocLoading } = useQuery({
    queryKey: ['portfolioAllocation', stockThreshold, sectorThreshold, baseCurrency],
    queryFn: () => getPortfolioAllocation(stockThreshold, sectorThreshold, baseCurrency || null),
    enabled: activeTab === 'risk_allocation' && (summary?.holdings.length ?? 0) > 0,
    retry: false,
  });

  const { data: risk, isLoading: riskLoading } = useQuery({
    queryKey: ['portfolioRisk', riskLookback, analyticsBaseCurrency],
    queryFn: () => getPortfolioRisk(riskLookback, analyticsBaseCurrency || null),
    enabled: activeTab === 'risk_allocation' && (summary?.holdings.length ?? 0) > 0,
    retry: false,
  });

  const {
    data: optData,
    isLoading: optLoading,
    error: optError,
  } = useQuery({
    queryKey: ['portfolioOptimize', optLookback, optMaxWeight, analyticsBaseCurrency],
    queryFn: () => getPortfolioOptimize(optLookback, optMaxWeight / 100, analyticsBaseCurrency || null),
    enabled: activeTab === 'optimizer' && (summary?.holdings.length ?? 0) >= 3,
    retry: false,
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ['portfolioSummary'] });
    queryClient.invalidateQueries({ queryKey: ['portfolioAllocation'] });
    queryClient.invalidateQueries({ queryKey: ['portfolioRisk'] });
    queryClient.invalidateQueries({ queryKey: ['portfolioOptimize'] });
  };

  // Mutations
  const addTxMut = useMutation({
    mutationFn: addPortfolioTransaction,
    onSuccess: () => {
      invalidateAll();
      setTxQty('');
      setTxPrice('');
      setTxFees('0');
      setTxNote('');
      setTxError(null);
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setTxError(detail || (err instanceof Error ? err.message : 'Failed to save transaction.'));
    },
  });

  const delTxMut = useMutation({
    mutationFn: deletePortfolioTransaction,
    onSuccess: invalidateAll,
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setTxError(detail || 'Cannot delete transaction.');
    },
  });

  const delHoldingMut = useMutation({
    mutationFn: deletePortfolioHolding,
    onSuccess: invalidateAll,
  });

  const previewCsvMut = useMutation({
    mutationFn: () =>
      previewPortfolioCsv(
        csvText,
        csvExchange,
        Object.keys(csvMapping).length > 0 ? csvMapping : undefined
      ),
    onSuccess: (res) => {
      setCsvPreview(res);
      setCsvMapping(res.column_mapping);
      setEditableRows(res.rows.map((r) => ({ ...r })));
      setCsvError(null);
      setCsvStatusMsg(null);
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setCsvError(detail || 'CSV preview failed.');
    },
  });

  const commitCsvMut = useMutation({
    mutationFn: () => {
      const validRows: CsvCommitRow[] = editableRows
        .filter((r) => r.is_valid && r.quantity && r.avg_cost && r.ticker)
        .map((r) => ({
          ticker: r.ticker,
          currency: (r.currency === 'USD' ? 'USD' : 'INR') as CurrencyCode,
          quantity: Number(r.quantity),
          avg_cost: Number(r.avg_cost),
          fees: Number(r.fees || 0),
          note: r.note || null,
        }));
      return commitPortfolioCsv(csvImportDate, validRows, skipDuplicates);
    },
    onSuccess: (res) => {
      invalidateAll();
      setCsvStatusMsg(
        `Imported ${res.imported_count} holding row(s) (${res.created_holdings} new holdings, ${res.skipped_duplicates} duplicate(s) skipped). ${res.xirr_warning}`
      );
      setCsvPreview(null);
      setEditableRows([]);
      setCsvText('');
    },
    onError: (err: unknown) => {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setCsvError(detail || 'CSV import commit failed.');
    },
  });

  const handleAddTxSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const err = validateTransactionForm({
      ticker: txTicker,
      tx_type: txType,
      tx_date: txDate,
      quantity: Number(txQty),
      price: Number(txPrice),
      fees: Number(txFees || 0),
    });
    if (err) {
      setTxError(err);
      return;
    }
    setTxError(null);
    addTxMut.mutate({
      ticker: txTicker.trim().toUpperCase(),
      tx_type: txType,
      tx_date: txDate,
      quantity: Number(txQty),
      price: Number(txPrice),
      fees: Number(txFees || 0),
      note: txNote.trim() || null,
    });
  };

  const handleExportBackup = async () => {
    try {
      const payload = await exportPortfolioBackup();
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `marketlens-portfolio-backup-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setBackupMsg(`Exported ${payload.holdings.length} holding(s) to JSON.`);
      recordBackupExport();
    } catch {
      setBackupMsg('Failed to export portfolio backup.');
    }
  };

  const handleImportBackupFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as { holdings?: BackupHolding[] };
      if (!Array.isArray(parsed.holdings)) {
        setBackupMsg('Invalid backup JSON: missing holdings array.');
        return;
      }
      if (backupMode === 'replace') {
        // Require explicit destructive confirmation with counts & backup download option
        setPendingReplaceHoldings(parsed.holdings);
        return;
      }
      const res = await importPortfolioBackup('merge', parsed.holdings, false);
      invalidateAll();
      setBackupMsg(
        `Backup restored (${res.mode}): ${res.holdings_processed} holdings, ${res.transactions_imported} transaction(s) imported, ${res.duplicates_skipped} duplicate(s) skipped.`
      );
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setBackupMsg(detail || 'Failed to import JSON backup.');
    } finally {
      e.target.value = '';
    }
  };

  const handleConfirmReplaceImport = async () => {
    if (!pendingReplaceHoldings) return;
    setReplaceInFlight(true);
    try {
      const res = await importPortfolioBackup('replace', pendingReplaceHoldings, true);
      invalidateAll();
      setPendingReplaceHoldings(null);
      setBackupMsg(
        `Backup restored (replace): ${res.holdings_processed} holdings, ${res.transactions_imported} transaction(s) imported.`
      );
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setBackupMsg(detail || 'Failed to replace portfolio from JSON backup.');
    } finally {
      setReplaceInFlight(false);
    }
  };

  const totalExistingTxCount = useMemo(
    () => (summary?.holdings ?? []).reduce((acc, h) => acc + h.transactions.length, 0),
    [summary]
  );

  const handleCsvFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setCsvText(text);
    setCsvPreview(null);
    setCsvMapping({});
    e.target.value = '';
  };

  const sortedHoldings = useMemo(() => {
    const list = [...(summary?.holdings ?? [])];
    list.sort((a, b) => {
      if (sortBy === 'ticker') {
        return sortDir === 'asc'
          ? a.ticker.localeCompare(b.ticker)
          : b.ticker.localeCompare(a.ticker);
      }
      const av = a[sortBy];
      const bv = b[sortBy];
      if (av === null && bv === null) return 0;
      if (av === null) return 1;
      if (bv === null) return -1;
      return sortDir === 'asc' ? av - bv : bv - av;
    });
    return list;
  }, [summary?.holdings, sortBy, sortDir]);

  const toggleSort = (col: typeof sortBy) => {
    if (sortBy === col) setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
    else {
      setSortBy(col);
      setSortDir('desc');
    }
  };

  const sortIcon = (col: typeof sortBy) =>
    sortBy !== col ? null : sortDir === 'desc' ? (
      <ArrowDown className="w-3 h-3 inline ml-1" />
    ) : (
      <ArrowUp className="w-3 h-3 inline ml-1" />
    );

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
      <BackupReminderBanner />
      {/* Header + Combined Currency Selector + Backup */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <Briefcase className="w-6 h-6 text-blue-600 dark:text-blue-400" />
            Portfolio Tracker
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-0.5">
            FIFO lot accounting, XIRR, multi-currency valuation, risk analytics, CSV import &amp; educational optimizer.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            aria-label="Combined currency view"
            value={baseCurrency}
            onChange={(e) => setBaseCurrency(e.target.value as CurrencyCode | '')}
            className="px-2.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-100 font-medium"
          >
            <option value="">Per-Currency Totals Only</option>
            <option value="INR">Combined View (INR)</option>
            <option value="USD">Combined View (USD)</option>
          </select>

          <button
            type="button"
            onClick={handleExportBackup}
            className="inline-flex items-center gap-1 px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-800 font-semibold text-slate-700 dark:text-slate-200"
          >
            <Download className="w-3.5 h-3.5" /> Export JSON
          </button>

          <button
            type="button"
            onClick={() => downloadPortfolioExport('xlsx', baseCurrency || undefined)}
            className="inline-flex items-center gap-1 px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-800 font-semibold text-slate-700 dark:text-slate-200"
          >
            <Download className="w-3.5 h-3.5" /> Excel
          </button>

          <select
            aria-label="Backup import mode"
            value={backupMode}
            onChange={(e) => setBackupMode(e.target.value as 'merge' | 'replace')}
            className="px-2 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200"
          >
            <option value="merge">Merge</option>
            <option value="replace">Replace</option>
          </select>

          <label className="inline-flex items-center gap-1 px-3 py-2 rounded-lg bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 font-semibold text-slate-700 dark:text-slate-200 cursor-pointer">
            <Upload className="w-3.5 h-3.5" /> Import JSON
            <input type="file" accept=".json,application/json" onChange={handleImportBackupFile} className="hidden" />
          </label>
        </div>
      </div>

      {backupMsg && (
        <div className="p-2.5 rounded-lg bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-800 text-xs text-blue-800 dark:text-blue-200">
          {backupMsg}
        </div>
      )}

      {/* Destructive Replace Confirmation Dialog */}
      {pendingReplaceHoldings && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white dark:bg-fintech-card border border-rose-300 dark:border-rose-800 p-5 shadow-2xl space-y-4">
            <div className="flex items-start gap-3">
              <AlertTriangle className="w-6 h-6 text-rose-600 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                  Confirm Destructive Replace Import
                </h3>
                <p className="text-xs text-slate-600 dark:text-slate-300">
                  Replace mode will permanently delete{' '}
                  <strong>{summary?.holdings.length ?? 0} existing holding(s)</strong> and{' '}
                  <strong>{totalExistingTxCount} transaction(s)</strong> from your portfolio, and replace them with{' '}
                  <strong>{pendingReplaceHoldings.length} holding(s)</strong> from the uploaded JSON file.
                </p>
              </div>
            </div>
            <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-800 flex items-center justify-between gap-2 text-xs">
              <span className="text-slate-600 dark:text-slate-300">Save your current portfolio first:</span>
              <button
                type="button"
                onClick={handleExportBackup}
                className="px-2.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-semibold flex items-center gap-1.5 whitespace-nowrap"
              >
                <Download className="w-3.5 h-3.5" /> Download Backup JSON
              </button>
            </div>
            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={replaceInFlight}
                onClick={() => setPendingReplaceHoldings(null)}
                className="px-3.5 py-2 text-xs font-semibold rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={replaceInFlight}
                onClick={handleConfirmReplaceImport}
                className="px-3.5 py-2 text-xs font-bold rounded-lg bg-rose-600 hover:bg-rose-700 disabled:opacity-50 text-white"
              >
                {replaceInFlight ? 'Replacing…' : 'Confirm Replace & Delete Existing'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex items-center gap-2 border-b border-slate-200 dark:border-fintech-cardBorder overflow-x-auto pb-px">
        {[
          { key: 'overview' as TabKey, label: 'Holdings & Transactions', icon: Briefcase },
          { key: 'risk_allocation' as TabKey, label: 'Allocation & Risk', icon: PieIcon },
          { key: 'csv_import' as TabKey, label: 'Broker CSV Import', icon: Upload },
          { key: 'optimizer' as TabKey, label: 'Optimizer (Educational)', icon: Sliders },
        ].map((t) => {
          const Icon = t.icon;
          return (
            <button
              key={t.key}
              type="button"
              onClick={() => setActiveTab(t.key)}
              className={`px-4 py-2.5 text-xs font-bold border-b-2 transition flex items-center gap-1.5 whitespace-nowrap ${
                activeTab === t.key
                  ? 'border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
              }`}
            >
              <Icon className="w-4 h-4" />
              {t.label}
            </button>
          );
        })}
      </div>

      {/* Loading / Error */}
      {summaryLoading ? (
        <div className="py-12 text-center text-sm text-slate-400 animate-pulse">
          Loading portfolio holdings &amp; live quotes…
        </div>
      ) : summaryError ? (
        <div className="p-6 rounded-xl bg-rose-50 dark:bg-rose-950/30 border border-rose-200 dark:border-rose-900 text-center text-sm text-rose-600 dark:text-rose-400">
          Failed to load portfolio.
        </div>
      ) : (
        <>
          {/* TAB 1: OVERVIEW & HOLDINGS */}
          {activeTab === 'overview' && (
            <div className="space-y-6">
              {/* Per-Currency Summary Cards (Never silently mix INR & USD!) */}
              {summary?.fx_note && (
                <div className="p-3 rounded-lg bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 text-xs text-amber-800 dark:text-amber-200">
                  {summary.fx_note}
                </div>
              )}

              {summary?.combined && (
                <div className="rounded-xl border-2 border-blue-200 dark:border-blue-900 bg-blue-50/40 dark:bg-blue-950/20 p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="font-bold text-blue-800 dark:text-blue-300">
                      Combined View ({summary.combined.currency})
                    </span>
                    <span className="text-slate-500 dark:text-slate-400 font-mono">
                      FX: {summary.combined.fx_pair} = {summary.combined.fx_rate.toFixed(2)} (as of{' '}
                      {new Date(summary.combined.fx_timestamp).toLocaleString()})
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
                    <div>
                      <div className="text-slate-500">Invested</div>
                      <div className="text-sm font-bold">{formatCurrencyAmount(summary.combined.invested_amount, summary.combined.currency)}</div>
                    </div>
                    <div>
                      <div className="text-slate-500">Current Value</div>
                      <div className="text-sm font-bold">{formatCurrencyAmount(summary.combined.current_value, summary.combined.currency)}</div>
                    </div>
                    <div>
                      <div className="text-slate-500">Unrealized P&amp;L</div>
                      <div className={`text-sm font-bold ${(summary.combined.unrealized_pnl ?? 0) >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                        {formatCurrencyAmount(summary.combined.unrealized_pnl, summary.combined.currency)}
                        {summary.combined.unrealized_pnl_pct !== null && ` (${summary.combined.unrealized_pnl_pct >= 0 ? '+' : ''}${summary.combined.unrealized_pnl_pct.toFixed(2)}%)`}
                      </div>
                    </div>
                    <div>
                      <div className="text-slate-500">Realized P&amp;L</div>
                      <div className="text-sm font-bold">{formatCurrencyAmount(summary.combined.realized_pnl, summary.combined.currency)}</div>
                    </div>
                    <div>
                      <div className="text-slate-500">Day Change</div>
                      <div className={`text-sm font-bold ${(summary.combined.day_change ?? 0) >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                        {formatCurrencyAmount(summary.combined.day_change, summary.combined.currency)}
                      </div>
                    </div>
                    <div>
                      <div className="text-slate-500">XIRR (p.a.)</div>
                      <div className="text-sm font-bold" title={summary.combined.xirr_note}>
                        {summary.combined.xirr_pct !== null ? `${summary.combined.xirr_pct.toFixed(2)}%` : 'N/A'}
                      </div>
                      {summary.combined.xirr_is_approximate && (
                        <div className="text-[10px] text-amber-600 dark:text-amber-400 font-semibold mt-0.5">
                          Approximate (uses current FX for past flows)
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* Separate Per-Currency Cards */}
              {summary && summary.totals_by_currency.length > 0 && (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  {summary.totals_by_currency.map((cs) => (
                    <div
                      key={cs.currency}
                      className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-3"
                    >
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-bold text-slate-900 dark:text-white">
                          {cs.currency} Portfolio ({cs.holdings_count} active holding{cs.holdings_count !== 1 ? 's' : ''})
                        </span>
                        {cs.has_estimated_dates && (
                          <span className="text-[10px] px-2 py-0.5 rounded bg-amber-100 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300">
                            Includes CSV estimated dates
                          </span>
                        )}
                      </div>
                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                        <div>
                          <div className="text-slate-500">Invested</div>
                          <div className="text-base font-bold text-slate-900 dark:text-white">
                            {formatCurrencyAmount(cs.invested_amount, cs.currency)}
                          </div>
                        </div>
                        <div>
                          <div className="text-slate-500">Current Value</div>
                          <div className="text-base font-bold text-slate-900 dark:text-white">
                            {formatCurrencyAmount(cs.current_value, cs.currency)}
                          </div>
                        </div>
                        <div>
                          <div className="text-slate-500">Unrealized P&amp;L</div>
                          <div className={`text-base font-bold ${(cs.unrealized_pnl ?? 0) >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`}>
                            {formatCurrencyAmount(cs.unrealized_pnl, cs.currency)}
                            {cs.unrealized_pnl_pct !== null && (
                              <span className="text-xs ml-1">
                                ({cs.unrealized_pnl_pct >= 0 ? '+' : ''}{cs.unrealized_pnl_pct.toFixed(2)}%)
                              </span>
                            )}
                          </div>
                        </div>
                        <div>
                          <div className="text-slate-500">Realized P&amp;L</div>
                          <div className="text-sm font-semibold">{formatCurrencyAmount(cs.realized_pnl, cs.currency)}</div>
                        </div>
                        <div>
                          <div className="text-slate-500">Day Change</div>
                          <div className={`text-sm font-semibold ${(cs.day_change ?? 0) >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                            {formatCurrencyAmount(cs.day_change, cs.currency)}
                            {cs.day_change_pct !== null && ` (${cs.day_change_pct >= 0 ? '+' : ''}${cs.day_change_pct.toFixed(2)}%)`}
                          </div>
                        </div>
                        <div>
                          <div className="text-slate-500">XIRR (p.a.)</div>
                          <div className="text-sm font-semibold" title={cs.xirr_note}>
                            {cs.xirr_pct !== null ? `${cs.xirr_pct.toFixed(2)}%` : 'N/A'}
                          </div>
                          {cs.xirr_note && <div className="text-[10px] text-slate-400 truncate" title={cs.xirr_note}>{cs.xirr_note}</div>}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* Add Transaction Form */}
              <form
                onSubmit={handleAddTxSubmit}
                className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-3"
              >
                <div className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                  <Plus className="w-4 h-4 text-blue-500" /> Record Transaction (FIFO)
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-3">
                  <div className="relative col-span-2 sm:col-span-1">
                    <label className="block text-[11px] font-semibold text-slate-500 mb-1">Ticker</label>
                    <input
                      type="text"
                      value={txTicker}
                      onFocus={() => setShowSug(true)}
                      onBlur={() => setTimeout(() => setShowSug(false), 180)}
                      onChange={(e) => {
                        setTxTicker(e.target.value.toUpperCase());
                        setShowSug(true);
                      }}
                      placeholder="NRBBEARING.NS"
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    />
                    {showSug && suggestions.length > 0 && (
                      <div className="absolute z-20 mt-1 w-56 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-lg overflow-hidden">
                        {suggestions.map((s) => (
                          <button
                            key={s.ticker}
                            type="button"
                            onMouseDown={() => {
                              setTxTicker(s.ticker);
                              setShowSug(false);
                            }}
                            className="w-full text-left px-2.5 py-1.5 text-xs hover:bg-slate-100 dark:hover:bg-slate-800 flex justify-between"
                          >
                            <span className="font-bold">{s.ticker}</span>
                            <span className="text-slate-400 truncate ml-2">{s.name}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-500 mb-1">Type</label>
                    <select
                      value={txType}
                      onChange={(e) => setTxType(e.target.value as TxType)}
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    >
                      <option value="buy">Buy</option>
                      <option value="sell">Sell</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-500 mb-1">Date</label>
                    <input
                      type="date"
                      value={txDate}
                      max={new Date().toISOString().slice(0, 10)}
                      onChange={(e) => setTxDate(e.target.value)}
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    />
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-500 mb-1">Quantity</label>
                    <input
                      type="number"
                      step="any"
                      value={txQty}
                      onChange={(e) => setTxQty(e.target.value)}
                      placeholder="10"
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    />
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-500 mb-1">Price</label>
                    <input
                      type="number"
                      step="any"
                      value={txPrice}
                      onChange={(e) => setTxPrice(e.target.value)}
                      placeholder="350.00"
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    />
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-500 mb-1">Fees</label>
                    <input
                      type="number"
                      step="any"
                      value={txFees}
                      onChange={(e) => setTxFees(e.target.value)}
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    />
                  </div>

                  <div className="flex items-end">
                    <button
                      type="submit"
                      disabled={addTxMut.isPending}
                      className="w-full py-1.5 px-3 text-xs font-bold rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white transition"
                    >
                      {addTxMut.isPending ? 'Saving…' : 'Add Tx'}
                    </button>
                  </div>
                </div>
                {txError && <div className="text-xs text-rose-600 dark:text-rose-400 font-medium">{txError}</div>}
              </form>

              {/* Sortable, Expandable Holdings Table */}
              <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card overflow-hidden">
                {sortedHoldings.length === 0 ? (
                  <div className="p-10 text-center text-xs text-slate-500 dark:text-slate-400">
                    No holdings yet. Add a transaction above or import a broker CSV to start tracking your portfolio.
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="min-w-full text-xs divide-y divide-slate-200 dark:divide-slate-800">
                      <thead className="bg-slate-50 dark:bg-slate-900/70 text-slate-600 dark:text-slate-300">
                        <tr>
                          <th className="px-3 py-2.5 text-left w-8" />
                          <th onClick={() => toggleSort('ticker')} className="px-3 py-2.5 text-left cursor-pointer">
                            Ticker {sortIcon('ticker')}
                          </th>
                          <th className="px-3 py-2.5 text-right">Qty</th>
                          <th className="px-3 py-2.5 text-right">Avg Cost</th>
                          <th className="px-3 py-2.5 text-right">Invested</th>
                          <th className="px-3 py-2.5 text-right">LTP</th>
                          <th onClick={() => toggleSort('current_value')} className="px-3 py-2.5 text-right cursor-pointer">
                            Cur. Value {sortIcon('current_value')}
                          </th>
                          <th onClick={() => toggleSort('unrealized_pnl_pct')} className="px-3 py-2.5 text-right cursor-pointer">
                            Unrealized P&amp;L {sortIcon('unrealized_pnl_pct')}
                          </th>
                          <th className="px-3 py-2.5 text-right">Realized</th>
                          <th className="px-3 py-2.5 text-right">Day Chg</th>
                          <th onClick={() => toggleSort('weight_pct')} className="px-3 py-2.5 text-right cursor-pointer">
                            Wt % {sortIcon('weight_pct')}
                          </th>
                          <th onClick={() => toggleSort('xirr_pct')} className="px-3 py-2.5 text-right cursor-pointer">
                            XIRR {sortIcon('xirr_pct')}
                          </th>
                          <th className="px-3 py-2.5 text-right" />
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                        {sortedHoldings.map((h: PortfolioHoldingResponse) => {
                          const isOpen = !!expandedHoldings[h.id];
                          return (
                            <React.Fragment key={h.id}>
                              <tr className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                                <td className="px-2 py-2.5">
                                  <button
                                    type="button"
                                    aria-label={`Toggle details for ${h.ticker}`}
                                    onClick={() =>
                                      setExpandedHoldings((prev) => ({ ...prev, [h.id]: !prev[h.id] }))
                                    }
                                    className="p-1 text-slate-400 hover:text-slate-700"
                                  >
                                    {isOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                                  </button>
                                </td>
                                <td className="px-3 py-2.5 whitespace-nowrap">
                                  <Link
                                    to={`/stock/${encodeURIComponent(h.ticker)}`}
                                    className="font-bold text-blue-600 dark:text-blue-400 hover:underline"
                                  >
                                    {h.ticker}
                                  </Link>
                                  <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-500">
                                    {h.currency}
                                  </span>
                                </td>
                                <td className="px-3 py-2.5 text-right font-mono">{h.quantity}</td>
                                <td className="px-3 py-2.5 text-right font-mono">{formatCurrencyAmount(h.average_cost, h.currency)}</td>
                                <td className="px-3 py-2.5 text-right font-mono">{formatCurrencyAmount(h.invested_amount, h.currency)}</td>
                                <td className="px-3 py-2.5 text-right font-mono">{formatCurrencyAmount(h.current_price, h.currency)}</td>
                                <td className="px-3 py-2.5 text-right font-mono font-semibold">{formatCurrencyAmount(h.current_value, h.currency)}</td>
                                <td className={`px-3 py-2.5 text-right font-mono whitespace-nowrap ${(h.unrealized_pnl ?? 0) >= 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`}>
                                  {formatCurrencyAmount(h.unrealized_pnl, h.currency)}
                                  {h.unrealized_pnl_pct !== null && (
                                    <span className="block text-[10px]">
                                      {h.unrealized_pnl_pct >= 0 ? '+' : ''}{h.unrealized_pnl_pct.toFixed(2)}%
                                    </span>
                                  )}
                                </td>
                                <td className="px-3 py-2.5 text-right font-mono">{formatCurrencyAmount(h.realized_pnl, h.currency)}</td>
                                <td className={`px-3 py-2.5 text-right font-mono ${(h.day_change ?? 0) >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                                  {formatCurrencyAmount(h.day_change, h.currency)}
                                </td>
                                <td className="px-3 py-2.5 text-right font-mono">
                                  {h.weight_pct !== null ? `${h.weight_pct.toFixed(1)}%` : 'N/A'}
                                </td>
                                <td className="px-3 py-2.5 text-right font-mono" title={h.xirr_note}>
                                  {h.xirr_pct !== null ? `${h.xirr_pct.toFixed(2)}%` : 'N/A'}
                                </td>
                                <td className="px-2 py-2.5 text-right">
                                  <button
                                    type="button"
                                    title="Delete holding and all its transactions"
                                    onClick={() => delHoldingMut.mutate(h.id)}
                                    className="p-1 text-slate-400 hover:text-rose-600"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </td>
                              </tr>

                              {isOpen && (
                                <tr className="bg-slate-50/70 dark:bg-slate-900/50">
                                  <td colSpan={13} className="px-6 py-4 space-y-3">
                                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                                      <div>
                                        <div className="font-bold text-[11px] text-slate-700 dark:text-slate-200 mb-1.5">
                                          Open FIFO Lots ({h.open_lots.length})
                                        </div>
                                        {h.open_lots.length === 0 ? (
                                          <p className="text-[11px] text-slate-400">Position fully closed.</p>
                                        ) : (
                                          <table className="w-full text-[11px]">
                                            <thead>
                                              <tr className="text-slate-400 border-b border-slate-200 dark:border-slate-800">
                                                <th className="py-1 text-left">Buy Date</th>
                                                <th className="py-1 text-right">Rem Qty</th>
                                                <th className="py-1 text-right">Unit Cost (incl. fees)</th>
                                                <th className="py-1 text-right">Source</th>
                                              </tr>
                                            </thead>
                                            <tbody>
                                              {h.open_lots.map((l, i) => (
                                                <tr key={i} className="border-b border-slate-100 dark:border-slate-800/50">
                                                  <td className="py-1 font-mono">{l.tx_date}</td>
                                                  <td className="py-1 text-right font-mono">{l.remaining_quantity}</td>
                                                  <td className="py-1 text-right font-mono">{formatCurrencyAmount(l.unit_cost, h.currency)}</td>
                                                  <td className="py-1 text-right text-slate-400">{l.source}</td>
                                                </tr>
                                              ))}
                                            </tbody>
                                          </table>
                                        )}
                                      </div>

                                      <div>
                                        <div className="font-bold text-[11px] text-slate-700 dark:text-slate-200 mb-1.5">
                                          Transaction Ledger ({h.transactions.length})
                                        </div>
                                        <table className="w-full text-[11px]">
                                          <thead>
                                            <tr className="text-slate-400 border-b border-slate-200 dark:border-slate-800">
                                              <th className="py-1 text-left">Date</th>
                                              <th className="py-1 text-left">Type</th>
                                              <th className="py-1 text-right">Qty</th>
                                              <th className="py-1 text-right">Price</th>
                                              <th className="py-1 text-right">Fees</th>
                                              <th className="py-1 text-right" />
                                            </tr>
                                          </thead>
                                          <tbody>
                                            {h.transactions.map((t) => (
                                              <tr key={t.id} className="border-b border-slate-100 dark:border-slate-800/50">
                                                <td className="py-1 font-mono">{t.tx_date}</td>
                                                <td className={`py-1 uppercase font-bold ${t.tx_type === 'buy' ? 'text-emerald-600' : 'text-rose-600'}`}>
                                                  {t.tx_type}
                                                </td>
                                                <td className="py-1 text-right font-mono">{t.quantity}</td>
                                                <td className="py-1 text-right font-mono">{formatCurrencyAmount(t.price, h.currency)}</td>
                                                <td className="py-1 text-right font-mono">{formatCurrencyAmount(t.fees, h.currency)}</td>
                                                <td className="py-1 text-right">
                                                  <button
                                                    type="button"
                                                    onClick={() => delTxMut.mutate(t.id)}
                                                    className="text-slate-400 hover:text-rose-600"
                                                    title="Delete transaction"
                                                  >
                                                    <Trash2 className="w-3 h-3 inline" />
                                                  </button>
                                                </td>
                                              </tr>
                                            ))}
                                          </tbody>
                                        </table>
                                      </div>
                                    </div>
                                  </td>
                                </tr>
                              )}
                            </React.Fragment>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 2: ALLOCATION & RISK */}
          {activeTab === 'risk_allocation' && (
            <div className="space-y-6">
              {/* Threshold & Lookback Controls */}
              <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 flex flex-wrap items-center justify-between gap-4 text-xs">
                <div className="flex flex-wrap items-center gap-4">
                  <label className="flex items-center gap-2">
                    <span className="font-semibold text-slate-600 dark:text-slate-300">Stock Concentration Alert &gt;</span>
                    <input
                      type="number"
                      min={5}
                      max={100}
                      value={stockThreshold}
                      onChange={(e) => setStockThreshold(Number(e.target.value))}
                      className="w-16 px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    />
                    <span>%</span>
                  </label>
                  <label className="flex items-center gap-2">
                    <span className="font-semibold text-slate-600 dark:text-slate-300">Sector Concentration Alert &gt;</span>
                    <input
                      type="number"
                      min={5}
                      max={100}
                      value={sectorThreshold}
                      onChange={(e) => setSectorThreshold(Number(e.target.value))}
                      className="w-16 px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                    />
                    <span>%</span>
                  </label>
                </div>

                <div className="flex flex-wrap items-center gap-4">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-slate-600 dark:text-slate-300">Base Currency:</span>
                    <select
                      value={analyticsBaseCurrency}
                      onChange={(e) => setAnalyticsBaseCurrency(e.target.value as CurrencyCode | '')}
                      className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-semibold"
                    >
                      <option value="">Auto (largest currency)</option>
                      <option value="INR">INR (vs NIFTY 50)</option>
                      <option value="USD">USD (vs SPY)</option>
                    </select>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-slate-600 dark:text-slate-300">Risk Lookback:</span>
                    {(['6mo', '1y', '3y'] as const).map((lb) => (
                      <button
                        key={lb}
                        type="button"
                        onClick={() => setRiskLookback(lb)}
                        className={`px-2.5 py-1 rounded font-bold uppercase ${
                          riskLookback === lb
                            ? 'bg-blue-600 text-white'
                            : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
                        }`}
                      >
                        {lb}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Concentration Warnings */}
              {allocation && allocation.warnings.length > 0 && (
                <div className="rounded-xl border border-amber-200 dark:border-amber-800/60 bg-amber-50/70 dark:bg-amber-950/30 p-4 space-y-1.5 text-xs text-amber-900 dark:text-amber-200">
                  <div className="font-bold flex items-center gap-1.5">
                    <ShieldAlert className="w-4 h-4 text-amber-600" /> Concentration Notices
                  </div>
                  {allocation.warnings.map((w, idx) => (
                    <p key={idx}>&bull; {w.message}</p>
                  ))}
                </div>
              )}

              {/* Allocation Charts */}
              {allocLoading ? (
                <div className="py-8 text-center text-xs text-slate-400 animate-pulse">Computing allocations…</div>
              ) : allocation && allocation.by_holding.length > 0 ? (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                  <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4">
                    <h3 className="text-sm font-bold mb-2">Allocation by Holding ({allocation.valuation_currency})</h3>
                    {allocation.fx_note && <p className="text-[11px] text-slate-400 mb-2">{allocation.fx_note}</p>}
                    <div className="h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie
                            data={allocation.by_holding}
                            dataKey="weight_pct"
                            nameKey="ticker"
                            cx="50%"
                            cy="50%"
                            outerRadius={90}
                            label={({ name, value }) => `${name} (${value}%)`}
                          >
                            {allocation.by_holding.map((_, i) => (
                              <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                            ))}
                          </Pie>
                          <Tooltip formatter={(val) => `${Number(val).toFixed(2)}%`} />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                  </div>

                  <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4">
                    <h3 className="text-sm font-bold mb-2">Allocation by Sector</h3>
                    <div className="h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={allocation.by_sector} layout="vertical" margin={{ left: 20, right: 20 }}>
                          <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                          <XAxis type="number" unit="%" tick={{ fontSize: 11 }} />
                          <YAxis type="category" dataKey="sector" width={115} tick={{ fontSize: 11 }} />
                          <Tooltip formatter={(val) => `${Number(val).toFixed(2)}%`} />
                          <Bar dataKey="weight_pct" fill="#2563eb" radius={[0, 6, 6, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="py-8 text-center text-xs text-slate-400">Add active holdings to inspect allocations.</div>
              )}

              {/* Risk Engine Cards + Correlation Heatmap */}
              {riskLoading ? (
                <div className="py-8 text-center text-xs text-slate-400 animate-pulse">Computing historical portfolio risk…</div>
              ) : risk ? (
                <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                      Portfolio Risk Profile ({risk.lookback.toUpperCase()} &middot; Base: {risk.base_currency} &middot; Benchmark: {risk.benchmark} &middot; R<sub>f</sub> = {risk.risk_free_rate_pct}%)
                    </h3>
                    <span className="text-[11px] text-slate-400">
                      {risk.data_points} aligned trading days &middot; Included: {risk.included_tickers.join(', ') || 'None'}
                    </span>
                  </div>

                  {risk.fx_note && (
                    <div className="p-2.5 rounded-lg bg-blue-50 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-800 text-[11px] text-blue-800 dark:text-blue-200">
                      {risk.fx_note}
                    </div>
                  )}

                  <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-900/60 border border-slate-200 dark:border-slate-800 text-[11px] text-slate-600 dark:text-slate-300 flex items-start gap-2">
                    <Info className="w-4 h-4 text-blue-500 shrink-0 mt-0.5" />
                    <span>{risk.methodology_note}</span>
                  </div>

                  {risk.excluded_holdings.length > 0 && (
                    <div className="p-2.5 rounded-lg bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 text-xs text-amber-800 dark:text-amber-200">
                      Excluded {risk.excluded_holdings.length} holding(s) with insufficient history:{' '}
                      {risk.excluded_holdings.map((e) => `${e.ticker} (${e.reason})`).join('; ')}
                    </div>
                  )}

                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
                    {[
                      { label: 'Ann. Volatility', val: risk.annualized_volatility_pct !== null ? `${risk.annualized_volatility_pct.toFixed(2)}%` : 'N/A' },
                      { label: 'Max Drawdown', val: risk.max_drawdown_pct !== null ? `${risk.max_drawdown_pct.toFixed(2)}%` : 'N/A' },
                      { label: 'Sharpe Ratio', val: risk.sharpe_ratio !== null ? risk.sharpe_ratio.toFixed(2) : 'N/A' },
                      { label: `Beta vs ${risk.benchmark}`, val: risk.beta !== null ? risk.beta.toFixed(2) : 'N/A' },
                      { label: '1D VaR (95%)', val: risk.var_95_1d_pct !== null ? `-${risk.var_95_1d_pct.toFixed(2)}%` : 'N/A' },
                      { label: '1D VaR (99%)', val: risk.var_99_1d_pct !== null ? `-${risk.var_99_1d_pct.toFixed(2)}%` : 'N/A' },
                    ].map((m) => (
                      <div key={m.label} className="p-3 rounded-lg bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-800">
                        <div className="text-slate-500">{m.label}</div>
                        <div className="text-base font-bold mt-0.5 font-mono">{m.val}</div>
                      </div>
                    ))}
                  </div>

                  {/* Correlation Heatmap */}
                  {risk.included_tickers.length >= 2 && (
                    <div className="space-y-2">
                      <h4 className="text-xs font-bold text-slate-700 dark:text-slate-300">
                        Holdings Return Correlation Matrix (Pearson)
                      </h4>
                      <div className="overflow-x-auto">
                        <table className="text-[11px] font-mono border-collapse">
                          <thead>
                            <tr>
                              <th className="p-1.5" />
                              {risk.included_tickers.map((t) => (
                                <th key={t} className="p-1.5 text-center font-bold">{t}</th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {risk.included_tickers.map((t1) => (
                              <tr key={t1}>
                                <td className="p-1.5 font-bold whitespace-nowrap">{t1}</td>
                                {risk.included_tickers.map((t2) => {
                                  const v = risk.correlation_matrix[t1]?.[t2] ?? 0;
                                  return (
                                    <td
                                      key={t2}
                                      className={`p-1.5 text-center border border-white dark:border-slate-900 rounded ${corrCellColor(v)}`}
                                    >
                                      {v.toFixed(2)}
                                    </td>
                                  );
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              ) : null}
            </div>
          )}

          {/* TAB 3: BROKER CSV IMPORT WIZARD */}
          {activeTab === 'csv_import' && (
            <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-5 space-y-4">
              <div>
                <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                  Broker Holdings CSV Import (Zerodha, Groww &amp; Generic)
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  Parsed purely in memory — uploaded files are never stored on the server. Each row is recorded as a single buy transaction on your selected purchase date.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
                <div>
                  <label className="block font-semibold text-slate-600 dark:text-slate-300 mb-1">
                    Default Exchange for Bare Symbols
                  </label>
                  <select
                    value={csvExchange}
                    onChange={(e) => setCsvExchange(e.target.value as 'NS' | 'BO' | 'NONE')}
                    className="w-full px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                  >
                    <option value="NS">NSE India (append .NS)</option>
                    <option value="BO">BSE India (append .BO)</option>
                    <option value="NONE">US / Global (no suffix)</option>
                  </select>
                </div>

                <div>
                  <label className="block font-semibold text-slate-600 dark:text-slate-300 mb-1">
                    Estimated Purchase Date for Imported Rows
                  </label>
                  <input
                    type="date"
                    value={csvImportDate}
                    max={new Date().toISOString().slice(0, 10)}
                    onChange={(e) => setCsvImportDate(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                  />
                </div>

                <div className="flex items-end">
                  <label className="w-full text-center px-3 py-2 rounded-lg border border-dashed border-blue-400 bg-blue-50/40 dark:bg-blue-950/20 text-blue-700 dark:text-blue-300 font-semibold cursor-pointer hover:bg-blue-50">
                    Upload .CSV File
                    <input type="file" accept=".csv,text/csv" onChange={handleCsvFileUpload} className="hidden" />
                  </label>
                </div>
              </div>

              <textarea
                rows={5}
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                placeholder={'Or paste CSV here, e.g. Zerodha:\nInstrument,Qty.,Avg. cost\nNRBBEARING,100,320.50\nHDFCBANK,50,1500.00'}
                className="w-full p-3 text-xs font-mono rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
              />

              <div className="flex items-center gap-3">
                <button
                  type="button"
                  disabled={!csvText.trim() || previewCsvMut.isPending}
                  onClick={() => previewCsvMut.mutate()}
                  className="px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white"
                >
                  {previewCsvMut.isPending ? 'Parsing…' : 'Preview & Validate CSV'}
                </button>
                {csvPreview && (
                  <span className="text-xs text-slate-500">
                    Auto-detected: <strong className="uppercase">{csvPreview.detected_format}</strong> &bull;{' '}
                    {csvPreview.valid_rows} valid / {csvPreview.invalid_rows} invalid / {csvPreview.duplicate_rows} duplicate(s)
                  </span>
                )}
              </div>

              {csvError && <div className="text-xs text-rose-600 font-medium">{csvError}</div>}
              {csvStatusMsg && (
                <div className="p-3 rounded-lg bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800 text-xs text-emerald-800 dark:text-emerald-200">
                  {csvStatusMsg}
                </div>
              )}

              {/* Column Mapping + Editable Preview Table */}
              {csvPreview && (
                <div className="space-y-4 pt-2 border-t border-slate-200 dark:border-slate-800">
                  <div className="p-2.5 rounded-lg bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 text-xs text-amber-800 dark:text-amber-200">
                    {csvPreview.xirr_warning}
                  </div>

                  {/* Column Mapping Override */}
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                    {(['ticker', 'quantity', 'avg_cost'] as const).map((field) => (
                      <div key={field}>
                        <label className="block font-semibold text-slate-500 mb-1 capitalize">
                          Column for {field.replace('_', ' ')}
                        </label>
                        <select
                          value={csvMapping[field] || ''}
                          onChange={(e) => setCsvMapping((m) => ({ ...m, [field]: e.target.value || null }))}
                          className="w-full px-2.5 py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                        >
                          <option value="">-- Unmapped --</option>
                          {csvPreview.headers.map((h) => (
                            <option key={h} value={h}>{h}</option>
                          ))}
                        </select>
                      </div>
                    ))}
                  </div>

                  {/* Editable Row Preview */}
                  <div className="overflow-x-auto">
                    <table className="min-w-full text-xs divide-y divide-slate-200 dark:divide-slate-800">
                      <thead className="bg-slate-50 dark:bg-slate-900/70">
                        <tr>
                          <th className="px-2 py-2 text-left">#</th>
                          <th className="px-2 py-2 text-left">Raw</th>
                          <th className="px-2 py-2 text-left">Normalized Ticker</th>
                          <th className="px-2 py-2 text-left">Exchange</th>
                          <th className="px-2 py-2 text-right">Qty</th>
                          <th className="px-2 py-2 text-right">Avg Cost</th>
                          <th className="px-2 py-2 text-left">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                        {editableRows.map((row, idx) => (
                          <tr key={row.row_number} className={!row.is_valid ? 'bg-rose-50/40 dark:bg-rose-950/20' : ''}>
                            <td className="px-2 py-1.5 font-mono">{row.row_number}</td>
                            <td className="px-2 py-1.5 font-mono text-slate-500">{row.raw_symbol}</td>
                            <td className="px-2 py-1.5">
                              <input
                                type="text"
                                value={row.ticker}
                                onChange={(e) => {
                                  const v = e.target.value.toUpperCase();
                                  setEditableRows((prev) =>
                                    prev.map((r, i) => (i === idx ? { ...r, ticker: v } : r))
                                  );
                                }}
                                className="w-36 px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 font-mono"
                              />
                            </td>
                            <td className="px-2 py-1.5">
                              <div className="flex gap-1">
                                {(['NS', 'BO', 'NONE'] as const).map((ex) => (
                                  <button
                                    key={ex}
                                    type="button"
                                    onClick={() => {
                                      const switched = switchTickerExchange(row.ticker || row.raw_symbol, ex);
                                      setEditableRows((prev) =>
                                        prev.map((r, i) =>
                                          i === idx ? { ...r, ticker: switched.ticker, currency: switched.currency } : r
                                        )
                                      );
                                    }}
                                    className="px-1.5 py-0.5 text-[10px] rounded bg-slate-100 dark:bg-slate-800 hover:bg-blue-100"
                                  >
                                    {ex === 'NONE' ? 'US' : `.${ex}`}
                                  </button>
                                ))}
                              </div>
                            </td>
                            <td className="px-2 py-1.5 text-right font-mono">{row.quantity ?? '—'}</td>
                            <td className="px-2 py-1.5 text-right font-mono">{row.avg_cost ?? '—'}</td>
                            <td className="px-2 py-1.5">
                              {!row.is_valid ? (
                                <span className="text-rose-600">{row.errors.join('; ')}</span>
                              ) : row.is_duplicate ? (
                                <span className="text-amber-600">{row.duplicate_reason}</span>
                              ) : (
                                <span className="text-emerald-600 font-semibold">Ready</span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <label className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                      <input
                        type="checkbox"
                        checked={skipDuplicates}
                        onChange={(e) => setSkipDuplicates(e.target.checked)}
                      />
                      Skip rows flagged as duplicates
                    </label>
                    <button
                      type="button"
                      disabled={commitCsvMut.isPending || editableRows.filter((r) => r.is_valid).length === 0}
                      onClick={() => commitCsvMut.mutate()}
                      className="px-4 py-2 text-xs font-bold rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white"
                    >
                      {commitCsvMut.isPending ? 'Committing…' : 'Commit Valid Rows to Portfolio'}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 4: EDUCATIONAL OPTIMIZER */}
          {activeTab === 'optimizer' && (
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-800 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
                <AlertTriangle className="w-5 h-5 shrink-0 text-amber-600 mt-0.5" />
                <div>
                  <strong>Educational In-Sample Fit — NOT Investment Advice:</strong>{' '}
                  Minimum-Variance and Maximum-Sharpe weights are <strong>in-sample fits to the chosen historical lookback</strong>{' '}
                  and change substantially when the lookback window changes (see the 6M / 1Y / 3Y sensitivity table below).
                  Do not treat optimized weights as trade recommendations.
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 flex flex-wrap items-center justify-between gap-4 text-xs">
                <div className="flex flex-wrap items-center gap-4">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold">Base Currency:</span>
                    <select
                      value={analyticsBaseCurrency}
                      onChange={(e) => setAnalyticsBaseCurrency(e.target.value as CurrencyCode | '')}
                      className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-semibold"
                    >
                      <option value="">Auto (largest currency)</option>
                      <option value="INR">INR</option>
                      <option value="USD">USD</option>
                    </select>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold">Lookback:</span>
                    {(['6mo', '1y', '3y'] as const).map((lb) => (
                      <button
                        key={lb}
                        type="button"
                        onClick={() => setOptLookback(lb)}
                        className={`px-2.5 py-1 rounded font-bold uppercase ${
                          optLookback === lb ? 'bg-blue-600 text-white' : 'bg-slate-100 dark:bg-slate-800'
                        }`}
                      >
                        {lb}
                      </button>
                    ))}
                  </div>
                </div>
                <label className="flex items-center gap-2">
                  <span className="font-semibold">Max Weight per Stock:</span>
                  <input
                    type="number"
                    min={10}
                    max={100}
                    value={optMaxWeight}
                    onChange={(e) => setOptMaxWeight(Number(e.target.value))}
                    className="w-16 px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                  />
                  <span>%</span>
                </label>
              </div>

              {(summary?.holdings.length ?? 0) < 3 ? (
                <div className="p-8 text-center rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card text-xs text-slate-500">
                  Add at least 3 active holdings with 60+ trading days of history to run the educational optimizer.
                </div>
              ) : optLoading ? (
                <div className="py-10 text-center text-xs text-slate-400 animate-pulse">
                  Solving mean-variance frontier via SciPy…
                </div>
              ) : optError ? (
                <div className="p-6 rounded-xl bg-rose-50 dark:bg-rose-950/30 border border-rose-200 text-xs text-rose-600">
                  {(optError as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
                    'Could not compute optimization for current holdings.'}
                </div>
              ) : optData ? (
                <div className="space-y-6">
                  {optData.fx_note && (
                    <div className="p-2.5 rounded-lg bg-blue-50 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-800 text-[11px] text-blue-800 dark:text-blue-200">
                      Base: <strong>{optData.base_currency}</strong> &middot; R<sub>f</sub> = {optData.risk_free_rate_pct}% &middot; {optData.fx_note}
                    </div>
                  )}
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                    {/* Efficient Frontier Chart */}
                    <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-2">
                      <h3 className="text-sm font-bold">
                        In-Sample Efficient Frontier ({optData.lookback.toUpperCase()}, {optData.base_currency}, {optData.data_points} days, cap {optData.max_weight_pct}%)
                      </h3>
                      {optData.cap_adjusted_note && (
                        <p className="text-[11px] text-amber-600">{optData.cap_adjusted_note}</p>
                      )}
                      <div className="h-72">
                        <ResponsiveContainer width="100%" height="100%">
                          <ScatterChart margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
                            <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                            <XAxis
                              type="number"
                              dataKey="volatility_pct"
                              name="Volatility"
                              unit="%"
                              tick={{ fontSize: 11 }}
                            />
                            <YAxis
                              type="number"
                              dataKey="expected_return_pct"
                              name="Return"
                              unit="%"
                              tick={{ fontSize: 11 }}
                            />
                            <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                            <Legend wrapperStyle={{ fontSize: 11 }} />
                            <Scatter name="Efficient Frontier" data={optData.efficient_frontier} fill="#64748b" line />
                            <Scatter name="Current Portfolio" data={[optData.current_portfolio]} fill="#ef4444" />
                            <Scatter name="Min Variance (in-sample)" data={[optData.min_variance]} fill="#2563eb" />
                            <Scatter name="Max Sharpe (in-sample)" data={[optData.max_sharpe]} fill="#10b981" />
                          </ScatterChart>
                        </ResponsiveContainer>
                      </div>
                    </div>

                    {/* Weights Comparison Table */}
                    <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-3">
                      <h3 className="text-sm font-bold">In-Sample Weight Fit ({optData.lookback.toUpperCase()} Lookback, %)</h3>
                      <table className="w-full text-xs">
                        <thead>
                          <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                            <th className="py-1.5 text-left">Ticker</th>
                            <th className="py-1.5 text-right">Current</th>
                            <th className="py-1.5 text-right">Min Variance (in-sample)</th>
                            <th className="py-1.5 text-right">Max Sharpe (in-sample)</th>
                          </tr>
                        </thead>
                        <tbody>
                          {optData.tickers.map((t) => (
                            <tr key={t} className="border-b border-slate-100 dark:border-slate-800/60 font-mono">
                              <td className="py-1.5 font-bold">{t}</td>
                              <td className="py-1.5 text-right">{optData.current_portfolio.weights[t]?.toFixed(1)}%</td>
                              <td className="py-1.5 text-right text-blue-600 dark:text-blue-400">
                                {optData.min_variance.weights[t]?.toFixed(1)}%
                              </td>
                              <td className="py-1.5 text-right text-emerald-600 dark:text-emerald-400">
                                {optData.max_sharpe.weights[t]?.toFixed(1)}%
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      <div className="grid grid-cols-3 gap-2 pt-2 text-[11px] text-center">
                        <div className="p-2 rounded bg-rose-50 dark:bg-rose-950/30">
                          <div className="font-bold">Current</div>
                          <div>Vol: {optData.current_portfolio.volatility_pct}%</div>
                          <div>Sharpe: {optData.current_portfolio.sharpe_ratio}</div>
                        </div>
                        <div className="p-2 rounded bg-blue-50 dark:bg-blue-950/30">
                          <div className="font-bold">Min Variance</div>
                          <div>Vol: {optData.min_variance.volatility_pct}%</div>
                          <div>Sharpe: {optData.min_variance.sharpe_ratio}</div>
                        </div>
                        <div className="p-2 rounded bg-emerald-50 dark:bg-emerald-950/30">
                          <div className="font-bold">Max Sharpe</div>
                          <div>Vol: {optData.max_sharpe.volatility_pct}%</div>
                          <div>Sharpe: {optData.max_sharpe.sharpe_ratio}</div>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Lookback Sensitivity Table: 6M vs 1Y vs 3Y side by side */}
                  {optData.lookback_sensitivity && optData.lookback_sensitivity.length > 0 && (
                    <div className="rounded-xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card p-4 space-y-3">
                      <div>
                        <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                          Lookback Sensitivity: 6M vs 1Y vs 3Y In-Sample Weights
                        </h3>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                          Notice how much the in-sample Max-Sharpe and Min-Variance weights shift across lookback windows — illustrating why historical mean-variance fits are unstable out-of-sample.
                        </p>
                      </div>
                      <div className="overflow-x-auto">
                        <table className="w-full text-xs">
                          <thead>
                            <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500">
                              <th className="py-2 text-left">Ticker</th>
                              {optData.lookback_sensitivity.map((s) => (
                                <th key={`ms-${s.lookback}`} className="py-2 text-right">
                                  Max-Sharpe ({s.lookback.toUpperCase()})
                                  <span className="block text-[10px] font-normal text-slate-400">
                                    {s.available ? `${s.data_points}d` : 'N/A'}
                                  </span>
                                </th>
                              ))}
                              {optData.lookback_sensitivity.map((s) => (
                                <th key={`mv-${s.lookback}`} className="py-2 text-right">
                                  Min-Var ({s.lookback.toUpperCase()})
                                  <span className="block text-[10px] font-normal text-slate-400">
                                    {s.available ? `${s.data_points}d` : 'N/A'}
                                  </span>
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {optData.tickers.map((t) => (
                              <tr key={t} className="border-b border-slate-100 dark:border-slate-800/60 font-mono">
                                <td className="py-1.5 font-bold">{t}</td>
                                {optData.lookback_sensitivity.map((s) => (
                                  <td key={`ms-${s.lookback}-${t}`} className="py-1.5 text-right text-emerald-600 dark:text-emerald-400">
                                    {s.available && s.max_sharpe_weights[t] !== undefined
                                      ? `${s.max_sharpe_weights[t].toFixed(1)}%`
                                      : 'N/A'}
                                  </td>
                                ))}
                                {optData.lookback_sensitivity.map((s) => (
                                  <td key={`mv-${s.lookback}-${t}`} className="py-1.5 text-right text-blue-600 dark:text-blue-400">
                                    {s.available && s.min_variance_weights[t] !== undefined
                                      ? `${s.min_variance_weights[t].toFixed(1)}%`
                                      : 'N/A'}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              ) : null}
            </div>
          )}
        </>
      )}

      {/* Mandatory Educational Disclaimer */}
      <div className="p-3.5 rounded-xl bg-slate-100 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400">
        <strong>Educational Disclaimer:</strong>{' '}
        {summary?.disclaimer ??
          'MarketLens AI Portfolio Tracker is strictly an educational and analytical tool — NOT financial, tax, or investment advice.'}
      </div>
    </div>
  );
};

export const PortfolioPage: React.FC = () => (
  <AccessKeyGate sectionName="Portfolio">
    <PortfolioContent />
  </AccessKeyGate>
);
