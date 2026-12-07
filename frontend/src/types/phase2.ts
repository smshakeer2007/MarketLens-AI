// Phase 2 TypeScript types — all canonical, no duplicate aliases.

// ── Peer map ──────────────────────────────────────────────────────────────────
export interface PeerListResponse {
  ticker: string;
  sector: string | null;
  industry: string | null;
  peers: string[];
  source: 'curated' | 'user_added' | 'none';
  note: string;
}

// ── Sector heatmap ───────────────────────────────────────────────────────────
export interface SectorHeatmapRow {
  ticker: string;
  label: string;
  sector: string;
  returns: {
    '1M': number | null;
    '3M': number | null;
    '6M': number | null;
    '1Y': number | null;
  };
  has_data: boolean;
}

export interface SectorHeatmapResponse {
  india: SectorHeatmapRow[];
  us: SectorHeatmapRow[];
  last_refreshed: string;
  disclaimer: string;
}

// ── Relative strength ─────────────────────────────────────────────────────────
export interface RSPoint {
  date: string;
  rs: number;
}

export interface RelativeStrengthResponse {
  ticker: string;
  benchmark: string;
  sector_index: string | null;
  period: string;
  rs_vs_benchmark: RSPoint[];
  rs_vs_sector: RSPoint[];
  latest_rs_vs_benchmark: number | null;
  latest_rs_vs_sector: number | null;
  summary: string;
  last_refreshed: string;
}

// ── Fundamentals comparison table ─────────────────────────────────────────────
export interface FundamentalCompCell {
  value: number | null;
  display: string;
  status: 'good' | 'neutral' | 'poor' | 'not_applicable' | 'unavailable' | 'available';
  note: string;
}

export interface FundamentalCompRow {
  ticker: string;
  company_name: string;
  sector: string | null;
  is_financial_sector: boolean;
  trailing_pe:       FundamentalCompCell;
  forward_pe:        FundamentalCompCell;
  pb_ratio:          FundamentalCompCell;
  ev_ebitda:         FundamentalCompCell;
  roe:               FundamentalCompCell;
  roce:              FundamentalCompCell;
  net_margin:        FundamentalCompCell;
  gross_margin:      FundamentalCompCell;
  revenue_growth:    FundamentalCompCell;
  eps_growth:        FundamentalCompCell;
  de_ratio:          FundamentalCompCell;
  current_ratio:     FundamentalCompCell;
  piotroski_score:   FundamentalCompCell;
  fundamental_score: FundamentalCompCell;
  last_refreshed: string;
  data_source: string;
}

export interface FundamentalsCompareResponse {
  tickers: string[];
  rows: FundamentalCompRow[];
  last_refreshed: string;
  disclaimer: string;
}
