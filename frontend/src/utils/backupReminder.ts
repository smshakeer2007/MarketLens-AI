export const LAST_BACKUP_EXPORT_KEY = 'marketlens_last_backup_at';
export const BACKUP_REMINDER_DAYS = 7;

export function getLastBackupAt(): string | null {
  try {
    return window.localStorage.getItem(LAST_BACKUP_EXPORT_KEY);
  } catch {
    return null;
  }
}

export function recordBackupExport(isoTimestamp?: string): string {
  const ts = isoTimestamp || new Date().toISOString();
  try {
    window.localStorage.setItem(LAST_BACKUP_EXPORT_KEY, ts);
  } catch {
    // ignore restricted storage errors
  }
  return ts;
}

export function isBackupReminderDue(nowMs: number = Date.now(), maxAgeDays: number = BACKUP_REMINDER_DAYS): boolean {
  const raw = getLastBackupAt();
  if (!raw) return true;
  const parsed = Date.parse(raw);
  if (Number.isNaN(parsed)) return true;
  const ageMs = nowMs - parsed;
  return ageMs > maxAgeDays * 24 * 60 * 60 * 1000;
}
