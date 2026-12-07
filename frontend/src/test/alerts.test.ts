import { describe, it, expect } from 'vitest';
import {
  ALERT_TYPE_LABELS,
  describeAlertCondition,
  validateAlertForm,
} from '../utils/alertsUtils';
import type { AlertType } from '../types/alerts';

describe('Phase 4 Alerts client validation & formatting', () => {
  it('defines labels for all 9 alert types', () => {
    const types: AlertType[] = [
      'price_above',
      'price_below',
      'signal_score_cross',
      'rsi_cross',
      'golden_death_cross',
      'sma_cross',
      'week52_high_touch',
      'week52_low_touch',
      'earnings_dividend_within_days',
    ];
    for (const t of types) {
      expect(ALERT_TYPE_LABELS[t]).toBeTruthy();
    }
  });

  it('describes alert conditions cleanly without buy/sell advice', () => {
    const d1 = describeAlertCondition('price_above', { threshold: 500 });
    const d2 = describeAlertCondition('signal_score_cross', { threshold: 25, direction: 'up' });
    const d3 = describeAlertCondition('golden_death_cross', { cross_type: 'golden_cross' });
    const d4 = describeAlertCondition('earnings_dividend_within_days', {
      event_kind: 'dividend',
      days: 7,
    });
    expect(d1).toContain('500');
    expect(d2).toContain('25');
    expect(d3).toContain('Golden Cross');
    expect(d4).toContain('Dividend');
    for (const d of [d1, d2, d3, d4]) {
      expect(d.toLowerCase()).not.toContain('buy');
      expect(d.toLowerCase()).not.toContain('sell');
    }
  });

  it('rejects invalid ticker, negative price, out-of-range RSI, and invalid SMA period', () => {
    expect(validateAlertForm('', 'price_above', { threshold: 100 }, 60)).toContain('valid ticker');
    expect(validateAlertForm('BAD TICK!', 'price_above', { threshold: 100 }, 60)).toContain(
      'valid ticker'
    );
    expect(validateAlertForm('AAPL', 'price_above', { threshold: 0 }, 60)).toContain(
      'greater than 0'
    );
    expect(validateAlertForm('AAPL', 'signal_score_cross', { threshold: 150, direction: 'up' }, 60)).toContain(
      '-100 and 100'
    );
    expect(validateAlertForm('AAPL', 'rsi_cross', { level: 0, direction: 'down' }, 60)).toContain(
      '1 and 99'
    );
    expect(validateAlertForm('AAPL', 'sma_cross', { sma_period: 100, direction: 'up' }, 60)).toContain(
      '50 or 200'
    );
    expect(validateAlertForm('AAPL', 'earnings_dividend_within_days', { event_kind: 'earnings', days: 99 }, 60)).toContain(
      '1 and 60'
    );
  });

  it('accepts valid alert form inputs', () => {
    expect(validateAlertForm('NRBBEARING.NS', 'price_above', { threshold: 450 }, 60)).toBeNull();
    expect(
      validateAlertForm('AAPL', 'signal_score_cross', { threshold: 20, direction: 'up' }, 30)
    ).toBeNull();
    expect(validateAlertForm('INFY.NS', 'week52_high_touch', { tolerance_pct: 1.5 }, 120)).toBeNull();
  });
});
