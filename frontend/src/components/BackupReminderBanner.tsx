import React, { useState } from 'react';
import { AlertTriangle, Download } from 'lucide-react';
import { exportPortfolioBackup } from '../api/portfolio';
import { getLastBackupAt, isBackupReminderDue, recordBackupExport } from '../utils/backupReminder';

interface BackupReminderBannerProps {
  onBackupSuccess?: () => void;
}

export const BackupReminderBanner: React.FC<BackupReminderBannerProps> = ({ onBackupSuccess }) => {
  const [due, setDue] = useState<boolean>(() => isBackupReminderDue());
  const [lastBackup, setLastBackup] = useState<string | null>(() => getLastBackupAt());
  const [downloading, setDownloading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!due) return null;

  const handleDownload = async () => {
    setDownloading(true);
    setErrorMsg(null);
    try {
      const payload = await exportPortfolioBackup();
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `marketlens_portfolio_backup_${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      const ts = recordBackupExport();
      setLastBackup(ts);
      setDue(false);
      onBackupSuccess?.();
    } catch {
      setErrorMsg('Unable to download backup right now.');
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div
      role="status"
      className="p-3.5 rounded-xl bg-amber-50/90 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-800/70 text-xs text-amber-900 dark:text-amber-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
        <div>
          <p className="font-semibold">
            {lastBackup
              ? `Portfolio backup is older than 7 days (last exported ${lastBackup.slice(0, 10)}).`
              : 'No portfolio JSON backup exported yet from this browser.'}
          </p>
          <p className="text-[11px] opacity-90">
            Free hosting tiers and ephemeral containers reset local SQLite files on redeploy. Download a JSON backup to keep your holdings and transactions safe.
          </p>
          {errorMsg && <p className="text-[11px] text-rose-500 mt-1">{errorMsg}</p>}
        </div>
      </div>

      <button
        type="button"
        disabled={downloading}
        onClick={handleDownload}
        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white font-semibold whitespace-nowrap shrink-0 transition"
      >
        <Download className="w-3.5 h-3.5" />
        <span>{downloading ? 'Downloading…' : 'Download backup'}</span>
      </button>
    </div>
  );
};
