import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { NotFoundPage } from '../pages/NotFoundPage';
import { StaleDataBanner } from '../components/StaleDataBanner';
import { getAlertEvaluationBasis } from '../utils/alertsUtils';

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
});
