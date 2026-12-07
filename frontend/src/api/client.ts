import axios from 'axios';
import type {
  StockSearchItem,
  TickerInfo,
  StockHistoryResponse,
  IndicatorsResponse,
  TrendResponse,
  PredictResponse,
  StockSentimentResponse,
  StockInsightsResponse,
  CompareResponse,
  BacktestResponse,
  WatchlistItemResponse,
  WatchlistAddRequest,
  StockFundamentalsResponse,
} from '../types';

const _configuredBaseUrl =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ||
  (import.meta.env.VITE_API_URL as string | undefined)?.trim() ||
  '';

export const API_CONFIG_ERROR: string | null =
  !_configuredBaseUrl && import.meta.env.PROD && import.meta.env.MODE !== 'test'
    ? 'Backend URL not configured: set VITE_API_BASE_URL before building for production.'
    : null;

const API_BASE_URL = _configuredBaseUrl || 'http://localhost:8000/api/v1';

export const ACCESS_KEY_STORAGE_KEY = 'marketlens_access_key';
export const ACCESS_KEY_REQUIRED_EVENT = 'marketlens:access-key-required';

export const getStoredAccessKey = (): string => {
  try {
    return sessionStorage.getItem(ACCESS_KEY_STORAGE_KEY) || '';
  } catch {
    return '';
  }
};

export const setStoredAccessKey = (key: string): void => {
  try {
    sessionStorage.setItem(ACCESS_KEY_STORAGE_KEY, key.trim());
  } catch {
    // ignore storage errors in restricted environments
  }
};

export const clearStoredAccessKey = (): void => {
  try {
    sessionStorage.removeItem(ACCESS_KEY_STORAGE_KEY);
  } catch {
    // ignore
  }
};

const isPrivateEndpoint = (url?: string): boolean => {
  if (!url) return false;
  return (
    url.startsWith('/alerts') ||
    url.startsWith('/portfolio') ||
    url.startsWith('/admin') ||
    url.startsWith('/screener/refresh') ||
    url.startsWith('/exports/portfolio')
  );
};

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 90000, // 90 seconds to allow Render cold start spin-up
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.request.use((config) => {
  if (isPrivateEndpoint(config.url)) {
    const key = getStoredAccessKey();
    if (key) {
      config.headers = config.headers || {};
      config.headers['X-Access-Key'] = key;
    }
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error?.response?.status === 401 && isPrivateEndpoint(error?.config?.url)) {
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent(ACCESS_KEY_REQUIRED_EVENT));
      }
    }
    return Promise.reject(error);
  }
);

export const pingBackend = async (): Promise<boolean> => {
  try {
    const rootUrl = API_BASE_URL.replace(/\/api\/v1\/?$/, '');
    await axios.get(`${rootUrl}/health`, { timeout: 15000 });
    return true;
  } catch {
    return false;
  }
};

export const searchStocks = async (query: string): Promise<StockSearchItem[]> => {
  if (!query || query.trim().length === 0) return [];
  const response = await apiClient.get<StockSearchItem[]>('/stocks/search', {
    params: { q: query },
  });
  return response.data;
};

export const getStockInfo = async (ticker: string): Promise<TickerInfo> => {
  const response = await apiClient.get<TickerInfo>(`/stocks/${encodeURIComponent(ticker)}/info`);
  return response.data;
};

export const getStockHistory = async (
  ticker: string,
  range: string = '1y',
  interval: string = '1d'
): Promise<StockHistoryResponse> => {
  const response = await apiClient.get<StockHistoryResponse>(
    `/stocks/${encodeURIComponent(ticker)}/history`,
    { params: { range, interval } }
  );
  return response.data;
};

export const getStockIndicators = async (
  ticker: string,
  range: string = '1y'
): Promise<IndicatorsResponse> => {
  const response = await apiClient.get<IndicatorsResponse>(
    `/stocks/${encodeURIComponent(ticker)}/indicators`,
    { params: { range } }
  );
  return response.data;
};

export const getStockTrend = async (
  ticker: string,
  range: string = '1y'
): Promise<TrendResponse> => {
  const response = await apiClient.get<TrendResponse>(
    `/stocks/${encodeURIComponent(ticker)}/trend`,
    { params: { range } }
  );
  return response.data;
};

export const predictStockPrice = async (
  ticker: string,
  model: string = 'random_forest',
  horizon: number = 7
): Promise<PredictResponse> => {
  const response = await apiClient.post<PredictResponse>(
    `/stocks/${encodeURIComponent(ticker)}/predict`,
    { model, horizon }
  );
  return response.data;
};

export const getStockSentiment = async (ticker: string): Promise<StockSentimentResponse> => {
  const response = await apiClient.get<StockSentimentResponse>(
    `/stocks/${encodeURIComponent(ticker)}/sentiment`
  );
  return response.data;
};

export const getStockInsights = async (ticker: string): Promise<StockInsightsResponse> => {
  const response = await apiClient.get<StockInsightsResponse>(
    `/stocks/${encodeURIComponent(ticker)}/insights`
  );
  return response.data;
};

// Phase 6 API endpoints
export const compareStocks = async (
  tickers: string[],
  range: string = '1y'
): Promise<CompareResponse> => {
  const response = await apiClient.post<CompareResponse>('/compare', {
    tickers,
    range,
  });
  return response.data;
};

export const runBacktest = async (params: {
  ticker: string;
  strategy?: string;
  range?: string;
  initial_capital?: number;
  buy_threshold?: number;
  sell_threshold?: number;
  commission_pct?: number;
  cost_model?: 'standard' | 'india_realistic';
}): Promise<BacktestResponse> => {
  const response = await apiClient.post<BacktestResponse>('/backtest', params);
  return response.data;
};

export const getWatchlist = async (): Promise<WatchlistItemResponse[]> => {
  const response = await apiClient.get<WatchlistItemResponse[]>('/watchlist');
  return response.data;
};

export const addToWatchlist = async (data: WatchlistAddRequest): Promise<WatchlistItemResponse> => {
  const response = await apiClient.post<WatchlistItemResponse>('/watchlist', data);
  return response.data;
};

export const removeFromWatchlist = async (ticker: string): Promise<{ message: string }> => {
  const response = await apiClient.delete<{ message: string }>(
    `/watchlist/${encodeURIComponent(ticker)}`
  );
  return response.data;
};

export const getStockFundamentals = async (ticker: string): Promise<StockFundamentalsResponse> => {
  const response = await apiClient.get<StockFundamentalsResponse>(
    `/stocks/${encodeURIComponent(ticker)}/fundamentals`
  );
  return response.data;
};



