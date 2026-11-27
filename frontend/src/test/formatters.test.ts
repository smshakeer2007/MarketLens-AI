import { describe, it, expect } from 'vitest';
import {
  isIndianTicker,
  getCurrencySymbol,
  formatPrice,
  formatPnL,
  formatMarketCap,
} from '../utils/formatters';

describe('Currency and Market Formatters', () => {
  it('correctly identifies Indian tickers (.NS, .BO, indices)', () => {
    expect(isIndianTicker('RELIANCE.NS')).toBe(true);
    expect(isIndianTicker('NRBBEARING.BO')).toBe(true);
    expect(isIndianTicker('^NSEI')).toBe(true);
    expect(isIndianTicker('NIFTY')).toBe(true);
    expect(isIndianTicker('AAPL')).toBe(false);
    expect(isIndianTicker('TSLA')).toBe(false);
    expect(isIndianTicker('SPY')).toBe(false);
  });

  it('resolves correct currency symbols (₹ for India, $ for US)', () => {
    expect(getCurrencySymbol('INR', 'RELIANCE.NS')).toBe('₹');
    expect(getCurrencySymbol(undefined, 'NRBBEARING.NS')).toBe('₹');
    expect(getCurrencySymbol(undefined, 'TATAMOTORS.BO')).toBe('₹');
    expect(getCurrencySymbol('USD', 'AAPL')).toBe('$');
    expect(getCurrencySymbol(undefined, 'AAPL')).toBe('$');
  });

  it('formats stock prices with market-aware currency prefix', () => {
    expect(formatPrice(431.1, undefined, 'NRBBEARING.NS')).toBe('₹431.10');
    expect(formatPrice(2450.75, undefined, 'RELIANCE.NS')).toBe('₹2,450.75');
    expect(formatPrice(235.5, undefined, 'AAPL')).toBe('$235.50');
    expect(formatPrice(null, undefined, 'AAPL')).toBe('---');
  });

  it('formats PnL values with accurate sign and currency', () => {
    const gain = formatPnL(1250.5, undefined, 'RELIANCE.NS');
    expect(gain.isPositive).toBe(true);
    expect(gain.text).toBe('+₹1,250.50');

    const loss = formatPnL(-450.0, undefined, 'RELIANCE.NS');
    expect(loss.isPositive).toBe(false);
    expect(loss.text).toBe('-₹450.00');

    const usGain = formatPnL(500, undefined, 'AAPL');
    expect(usGain.isPositive).toBe(true);
    expect(usGain.text).toBe('+$500.00');
  });

  it('formats market cap into Crores/Lakhs for Indian stocks and Billions/Trillions for US stocks', () => {
    // 10 Crore = 100,000,000
    expect(formatMarketCap(100000000, undefined, 'RELIANCE.NS')).toBe('₹10.00 Cr');
    // 50 Lakh = 5,000,000
    expect(formatMarketCap(5000000, undefined, 'TATAMOTORS.NS')).toBe('₹50.00 L');
    // US 3 Trillion
    expect(formatMarketCap(3e12, undefined, 'AAPL')).toBe('$3.00T');
    // US 500 Billion
    expect(formatMarketCap(5e11, undefined, 'TSLA')).toBe('$500.00B');
  });
});
