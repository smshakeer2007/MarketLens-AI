/**
 * MarketLens AI - Currency and Number Formatting Utilities
 * Multi-market support: Indian Rupee (₹) for NSE/BSE (.NS/.BO) and US Dollar ($).
 */

export const isIndianTicker = (ticker?: string | null): boolean => {
  if (!ticker) return false;
  const clean = ticker.trim().toUpperCase();
  return (
    clean.endsWith('.NS') ||
    clean.endsWith('.BO') ||
    clean === '^NSEI' ||
    clean === '^BSESN' ||
    clean === 'NIFTY' ||
    clean === 'SENSEX'
  );
};

export const getCurrencySymbol = (currency?: string | null, ticker?: string | null): string => {
  if (currency === 'INR' || isIndianTicker(ticker)) {
    return '₹';
  }
  return '$';
};

export const formatPrice = (
  price: number | null | undefined,
  currency?: string | null,
  ticker?: string | null,
  decimals: number = 2
): string => {
  if (price === null || price === undefined || isNaN(price)) {
    return '---';
  }
  const sym = getCurrencySymbol(currency, ticker);
  return `${sym}${price.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
};

export const formatPnL = (
  pnl: number | null | undefined,
  currency?: string | null,
  ticker?: string | null,
  decimals: number = 2
): { text: string; isPositive: boolean; raw: number } => {
  if (pnl === null || pnl === undefined || isNaN(pnl)) {
    return { text: '---', isPositive: true, raw: 0 };
  }
  const sym = getCurrencySymbol(currency, ticker);
  const isPositive = pnl >= 0;
  const absFormatted = Math.abs(pnl).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  const text = `${isPositive ? '+' : '-'}${sym}${absFormatted}`;
  return { text, isPositive, raw: pnl };
};

export const formatMarketCap = (
  cap?: number | null,
  currency?: string | null,
  ticker?: string | null
): string => {
  if (!cap || isNaN(cap)) return 'N/A';
  const sym = getCurrencySymbol(currency, ticker);

  if (sym === '₹') {
    if (cap >= 1e7) {
      return `₹${(cap / 1e7).toFixed(2)} Cr`;
    }
    if (cap >= 1e5) {
      return `₹${(cap / 1e5).toFixed(2)} L`;
    }
    return `₹${cap.toLocaleString()}`;
  }

  if (cap >= 1e12) return `$${(cap / 1e12).toFixed(2)}T`;
  if (cap >= 1e9) return `$${(cap / 1e9).toFixed(2)}B`;
  if (cap >= 1e6) return `$${(cap / 1e6).toFixed(2)}M`;
  return `$${cap.toLocaleString()}`;
};
