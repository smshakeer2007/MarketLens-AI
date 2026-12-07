import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import backendGlossary from '../../../backend/app/data/glossary.json';
import {
  GLOSSARY_ENTRIES,
  GLOSSARY_MAP,
  getGlossaryEntry,
  getGlossaryTooltip,
} from '../utils/glossary';
import { ProvisionalBadge } from '../components/ProvisionalBadge';
import { SignalScoreGauge } from '../components/SignalScoreGauge';

describe('Phase 8 Central Glossary & Frontend Tooltips', () => {
  it('keeps frontend glossary.json synchronized with backend glossary.json', () => {
    expect(GLOSSARY_ENTRIES).toEqual(backendGlossary);
  });

  it('contains entries for every core indicator, Phase 6 overlay, Signal Score component, and fundamental ratio/score', () => {
    const requiredUiKeys = [
      // Core indicators
      'sma_20',
      'sma_50',
      'sma_200',
      'ema_20',
      'ema_50',
      'ema_200',
      'bollinger_bands',
      'rsi_14',
      'macd',
      'stochastic',
      'atr_14',
      'adx',
      'pivots',
      // Phase 6 advanced indicators
      'supertrend',
      'parabolic_sar',
      'ichimoku',
      'obv',
      'anchored_vwap',
      'rolling_vwap_20',
      'rolling_vwap_50',
      'fibonacci',
      'support_resistance',
      'relative_strength',
      // Signal Score & components
      'signal_score',
      'ma_alignment',
      'rsi_momentum',
      'macd_convergence',
      'adx_trend_strength',
      'bb_envelope',
      'candlestick_patterns',
      // Fundamentals ratios & scores
      'trailing_pe',
      'forward_pe',
      'price_to_book',
      'ev_ebitda',
      'roe',
      'roce',
      'debt_to_equity',
      'interest_coverage',
      'operating_margin',
      'net_margin',
      'eps_trailing',
      'dividend_yield',
      'current_ratio',
      'fundamental_score',
      'piotroski_f_score',
      'altman_z_score',
      'earnings_quality',
      'valuation_percentile',
    ];

    for (const key of requiredUiKeys) {
      const entry = GLOSSARY_MAP[key];
      expect(entry, `Missing glossary key: ${key}`).toBeDefined();
      expect(entry.short_name.length).toBeGreaterThan(2);
      expect(entry.explanation.length).toBeGreaterThan(15);
      expect(entry.how_to_read.length).toBeGreaterThan(15);
      expect(entry.caveat.length).toBeGreaterThan(10);
    }
  });

  it('resolves aliases and formats non-empty tooltips', () => {
    expect(getGlossaryEntry('eps')?.key).toBe('eps_trailing');
    expect(getGlossaryEntry('vwap')?.key).toBe('anchored_vwap');
    const tip = getGlossaryTooltip('roce');
    expect(tip).toContain('Return on Capital Employed');
    expect(tip).toContain('Caveat:');
    expect(getGlossaryTooltip('nonexistent_key_xyz')).toBe('');
  });
});

describe('Part A Provisional Intraday Badge', () => {
  it('renders Provisional (intraday) badge only when isProvisional is true', () => {
    const { rerender } = render(
      <ProvisionalBadge isProvisional={false} asOf="2026-12-07T08:00:00Z" />
    );
    expect(screen.queryByText(/Provisional/i)).toBeNull();

    rerender(<ProvisionalBadge isProvisional={true} asOf="2026-12-07T08:00:00Z" />);
    expect(screen.getByText(/Provisional \(intraday\)/i)).toBeInTheDocument();
  });

  it('displays Provisional (intraday) badge on SignalScoreGauge when provisional', () => {
    render(
      <SignalScoreGauge
        score={45.2}
        category="Bullish"
        isProvisional={true}
        asOf="2026-12-07T08:00:00Z"
      />
    );
    expect(screen.getByText(/\+45\.2/)).toBeInTheDocument();
    expect(screen.getByText(/Provisional \(intraday\)/i)).toBeInTheDocument();
  });
});
