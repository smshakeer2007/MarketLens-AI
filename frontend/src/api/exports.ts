import { apiClient } from './client';
import type { ScreenerQueryRequest } from '../types/screener';

function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function downloadScreenerExport(
  req: ScreenerQueryRequest,
  fmt: 'xlsx' | 'csv' = 'xlsx'
): Promise<void> {
  const resp = await apiClient.post(`/exports/screener?fmt=${fmt}`, req, { responseType: 'blob' });
  triggerDownload(resp.data, `screener_${req.universe}.${fmt}`);
}

export async function downloadBacktestExport(
  ticker: string,
  trades: Array<Record<string, unknown>>,
  monthlyReturns: Array<Record<string, unknown>>,
  fmt: 'xlsx' | 'csv' = 'xlsx'
): Promise<void> {
  const resp = await apiClient.post(
    `/exports/backtest?fmt=${fmt}`,
    { ticker, trades, monthly_returns: monthlyReturns },
    { responseType: 'blob' }
  );
  triggerDownload(resp.data, `backtest_${ticker}.${fmt}`);
}

export async function downloadPortfolioExport(
  fmt: 'xlsx' | 'csv' = 'xlsx',
  baseCurrency?: 'INR' | 'USD'
): Promise<void> {
  const resp = await apiClient.get(`/exports/portfolio`, {
    params: { fmt, base_currency: baseCurrency },
    responseType: 'blob',
  });
  triggerDownload(resp.data, `marketlens_portfolio.${fmt}`);
}

export async function downloadFundamentalsExport(
  ticker: string,
  fmt: 'xlsx' | 'csv' = 'xlsx'
): Promise<void> {
  const resp = await apiClient.get(`/exports/fundamentals/${encodeURIComponent(ticker)}`, {
    params: { fmt },
    responseType: 'blob',
  });
  triggerDownload(resp.data, `fundamentals_${ticker}.${fmt}`);
}
