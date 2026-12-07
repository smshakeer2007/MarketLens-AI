import type { AlertType } from '../types/alerts';

export const ALERT_TYPE_LABELS: Record<AlertType, string> = {
  price_above: 'Price Above',
  price_below: 'Price Below',
  signal_score_cross: 'Signal Score Crosses Threshold',
  rsi_cross: 'RSI(14) Crosses Level',
  golden_death_cross: 'Golden Cross / Death Cross',
  sma_cross: 'Price Crosses SMA 50 / 200',
  week52_high_touch: '52-Week High Touch',
  week52_low_touch: '52-Week Low Touch',
  earnings_dividend_within_days: 'Upcoming Earnings / Dividend Date',
};

export function getAlertEvaluationBasis(alertType: AlertType): {
  label: string;
  isCompletedBars: boolean;
} {
  if (
    alertType === 'signal_score_cross' ||
    alertType === 'rsi_cross' ||
    alertType === 'golden_death_cross' ||
    alertType === 'sma_cross'
  ) {
    return { label: 'Evaluated on completed daily bars', isCompletedBars: true };
  }
  if (alertType === 'earnings_dividend_within_days') {
    return { label: 'Calendar date', isCompletedBars: false };
  }
  return { label: 'Live price', isCompletedBars: false };
}

export function describeAlertCondition(
  alertType: AlertType,
  params: Record<string, unknown>
): string {
  switch (alertType) {
    case 'price_above':
      return `Price ≥ ${params.threshold}`;
    case 'price_below':
      return `Price ≤ ${params.threshold}`;
    case 'signal_score_cross':
      return `Signal Score crosses ${params.direction ?? 'up'} through ${params.threshold}`;
    case 'rsi_cross':
      return `RSI(14) crosses ${params.direction ?? 'down'} through ${params.level}`;
    case 'golden_death_cross':
      return params.cross_type === 'death_cross'
        ? 'Death Cross (SMA 50 below SMA 200)'
        : 'Golden Cross (SMA 50 above SMA 200)';
    case 'sma_cross':
      return `Price crosses ${params.direction === 'down' ? 'below' : 'above'} SMA ${params.sma_period ?? 50}`;
    case 'week52_high_touch':
      return `Within ${params.tolerance_pct ?? 1}% of 52W High`;
    case 'week52_low_touch':
      return `Within ${params.tolerance_pct ?? 1}% of 52W Low`;
    case 'earnings_dividend_within_days':
      return `${params.event_kind === 'dividend' ? 'Dividend' : 'Earnings'} date within ${params.days ?? 7} days`;
    default:
      return alertType;
  }
}

export function validateAlertForm(
  ticker: string,
  alertType: AlertType,
  params: Record<string, unknown>,
  cooldownMinutes: number
): string | null {
  const cleanTicker = ticker.trim().toUpperCase();
  if (!cleanTicker || !/^[A-Z0-9^][A-Z0-9&.\-]{0,19}$/.test(cleanTicker)) {
    return 'Enter a valid ticker symbol (e.g. AAPL, NRBBEARING.NS).';
  }
  if (Number.isNaN(cooldownMinutes) || cooldownMinutes < 0 || cooldownMinutes > 10080) {
    return 'Cooldown must be between 0 and 10080 minutes.';
  }
  if (alertType === 'price_above' || alertType === 'price_below') {
    const t = Number(params.threshold);
    if (Number.isNaN(t) || t <= 0) return 'Price threshold must be greater than 0.';
  } else if (alertType === 'signal_score_cross') {
    const t = Number(params.threshold);
    if (Number.isNaN(t) || t < -100 || t > 100) return 'Signal Score threshold must be between -100 and 100.';
  } else if (alertType === 'rsi_cross') {
    const l = Number(params.level);
    if (Number.isNaN(l) || l < 1 || l > 99) return 'RSI level must be between 1 and 99.';
  } else if (alertType === 'sma_cross') {
    const p = Number(params.sma_period);
    if (p !== 50 && p !== 200) return 'SMA period must be 50 or 200.';
  } else if (alertType === 'week52_high_touch' || alertType === 'week52_low_touch') {
    const tol = Number(params.tolerance_pct);
    if (Number.isNaN(tol) || tol < 0 || tol > 15) return 'Tolerance % must be between 0 and 15.';
  } else if (alertType === 'earnings_dividend_within_days') {
    const d = Number(params.days);
    if (Number.isNaN(d) || d < 1 || d > 60) return 'Window days must be between 1 and 60.';
  }
  return null;
}
