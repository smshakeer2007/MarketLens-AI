import type { CurrencyCode, TxType } from '../types/portfolio';

export function formatCurrencyAmount(
  val: number | null | undefined,
  currency: string
): string {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  const sym = currency === 'INR' ? '₹' : '$';
  const sign = val < 0 ? '-' : '';
  return `${sign}${sym}${Math.abs(val).toLocaleString(currency === 'INR' ? 'en-IN' : 'en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function validateTransactionForm(input: {
  ticker: string;
  tx_type: TxType;
  tx_date: string;
  quantity: number;
  price: number;
  fees: number;
}): string | null {
  const clean = input.ticker.trim().toUpperCase();
  if (!clean || !/^[A-Z0-9^][A-Z0-9&.\-]{0,19}$/.test(clean)) {
    return 'Enter a valid ticker symbol (e.g. NRBBEARING.NS, AAPL).';
  }
  if (!input.tx_date) return 'Select a transaction date.';
  const todayIso = new Date().toISOString().slice(0, 10);
  if (input.tx_date > todayIso) return 'Transaction date cannot be in the future.';
  if (Number.isNaN(input.quantity) || input.quantity <= 0) return 'Quantity must be positive.';
  if (Number.isNaN(input.price) || input.price <= 0) return 'Price must be positive.';
  if (Number.isNaN(input.fees) || input.fees < 0) return 'Fees cannot be negative.';
  return null;
}

export function switchTickerExchange(ticker: string, target: 'NS' | 'BO' | 'NONE'): { ticker: string; currency: CurrencyCode } {
  const base = ticker.trim().toUpperCase().replace(/\.(NS|BO)$/i, '');
  if (target === 'NS') return { ticker: `${base}.NS`, currency: 'INR' };
  if (target === 'BO') return { ticker: `${base}.BO`, currency: 'INR' };
  return { ticker: base, currency: 'USD' };
}

export function corrCellColor(v: number): string {
  if (v >= 0.75) return 'bg-rose-500/30 text-rose-900 dark:text-rose-200';
  if (v >= 0.4) return 'bg-amber-500/20 text-amber-900 dark:text-amber-200';
  if (v <= -0.2) return 'bg-emerald-500/25 text-emerald-900 dark:text-emerald-200';
  return 'bg-slate-100 dark:bg-slate-800/60 text-slate-700 dark:text-slate-300';
}
