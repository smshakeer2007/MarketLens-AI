import { apiClient } from './client';
import type {
  BackupHolding,
  CsvCommitResponse,
  CsvCommitRow,
  CsvPreviewResponse,
  CurrencyCode,
  PortfolioAllocationResponse,
  PortfolioExportPayload,
  PortfolioImportResponse,
  PortfolioOptimizeResponse,
  PortfolioRiskResponse,
  PortfolioSummaryResponse,
  PortfolioTransactionResponse,
  TransactionCreateRequest,
} from '../types/portfolio';

export const getPortfolioSummary = async (
  baseCurrency?: CurrencyCode | null
): Promise<PortfolioSummaryResponse> => {
  const { data } = await apiClient.get<PortfolioSummaryResponse>('/portfolio', {
    params: baseCurrency ? { base_currency: baseCurrency } : undefined,
  });
  return data;
};

export const addPortfolioTransaction = async (
  req: TransactionCreateRequest
): Promise<PortfolioTransactionResponse> => {
  const { data } = await apiClient.post<PortfolioTransactionResponse>('/portfolio/transactions', req);
  return data;
};

export const deletePortfolioTransaction = async (txId: number): Promise<{ deleted: boolean }> => {
  const { data } = await apiClient.delete<{ deleted: boolean }>(`/portfolio/transactions/${txId}`);
  return data;
};

export const deletePortfolioHolding = async (holdingId: number): Promise<{ deleted: boolean }> => {
  const { data } = await apiClient.delete<{ deleted: boolean }>(`/portfolio/holdings/${holdingId}`);
  return data;
};

export const getPortfolioRisk = async (
  lookback: '6mo' | '1y' | '3y' = '1y',
  baseCurrency?: CurrencyCode | null
): Promise<PortfolioRiskResponse> => {
  const { data } = await apiClient.get<PortfolioRiskResponse>('/portfolio/risk', {
    params: {
      lookback,
      ...(baseCurrency ? { base_currency: baseCurrency } : {}),
    },
  });
  return data;
};

export const getPortfolioAllocation = async (
  stockThreshold = 25,
  sectorThreshold = 40,
  baseCurrency?: CurrencyCode | null
): Promise<PortfolioAllocationResponse> => {
  const { data } = await apiClient.get<PortfolioAllocationResponse>('/portfolio/allocation', {
    params: {
      stock_threshold: stockThreshold,
      sector_threshold: sectorThreshold,
      ...(baseCurrency ? { base_currency: baseCurrency } : {}),
    },
  });
  return data;
};

export const getPortfolioOptimize = async (
  lookback: '6mo' | '1y' | '3y' = '1y',
  maxWeight = 0.3,
  baseCurrency?: CurrencyCode | null
): Promise<PortfolioOptimizeResponse> => {
  const { data } = await apiClient.get<PortfolioOptimizeResponse>('/portfolio/optimize', {
    params: {
      lookback,
      max_weight: maxWeight,
      ...(baseCurrency ? { base_currency: baseCurrency } : {}),
    },
  });
  return data;
};

export const previewPortfolioCsv = async (
  csvText: string,
  defaultExchange: 'NS' | 'BO' | 'NONE' = 'NS',
  columnMapping?: Record<string, string | null>
): Promise<CsvPreviewResponse> => {
  const { data } = await apiClient.post<CsvPreviewResponse>('/portfolio/import/preview', {
    csv_text: csvText,
    default_exchange: defaultExchange,
    ...(columnMapping ? { column_mapping: columnMapping } : {}),
  });
  return data;
};

export const commitPortfolioCsv = async (
  importDate: string,
  rows: CsvCommitRow[],
  skipDuplicates = true
): Promise<CsvCommitResponse> => {
  const { data } = await apiClient.post<CsvCommitResponse>('/portfolio/import/commit', {
    import_date: importDate,
    rows,
    skip_duplicates: skipDuplicates,
  });
  return data;
};

export const exportPortfolioBackup = async (): Promise<PortfolioExportPayload> => {
  const { data } = await apiClient.get<PortfolioExportPayload>('/portfolio/export');
  return data;
};

export const importPortfolioBackup = async (
  mode: 'replace' | 'merge',
  holdings: BackupHolding[],
  confirmReplace = false
): Promise<PortfolioImportResponse> => {
  const { data } = await apiClient.post<PortfolioImportResponse>('/portfolio/import', {
    mode,
    holdings,
    confirm_replace: confirmReplace,
  });
  return data;
};
