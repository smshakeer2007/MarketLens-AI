import { apiClient } from './client';
import type {
  ScreenerFieldSpec,
  ScreenerNLResponse,
  ScreenerPreset,
  ScreenerQueryRequest,
  ScreenerQueryResponse,
  ScreenerStatusResponse,
  ScreenerUniverseInfo,
} from '../types/screener';

export const getScreenerUniverses = async (): Promise<ScreenerUniverseInfo[]> => {
  const { data } = await apiClient.get<ScreenerUniverseInfo[]>('/screener/universes');
  return data;
};

export const getScreenerPresets = async (): Promise<ScreenerPreset[]> => {
  const { data } = await apiClient.get<ScreenerPreset[]>('/screener/presets');
  return data;
};

export const getScreenerFields = async (): Promise<ScreenerFieldSpec[]> => {
  const { data } = await apiClient.get<ScreenerFieldSpec[]>('/screener/fields');
  return data;
};

export const runScreenerQuery = async (
  req: ScreenerQueryRequest
): Promise<ScreenerQueryResponse> => {
  const { data } = await apiClient.post<ScreenerQueryResponse>('/screener', req);
  return data;
};

export const refreshScreener = async (universe: string): Promise<ScreenerStatusResponse> => {
  const { data } = await apiClient.post<ScreenerStatusResponse>('/screener/refresh', { universe });
  return data;
};

export const getScreenerStatus = async (universe: string): Promise<ScreenerStatusResponse> => {
  const { data } = await apiClient.get<ScreenerStatusResponse>('/screener/status', {
    params: { universe },
  });
  return data;
};

export const parseScreenerNL = async (query: string): Promise<ScreenerNLResponse> => {
  const { data } = await apiClient.post<ScreenerNLResponse>('/screener/parse-nl', { query });
  return data;
};
