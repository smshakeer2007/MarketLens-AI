import { apiClient } from './client';
import type {
  BullBearResponse,
  ChatRequest,
  ChatResponse,
  FactsBundleResponse,
  GlossaryEntry,
  NewsSentimentTrendResponse,
} from '../types/aiLayer';

export const aiLayerApi = {
  getFactsBundle: async (ticker: string, refresh = false): Promise<FactsBundleResponse> => {
    const { data } = await apiClient.get<FactsBundleResponse>(
      `/stocks/${encodeURIComponent(ticker)}/facts`,
      { params: { refresh } }
    );
    return data;
  },

  chatAboutStock: async (ticker: string, payload: ChatRequest): Promise<ChatResponse> => {
    const { data } = await apiClient.post<ChatResponse>(
      `/stocks/${encodeURIComponent(ticker)}/chat`,
      payload
    );
    return data;
  },

  getBullBear: async (ticker: string, paraphrase = false): Promise<BullBearResponse> => {
    const { data } = await apiClient.get<BullBearResponse>(
      `/stocks/${encodeURIComponent(ticker)}/bull-bear`,
      { params: { paraphrase } }
    );
    return data;
  },

  getSentimentTrend: async (ticker: string, days = 90): Promise<NewsSentimentTrendResponse> => {
    const { data } = await apiClient.get<NewsSentimentTrendResponse>(
      `/stocks/${encodeURIComponent(ticker)}/sentiment-trend`,
      { params: { days } }
    );
    return data;
  },

  getGlossary: async (): Promise<GlossaryEntry[]> => {
    const { data } = await apiClient.get<GlossaryEntry[]>('/glossary');
    return data;
  },
};
