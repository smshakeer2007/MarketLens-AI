import rawGlossary from '../data/glossary.json';
import type { GlossaryCategory, GlossaryEntry } from '../types/aiLayer';

export const GLOSSARY_ENTRIES: GlossaryEntry[] = rawGlossary as GlossaryEntry[];

export const GLOSSARY_MAP: Record<string, GlossaryEntry> = Object.fromEntries(
  GLOSSARY_ENTRIES.map((e) => [e.key, e])
);

const ALIAS_KEYS: Record<string, string> = {
  eps: 'eps_trailing',
  bb_percent_b: 'bb_envelope',
  vwap: 'anchored_vwap',
  supertrend_direction: 'supertrend',
  parabolic_sar_trend: 'parabolic_sar',
  ichimoku_cloud_state: 'ichimoku',
  ma_alignment_score: 'ma_alignment',
  rsi_score: 'rsi_momentum',
  macd_score: 'macd_convergence',
  adx_score: 'adx_trend_strength',
  bb_score: 'bb_envelope',
  pattern_score: 'candlestick_patterns',
};

export function getGlossaryEntry(key: string): GlossaryEntry | undefined {
  const normalized = ALIAS_KEYS[key] ?? key;
  return GLOSSARY_MAP[normalized];
}

export function getGlossaryTooltip(key: string): string {
  const entry = getGlossaryEntry(key);
  if (!entry) return '';
  return `${entry.short_name}: ${entry.explanation} ${entry.how_to_read} Caveat: ${entry.caveat}`;
}

export const GLOSSARY_CATEGORY_LABELS: Record<GlossaryCategory, string> = {
  core_indicator: 'Core Technical Indicators',
  advanced_indicator: 'Phase 6 Advanced Indicators',
  signal_score: 'Signal Score Components',
  fundamental_ratio: 'Fundamental Ratios',
  fundamental_score: 'Fundamental & Quality Scores',
};
