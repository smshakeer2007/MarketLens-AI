// Phase 2 API client functions — peers, sector heatmap, RS, fundamentals compare.
import { apiClient } from './client';
import type {
  PeerListResponse,
  SectorHeatmapResponse,
  RelativeStrengthResponse,
  FundamentalsCompareResponse,
} from '../types/phase2';

export const getPeers = async (
  ticker: string,
  sector?: string | null,
  industry?: string | null,
): Promise<PeerListResponse> => {
  const params: Record<string, string> = {};
  if (sector) params.sector = sector;
  if (industry) params.industry = industry;
  const res = await apiClient.get<PeerListResponse>(`/peers/${encodeURIComponent(ticker)}`, { params });
  return res.data;
};

export const getSectorHeatmap = async (): Promise<SectorHeatmapResponse> => {
  const res = await apiClient.get<SectorHeatmapResponse>('/sectors/heatmap');
  return res.data;
};

export const getRelativeStrength = async (
  ticker: string,
  sector?: string | null,
  period: string = '1y',
): Promise<RelativeStrengthResponse> => {
  const params: Record<string, string> = { period };
  if (sector) params.sector = sector;
  const res = await apiClient.get<RelativeStrengthResponse>(
    `/stocks/${encodeURIComponent(ticker)}/relative-strength`,
    { params },
  );
  return res.data;
};

export const compareFundamentals = async (
  tickers: string[],
): Promise<FundamentalsCompareResponse> => {
  const res = await apiClient.post<FundamentalsCompareResponse>(
    '/compare/fundamentals',
    tickers,
  );
  return res.data;
};
