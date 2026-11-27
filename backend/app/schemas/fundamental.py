from pydantic import BaseModel, Field, model_validator
from typing import List, Dict, Any, Optional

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
    year: str = ""
    period: Optional[str] = None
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

    @model_validator(mode="before")
    @classmethod
    def sync_year_period(cls, data: Any) -> Any:
        if isinstance(data, dict):
            y = data.get("year") or data.get("period") or ""
            p = data.get("period") or data.get("year") or ""
            data["year"] = str(y)
            data["period"] = str(p)
        return data

class QuarterlyFinancialTrend(BaseModel):
    quarter: str = ""
    period: Optional[str] = None
    revenue: Optional[float] = None
    net_income: Optional[float] = None
    diluted_eps: Optional[float] = None
    yoy_revenue_growth_pct: Optional[float] = None
    qoq_revenue_growth_pct: Optional[float] = None
    yoy_net_income_growth_pct: Optional[float] = None
    qoq_net_income_growth_pct: Optional[float] = None

    @model_validator(mode="before")
    @classmethod
    def sync_quarter_period(cls, data: Any) -> Any:
        if isinstance(data, dict):
            q = data.get("quarter") or data.get("period") or ""
            data["quarter"] = str(q)
            data["period"] = str(q)
        return data

class PiotroskiSignal(BaseModel):
    id: str = ""
    name: str = ""
    signal_name: Optional[str] = None
    category: str = ""  # "Profitability", "Leverage & Liquidity", "Operating Efficiency"
    passed: bool
    score: int
    reason: str = ""
    detail: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def sync_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            name = data.get("name") or data.get("signal_name") or ""
            sig = data.get("signal_name") or data.get("name") or ""
            reason = data.get("reason") or data.get("detail") or ""
            detail = data.get("detail") or data.get("reason") or ""
            data["name"] = name
            data["signal_name"] = sig
            data["reason"] = reason
            data["detail"] = detail
        return data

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
    historical_low_pe: Optional[float] = None
    min_pe: Optional[float] = None
    historical_high_pe: Optional[float] = None
    max_pe: Optional[float] = None
    historical_median_pe: Optional[float] = None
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
    points_awarded: float = 0.0
    max_points: float = 100.0
    reason: str = ""

class ScorePillar(BaseModel):
    name: str
    weight: float = 0.25
    weight_pct: float = 25.0
    score: float = 0.0
    weighted_score: float = 0.0
    components: List[ScoreComponent] = []
    summary: str = ""

    @model_validator(mode="before")
    @classmethod
    def sync_weights(cls, data: Any) -> Any:
        if isinstance(data, dict):
            wp = data.get("weight_pct")
            w = data.get("weight")
            if wp is not None and w is None:
                data["weight"] = round(float(wp) / 100.0, 4)
            elif w is not None and wp is None:
                data["weight_pct"] = round(float(w) * 100.0, 2)
        return data

class FundamentalScoreResult(BaseModel):
    total_score: float
    rating: str = "Moderate"
    category: str = "Moderate"
    pillar_scores: List[ScorePillar] = []
    pillars: List[ScorePillar] = []
    is_financial_sector: bool = False
    coverage: str = "full"
    coverage_note: Optional[str] = None
    methodology_note: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def sync_pillars_and_ratings(cls, data: Any) -> Any:
        if isinstance(data, dict):
            p = data.get("pillar_scores") or data.get("pillars") or []
            data["pillar_scores"] = p
            data["pillars"] = p
            r = data.get("rating") or data.get("category") or "Moderate"
            data["rating"] = r
            data["category"] = r
        return data

class CombinedVerdict(BaseModel):
    fundamental_score: float
    technical_score: float = 0.0
    technical_signal_score: float = 0.0
    quadrant: str = "NEUTRAL"
    quadrant_label: str
    quadrant_description: str
    thresholds: Dict[str, Any] = {}
    thresholds_used: str = ""
    disclaimer: str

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
    last_refreshed: str
    disclaimer: str
