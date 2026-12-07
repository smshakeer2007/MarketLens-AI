import { describe, it, expect, beforeEach } from 'vitest';
import {
  clearStoredAccessKey,
  getStoredAccessKey,
  setStoredAccessKey,
} from '../api/client';
import {
  corrCellColor,
  formatCurrencyAmount,
  switchTickerExchange,
  validateTransactionForm,
} from '../utils/portfolioUtils';

describe('Part A Access Key sessionStorage helpers', () => {
  beforeEach(() => {
    clearStoredAccessKey();
  });

  it('stores, retrieves, and clears key from sessionStorage', () => {
    expect(getStoredAccessKey()).toBe('');
    setStoredAccessKey('  my-secret-key  ');
    expect(getStoredAccessKey()).toBe('my-secret-key');
    clearStoredAccessKey();
    expect(getStoredAccessKey()).toBe('');
  });
});

describe('Phase 5 Portfolio client helpers & validation', () => {
  it('formats INR and USD separately without mixing currencies', () => {
    expect(formatCurrencyAmount(125000.5, 'INR')).toBe('₹1,25,000.50');
    expect(formatCurrencyAmount(-450.25, 'USD')).toBe('-$450.25');
    expect(formatCurrencyAmount(null, 'INR')).toBe('N/A');
  });

  it('validates transaction form strictly (no future date, positive qty/price)', () => {
    expect(
      validateTransactionForm({
        ticker: '',
        tx_type: 'buy',
        tx_date: '2025-05-01',
        quantity: 10,
        price: 100,
        fees: 0,
      })
    ).toContain('valid ticker');

    expect(
      validateTransactionForm({
        ticker: 'AAPL',
        tx_type: 'buy',
        tx_date: '2099-01-01',
        quantity: 10,
        price: 100,
        fees: 0,
      })
    ).toContain('future');

    expect(
      validateTransactionForm({
        ticker: 'AAPL',
        tx_type: 'buy',
        tx_date: '2025-05-01',
        quantity: 0,
        price: 100,
        fees: 0,
      })
    ).toContain('Quantity');

    expect(
      validateTransactionForm({
        ticker: 'NRBBEARING.NS',
        tx_type: 'buy',
        tx_date: '2025-05-01',
        quantity: 50,
        price: 320,
        fees: 25,
      })
    ).toBeNull();
  });

  it('switches broker ticker exchange suffixes cleanly', () => {
    expect(switchTickerExchange('HDFCBANK.NS', 'BO')).toEqual({
      ticker: 'HDFCBANK.BO',
      currency: 'INR',
    });
    expect(switchTickerExchange('INFY', 'NS')).toEqual({
      ticker: 'INFY.NS',
      currency: 'INR',
    });
    expect(switchTickerExchange('AAPL.NS', 'NONE')).toEqual({
      ticker: 'AAPL',
      currency: 'USD',
    });
  });

  it('classifies correlation heatmap cell colors', () => {
    expect(corrCellColor(0.85)).toContain('rose');
    expect(corrCellColor(-0.35)).toContain('emerald');
  });
});
