from pydantic import BaseModel
from typing import List, Dict, Optional

class RatioItem(BaseModel):
    key: str = ""
    name: str
    category: str  # "valuation", "profitability", "solvency", "efficiency"
    value: Optional[float] = None
    display_value: str = "N/A"
    unit: str = ""
    description: str
    benchmark: Optional[str] = None
    benchmark_range: Optional[str] = None
    status: str = "available"  # "good", "neutral", "poor", "not_applicable", "available"
    status_message: Optional[str] = None
    is_applicable: bool = True

class AnnualFinancialTrend(BaseModel):
    year: str
    revenue: Optional[float] = None
    operating_income: Optional[float] = None
    net_income: Optional[float] = None
    gross_profit: Optional[float] = None
    operating_profit: Optional[float] = None
    gross_margin_pct: Optional[float] = None
    operating_margin_pct: Optional[float] = None
    net_margin_pct: Optional[float] = None
    diluted_eps: Optional[float] = None
    operating_cash_flow: Optional[float] = None
    free_cash_flow: Optional[float] = None

class QuarterlyFinancialTrend(BaseModel):
    quarter: str
    revenue: Optional[float] = None
    net_income: Optional[float] = None
    diluted_eps: Optional[float] = None
    yoy_revenue_growth_pct: Optional[float] = None
    qoq_revenue_growth_pct: Optional[float] = None
    yoy_net_income_growth_pct: Optional[float] = None
    qoq_net_income_growth_pct: Optional[float] = None

class PiotroskiSignal(BaseModel):
    id: str = ""
    name: str
    category: str = ""  # "Profitability", "Leverage & Liquidity", "Operating Efficiency"
    passed: bool
    score: int
    reason: str = ""

class PiotroskiScoreResult(BaseModel):
    score: Optional[int] = None
    max_score: int = 9
    category: str
    signals: List[PiotroskiSignal] = []
    is_applicable: bool = True
    status: str = "available"  # "available", "not_applicable", "insufficient_data"
    description: str = ""
    note: Optional[str] = None

class AltmanZScoreResult(BaseModel):
    score: Optional[float] = None
    zone: str  # "Safe Zone", "Grey Zone", "Distress Zone", "Not Applicable", "Insufficient Data"
    variant: str = "Altman Z'' (Non-Manufacturing / Emerging Markets Variant)"
    is_applicable: bool = True
    status: str = "available"  # "available", "not_applicable", "insufficient_data"
    description: str = ""
    note: Optional[str] = None
    components: Dict[str, float] = {}

class ShareholdingPattern(BaseModel):
    insiders_pct: Optional[float] = None
    institutions_pct: Optional[float] = None
    fii_pct: Optional[float] = None
    fii_status: str = "Not available from current data source"
    dii_pct: Optional[float] = None
    dii_status: str = "Not available from current data source"
    promoter_pledging_pct: Optional[float] = None
    promoter_pledging_status: str = "Not available from current data source"
    public_other_pct: Optional[float] = None
    note: str = ""

class ValuationPercentile(BaseModel):
    current_pe: Optional[float] = None
    min_pe: Optional[float] = None
    max_pe: Optional[float] = None
    median_pe: Optional[float] = None
    percentile: Optional[float] = None
    label: str = "Approximate Historical Valuation Percentile"
    is_approximate: bool = True
    history_months: int = 24
    data_points: int = 0
    caveat: str

class ScoreComponent(BaseModel):
    name: str
    metric_value: Optional[float] = None
    score: float = 0.0
    max_score: float = 100.0
    reason: str = ""

class ScorePillar(BaseModel):
    name: str
    weight: float = 0.25
    score: float = 0.0
    weighted_score: float = 0.0
    components: List[ScoreComponent] = []
    summary: str = ""

class FundamentalScoreResult(BaseModel):
    total_score: float
    rating: str = "Moderate"
    pillars: List[ScorePillar] = []
    is_financial_sector: bool = False
    methodology_note: Optional[str] = None

class CombinedVerdict(BaseModel):
    fundamental_score: float
    technical_score: float = 0.0
    quadrant: str = "NEUTRAL"
    quadrant_label: str
    quadrant_description: str
    thresholds_used: str = ""
    is_provisional: bool = False
    as_of: Optional[str] = None
    disclaimer: str

class EarningsQualityFlag(BaseModel):
    has_warning: bool = False
    message: str = ""
    net_margin_pct: Optional[float] = None
    operating_margin_pct: Optional[float] = None
    margin_gap_pct: Optional[float] = None
    non_operating_share_pct: Optional[float] = None


class StockFundamentalsResponse(BaseModel):
    ticker: str
    company_name: str
    sector: Optional[str] = None
    industry: Optional[str] = None
    currency: str = "USD"
    is_financial_sector: bool = False
    ratios: List[RatioItem] = []
    annual_trends: List[AnnualFinancialTrend] = []
    quarterly_trends: List[QuarterlyFinancialTrend] = []
    shareholding: ShareholdingPattern
    valuation_percentile: ValuationPercentile
    piotroski_f_score: PiotroskiScoreResult
    altman_z_score: AltmanZScoreResult
    fundamental_score: FundamentalScoreResult
    combined_verdict: CombinedVerdict
    earnings_quality: EarningsQualityFlag = EarningsQualityFlag()
    last_refreshed: str
    as_of: Optional[str] = None
    is_stale: bool = False
    disclaimer: str
