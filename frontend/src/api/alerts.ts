import { apiClient } from './client';
import type {
  AlertCheckNowResponse,
  AlertCreateRequest,
  AlertEventListResponse,
  AlertEventResponse,
  AlertResponse,
  AlertSchedulerStatusResponse,
  AlertUpdateRequest,
} from '../types/alerts';

export const getAlerts = async (status?: string): Promise<AlertResponse[]> => {
  const { data } = await apiClient.get<AlertResponse[]>('/alerts', {
    params: status ? { status } : undefined,
  });
  return data;
};

export const createAlert = async (req: AlertCreateRequest): Promise<AlertResponse> => {
  const { data } = await apiClient.post<AlertResponse>('/alerts', req);
  return data;
};

export const updateAlert = async (
  alertId: number,
  req: AlertUpdateRequest
): Promise<AlertResponse> => {
  const { data } = await apiClient.patch<AlertResponse>(`/alerts/${alertId}`, req);
  return data;
};

export const deleteAlert = async (alertId: number): Promise<{ deleted: boolean; id: number }> => {
  const { data } = await apiClient.delete<{ deleted: boolean; id: number }>(`/alerts/${alertId}`);
  return data;
};

export const getAlertEvents = async (
  unreadOnly = false,
  page = 1,
  pageSize = 25
): Promise<AlertEventListResponse> => {
  const { data } = await apiClient.get<AlertEventListResponse>('/alerts/events', {
    params: { unread_only: unreadOnly, page, page_size: pageSize },
  });
  return data;
};

export const markAlertEventRead = async (eventId: number): Promise<AlertEventResponse> => {
  const { data } = await apiClient.post<AlertEventResponse>(`/alerts/events/${eventId}/read`);
  return data;
};

export const markAllAlertEventsRead = async (): Promise<{ marked_read: number }> => {
  const { data } = await apiClient.post<{ marked_read: number }>('/alerts/events/read-all');
  return data;
};

export const getAlertsStatus = async (): Promise<AlertSchedulerStatusResponse> => {
  const { data } = await apiClient.get<AlertSchedulerStatusResponse>('/alerts/status');
  return data;
};

export const checkAlertsNow = async (
  ignoreMarketHours = true
): Promise<AlertCheckNowResponse> => {
  const { data } = await apiClient.post<AlertCheckNowResponse>('/alerts/check-now', {
    ignore_market_hours: ignoreMarketHours,
  });
  return data;
};
