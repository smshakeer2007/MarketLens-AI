import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { NotFoundPage } from '../pages/NotFoundPage';
import { StaleDataBanner } from '../components/StaleDataBanner';
import { BackupReminderBanner } from '../components/BackupReminderBanner';
import { getAlertEvaluationBasis } from '../utils/alertsUtils';
import {
  LAST_BACKUP_EXPORT_KEY,
  isBackupReminderDue,
  recordBackupExport,
} from '../utils/backupReminder';

function ExplodingComponent(): never {
  throw new Error('Simulated UI crash');
}

describe('Phase 9 Frontend Polish & Part A Alert Basis', () => {
  it('ErrorBoundary catches crashes and renders retry button', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    render(
      <ErrorBoundary>
        <ExplodingComponent />
      </ErrorBoundary>
    );
    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.getByText(/Something went wrong/i)).toBeInTheDocument();
    expect(screen.getByText(/Simulated UI crash/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Retry/i })).toBeInTheDocument();
    spy.mockRestore();
  });

  it('NotFoundPage renders 404 message and links', () => {
    render(
      <MemoryRouter>
        <NotFoundPage />
      </MemoryRouter>
    );
    expect(screen.getByText(/404 — Page Not Found/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Go to Stock Dashboard/i })).toBeInTheDocument();
  });

  it('StaleDataBanner renders timestamp only when isStale is true', () => {
    const { rerender } = render(<StaleDataBanner isStale={false} asOf="2026-12-07T08:00:00Z" />);
    expect(screen.queryByText(/Stale cached data/i)).toBeNull();

    rerender(<StaleDataBanner isStale={true} asOf="2026-12-07T08:00:00Z" />);
    expect(screen.getByText(/Stale cached data shown/i)).toBeInTheDocument();
    expect(screen.getByText(/2026-12-07T08:00:00Z/)).toBeInTheDocument();
  });

  it('getAlertEvaluationBasis distinguishes completed daily bars vs live price', () => {
    expect(getAlertEvaluationBasis('signal_score_cross').isCompletedBars).toBe(true);
    expect(getAlertEvaluationBasis('rsi_cross').isCompletedBars).toBe(true);
    expect(getAlertEvaluationBasis('golden_death_cross').isCompletedBars).toBe(true);
    expect(getAlertEvaluationBasis('sma_cross').isCompletedBars).toBe(true);
    expect(getAlertEvaluationBasis('price_above').isCompletedBars).toBe(false);
    expect(getAlertEvaluationBasis('price_above').label).toBe('Live price');
    expect(getAlertEvaluationBasis('week52_high_touch').label).toBe('Live price');
  });

  it('tracks 7-day backup reminder in localStorage and renders BackupReminderBanner when due', () => {
    window.localStorage.clear();
    expect(isBackupReminderDue()).toBe(true);

    const oldIso = new Date(Date.now() - 8 * 24 * 60 * 60 * 1000).toISOString();
    window.localStorage.setItem(LAST_BACKUP_EXPORT_KEY, oldIso);
    expect(isBackupReminderDue()).toBe(true);

    const { rerender } = render(<BackupReminderBanner />);
    expect(screen.getByRole('button', { name: /Download backup/i })).toBeInTheDocument();

    recordBackupExport();
    expect(isBackupReminderDue()).toBe(false);

    // Unmount/remount fresh component after backup recorded -> hidden
    rerender(<div />);
    render(<BackupReminderBanner />);
    expect(screen.queryByRole('button', { name: /Download backup/i })).toBeNull();
  });
});
