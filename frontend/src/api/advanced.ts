import { apiClient } from './client';
import type {
  AdvancedIndicatorsResponse,
  MarketContextResponse,
  MultiTimeframeResponse,
  SeasonalityResponse,
} from '../types/advanced';

export const getAdvancedIndicators = async (
  ticker: string,
  range = '1y',
  options?: {
    atrPeriod?: number;
    multiplier?: number;
    anchorDate?: string;
    swingWindow?: number;
  }
): Promise<AdvancedIndicatorsResponse> => {
  const { data } = await apiClient.get<AdvancedIndicatorsResponse>(
    `/stocks/${encodeURIComponent(ticker)}/advanced-indicators`,
    {
      params: {
        range,
        ...(options?.atrPeriod ? { atr_period: options.atrPeriod } : {}),
        ...(options?.multiplier ? { multiplier: options.multiplier } : {}),
        ...(options?.anchorDate ? { anchor_date: options.anchorDate } : {}),
        ...(options?.swingWindow ? { swing_window: options.swingWindow } : {}),
      },
    }
  );
  return data;
};

export const getMultiTimeframe = async (ticker: string): Promise<MultiTimeframeResponse> => {
  const { data } = await apiClient.get<MultiTimeframeResponse>(
    `/stocks/${encodeURIComponent(ticker)}/multi-timeframe`
  );
  return data;
};

export const getSeasonality = async (
  ticker: string,
  minSamples = 5
): Promise<SeasonalityResponse> => {
  const { data } = await apiClient.get<SeasonalityResponse>(
    `/stocks/${encodeURIComponent(ticker)}/seasonality`,
    { params: { min_samples: minSamples } }
  );
  return data;
};

export const getMarketContext = async (refresh = false): Promise<MarketContextResponse> => {
  const { data } = await apiClient.get<MarketContextResponse>('/market-context', {
    params: refresh ? { refresh: true } : undefined,
  });
  return data;
};
