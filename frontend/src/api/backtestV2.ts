import { apiClient } from './client';
import type { BacktestResponse } from '../types';
import type {
  BacktestRequestV2,
  BasketBacktestRequest,
  BasketBacktestResponse,
  MonteCarloRequest,
  MonteCarloResponse,
  SweepRequest,
  SweepResponse,
  WalkForwardRequest,
  WalkForwardResponse,
} from '../types/backtestV2';

export const runBacktestV2 = async (req: BacktestRequestV2): Promise<BacktestResponse> => {
  const { data } = await apiClient.post<BacktestResponse>('/backtest', req);
  return data;
};

export const runWalkForward = async (req: WalkForwardRequest): Promise<WalkForwardResponse> => {
  const { data } = await apiClient.post<WalkForwardResponse>('/backtest/walk-forward', req);
  return data;
};

export const runParameterSweep = async (req: SweepRequest): Promise<SweepResponse> => {
  const { data } = await apiClient.post<SweepResponse>('/backtest/sweep', req);
  return data;
};

export const runMonteCarlo = async (req: MonteCarloRequest): Promise<MonteCarloResponse> => {
  const { data } = await apiClient.post<MonteCarloResponse>('/backtest/monte-carlo', req);
  return data;
};

export const runBasketBacktest = async (
  req: BasketBacktestRequest
): Promise<BasketBacktestResponse> => {
  const { data } = await apiClient.post<BasketBacktestResponse>('/backtest/basket', req);
  return data;
};

export const getBasketBacktestStatus = async (jobId: string): Promise<BasketBacktestResponse> => {
  const { data } = await apiClient.get<BasketBacktestResponse>(
    `/backtest/basket/status/${encodeURIComponent(jobId)}`
  );
  return data;
};
