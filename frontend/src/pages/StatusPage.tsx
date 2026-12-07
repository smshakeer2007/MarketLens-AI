import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Activity, Database, RefreshCw, Server, ShieldCheck } from 'lucide-react';
import { apiClient } from '../api/client';
import { AccessKeyGate } from '../components/AccessKeyGate';
import { CardSkeleton } from '../components/Skeletons';

interface AdminStatusResponse {
  app: string;
  version: string;
  git_commit: string;
  environment: string;
  timestamp: string;
  provider_health: {
    provider: string;
    status: string;
    last_success_at: string | null;
    last_error_at: string | null;
    last_error_message: string | null;
    success_count: number;
    error_count: number;
    cache_hits: number;
    cache_misses: number;
    cache_hit_rate_pct: number | null;
    memory_cache_entries: number;
  };
  scheduler: {
    enabled: boolean;
    running: boolean;
    check_interval_minutes: number;
    last_cycle_at: string | null;
    last_cycle_alerts_checked: number;
    last_cycle_events_created: number;
  };
  screener_snapshot: {
    latest_updated_at: string | null;
    age_hours: number | null;
  };
  database: {
    dialect: string;
    schema_version: number;
    database_path?: string;
    ephemeral_storage_warning?: boolean;
    storage_note?: string;
    db_size_bytes: number | null;
    row_counts: Record<string, number>;
  };
}

const StatusContent: React.FC = () => {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['admin-status'],
    queryFn: async () => {
      const { data } = await apiClient.get<AdminStatusResponse>('/admin/status');
      return data;
    },
    refetchInterval: 30_000,
  });

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <CardSkeleton lines={5} />
        <CardSkeleton lines={5} />
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="p-6 rounded-2xl border border-rose-500/30 bg-white dark:bg-fintech-card text-xs text-rose-500 flex items-center justify-between">
        <span>Unable to load system status (verify access key if configured).</span>
        <button type="button" onClick={() => refetch()} className="underline font-semibold">
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <Server className="w-6 h-6 text-blue-500" />
            <span>System &amp; Provider Status</span>
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            {data.app} v{data.version} ({data.git_commit}) &bull; {data.environment} &bull; {data.timestamp}
          </p>
        </div>
        <button
          type="button"
          onClick={() => refetch()}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold transition"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {/* Data Provider & Cache */}
        <div className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-2.5 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-bold text-sm text-slate-900 dark:text-white flex items-center gap-2">
              <Activity className="w-4 h-4 text-emerald-500" />
              Data Provider &amp; Cache
            </span>
            <span
              className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                data.provider_health.status === 'healthy'
                  ? 'bg-emerald-500/15 text-emerald-500'
                  : 'bg-amber-500/15 text-amber-500'
              }`}
            >
              {data.provider_health.status}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2 pt-1 text-slate-600 dark:text-slate-300">
            <div>Provider: <strong>{data.provider_health.provider}</strong></div>
            <div>Cache hit rate: <strong>{data.provider_health.cache_hit_rate_pct !== null ? `${data.provider_health.cache_hit_rate_pct}%` : 'N/A'}</strong></div>
            <div>Success / Errors: <strong>{data.provider_health.success_count} / {data.provider_health.error_count}</strong></div>
            <div>Cached entries: <strong>{data.provider_health.memory_cache_entries}</strong></div>
            <div className="col-span-2">Last success: <span className="font-mono">{data.provider_health.last_success_at || 'None yet'}</span></div>
            {data.provider_health.last_error_at && (
              <div className="col-span-2 text-amber-500">
                Last error ({data.provider_health.last_error_at}): {data.provider_health.last_error_message}
              </div>
            )}
          </div>
        </div>

        {/* Scheduler & Snapshot */}
        <div className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-2.5 text-xs">
          <div className="font-bold text-sm text-slate-900 dark:text-white flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-blue-500" />
            Scheduler &amp; Screener Snapshot
          </div>
          <div className="grid grid-cols-2 gap-2 pt-1 text-slate-600 dark:text-slate-300">
            <div>Scheduler enabled: <strong>{data.scheduler.enabled ? 'Yes' : 'No'}</strong></div>
            <div>Running: <strong>{data.scheduler.running ? 'Yes' : 'No'}</strong></div>
            <div>Interval: <strong>{data.scheduler.check_interval_minutes} min</strong></div>
            <div>Last cycle: <span className="font-mono">{data.scheduler.last_cycle_at || 'None'}</span></div>
            <div>Snapshot updated: <span className="font-mono">{data.screener_snapshot.latest_updated_at || 'None'}</span></div>
            <div>Snapshot age: <strong>{data.screener_snapshot.age_hours !== null ? `${data.screener_snapshot.age_hours}h` : 'N/A'}</strong></div>
          </div>
        </div>

        {/* Database */}
        <div className="md:col-span-2 bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-5 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="font-bold text-sm text-slate-900 dark:text-white flex items-center gap-2">
              <Database className="w-4 h-4 text-purple-500" />
              Database ({data.database.dialect} &bull; schema v{data.database.schema_version})
              {data.database.db_size_bytes !== null && (
                <span className="text-xs font-normal text-slate-400">
                  ({(data.database.db_size_bytes / 1024).toFixed(1)} KB)
                </span>
              )}
            </div>
            {data.database.ephemeral_storage_warning && (
              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/15 text-amber-500 border border-amber-500/30">
                Ephemeral Storage Warning
              </span>
            )}
          </div>
          {data.database.database_path && (
            <p className="text-[11px] text-slate-500 dark:text-slate-400 font-mono break-all">
              Path: {data.database.database_path}
              {data.database.storage_note ? ` — ${data.database.storage_note}` : ''}
            </p>
          )}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {Object.entries(data.database.row_counts).map(([tbl, cnt]) => (
              <div key={tbl} className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900/50 border border-slate-100 dark:border-slate-800">
                <div className="text-[10px] font-mono text-slate-400 truncate">{tbl}</div>
                <div className="text-sm font-bold text-slate-900 dark:text-white">{cnt >= 0 ? cnt : 'N/A'}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};

export const StatusPage: React.FC = () => (
  <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
    <AccessKeyGate sectionName="System Status">
      <StatusContent />
    </AccessKeyGate>
  </div>
);

export default StatusPage;
