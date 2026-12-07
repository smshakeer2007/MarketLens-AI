/**
 * Phase 4 Alerts TypeScript types.
 * Exact 1:1 canonical field names matching backend/app/schemas/alerts.py.
 */

export type AlertType =
  | 'price_above'
  | 'price_below'
  | 'signal_score_cross'
  | 'rsi_cross'
  | 'golden_death_cross'
  | 'sma_cross'
  | 'week52_high_touch'
  | 'week52_low_touch'
  | 'earnings_dividend_within_days';

export type AlertStatus = 'active' | 'paused' | 'triggered';

export interface AlertCreateRequest {
  ticker: string;
  alert_type: AlertType;
  params: Record<string, unknown>;
  cooldown_minutes: number;
  one_shot: boolean;
  note?: string | null;
}

export interface AlertUpdateRequest {
  status?: 'active' | 'paused';
  params?: Record<string, unknown>;
  cooldown_minutes?: number;
  one_shot?: boolean;
  note?: string | null;
}

export interface AlertResponse {
  id: number;
  ticker: string;
  alert_type: AlertType;
  params: Record<string, unknown>;
  status: AlertStatus;
  cooldown_minutes: number;
  one_shot: boolean;
  last_state: Record<string, unknown> | null;
  note: string | null;
  created_at: string;
  last_checked_at: string | null;
  last_triggered_at: string | null;
}

export interface AlertEventResponse {
  id: number;
  alert_id: number;
  ticker: string;
  alert_type: string;
  triggered_at: string;
  message: string;
  trigger_values: Record<string, unknown>;
  read: boolean;
  delivery_status: Record<string, unknown>;
}

export interface AlertEventListResponse {
  items: AlertEventResponse[];
  total: number;
  unread_count: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface AlertTickerError {
  ticker: string;
  reason: string;
}

export interface AlertCheckNowResponse {
  checked_at: string;
  alerts_checked: number;
  events_created: number;
  skipped_closed_markets: string[];
  errors: AlertTickerError[];
  events: AlertEventResponse[];
}

export interface DeliveryChannelStatus {
  in_app: boolean;
  telegram_configured: boolean;
  email_configured: boolean;
}

export interface AlertSchedulerStatusResponse {
  scheduler_enabled: boolean;
  scheduler_running: boolean;
  check_interval_minutes: number;
  last_cycle_at: string | null;
  next_cycle_at: string | null;
  last_cycle_alerts_checked: number;
  last_cycle_events_created: number;
  last_cycle_errors: AlertTickerError[];
  active_alerts_count: number;
  unread_events_count: number;
  channels: DeliveryChannelStatus;
  market_hours_note: string;
  disclaimer: string;
}
