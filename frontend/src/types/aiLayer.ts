/**
 * Phase 8 AI Layer & Central Glossary TypeScript types.
 * Exact 1:1 canonical field names matching backend/app/schemas/ai_layer.py.
 */

export interface FactItem {
  key: string;
  value: unknown;
  unit: string;
  as_of: string;
  reason?: string | null;
}

export interface NewsHeadlineItem {
  title: string;
  publisher: string;
  date: string;
  score: number;
  sentiment: string;
  scope: 'company' | 'market';
}

export interface FactsBundleResponse {
  ticker: string;
  as_of: string;
  is_provisional: boolean;
  facts: Record<string, FactItem>;
  news_headlines: NewsHeadlineItem[];
  missing_keys: string[];
  disclaimer: string;
}

export interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
}

export interface ChatRequest {
  question: string;
  history: ChatTurn[];
}

export interface ChatResponse {
  ticker: string;
  answer: string;
  mode: 'gemini' | 'fallback';
  cited_fact_keys: string[];
  unverified_numbers: string[];
  verification_warning: string;
  recommendation_filtered: boolean;
  fallback_reason: string;
  as_of: string;
  disclaimer: string;
}

export interface BullBearBullet {
  id: string;
  side: 'bullish' | 'bearish' | 'neutral';
  category: string;
  metric: string;
  value_display: string;
  rule: string;
  fact_keys: string[];
  text: string;
}

export interface BullBearResponse {
  ticker: string;
  as_of: string;
  is_provisional: boolean;
  bullish: BullBearBullet[];
  bearish: BullBearBullet[];
  neutral_or_unavailable: BullBearBullet[];
  paraphrased: boolean;
  paraphrase_mode?: 'gemini' | 'deterministic' | null;
  unverified_numbers: string[];
  verification_warning: string;
  disclaimer: string;
}

export interface NewsSentimentPoint {
  date: string;
  headline_count: number;
  positive_count: number;
  neutral_count: number;
  negative_count: number;
  avg_compound: number;
  company_specific_count: number;
  market_wide_count: number;
  company_avg_compound?: number | null;
  market_avg_compound?: number | null;
}

export interface NewsSentimentTrendResponse {
  ticker: string;
  days_collected: number;
  history: NewsSentimentPoint[];
  classification_heuristic_note: string;
  empty_state_note: string;
  disclaimer: string;
}

export type GlossaryCategory =
  | 'core_indicator'
  | 'advanced_indicator'
  | 'signal_score'
  | 'fundamental_ratio'
  | 'fundamental_score';

export interface GlossaryEntry {
  key: string;
  short_name: string;
  category: GlossaryCategory;
  explanation: string;
  how_to_read: string;
  caveat: string;
}
