import pytest
from backend.app.services.fundamental_service import FundamentalService
from backend.app.schemas.fundamental import RatioItem, PiotroskiScoreResult, AltmanZScoreResult, ValuationPercentile, AnnualFinancialTrend

@pytest.fixture
def fund_service():
    return FundamentalService()

def test_financial_sector_detection(fund_service):
    # Banking, NBFC, Insurance must be detected as financial sector
    assert fund_service.is_financial_sector("Financial Services", "Banks - Regional") is True
    assert fund_service.is_financial_sector("Financials", "Diversified Financial Services") is True
    assert fund_service.is_financial_sector("Insurance", "Life Insurance") is True
    assert fund_service.is_financial_sector("Finance", "NBFC") is True
    assert fund_service.is_financial_sector("Financial Services", "Asset Management") is True

    # Industrial, Technology, Auto must NOT be detected as financial sector
    assert fund_service.is_financial_sector("Consumer Cyclical", "Auto Parts") is False
    assert fund_service.is_financial_sector("Technology", "Consumer Electronics") is False
    assert fund_service.is_financial_sector("Industrials", "Machinery") is False
    assert fund_service.is_financial_sector("", "") is False
    assert fund_service.is_financial_sector(None, None) is False

def test_piotroski_f_score_financial_sector_not_applicable(fund_service):
    # For financial firms, Piotroski F-score must be marked Not Applicable
    res = fund_service.calculate_piotroski_f_score({}, {}, {}, is_financial=True)
    assert res.is_applicable is False
    assert res.score is None
    assert "Not Applicable" in res.category or "Financial Sector" in res.category
    assert len(res.signals) == 0

def test_piotroski_f_score_healthy_operating_company(fund_service):
    # Mock statements for high-quality industrial firm (e.g., NRBBEARING.NS style profile)
    financials = {
        "Net Income": {"2024-03-31": 120.0, "2023-03-31": 80.0},
        "Total Revenue": {"2024-03-31": 1000.0, "2023-03-31": 800.0},
        "Gross Profit": {"2024-03-31": 450.0, "2023-03-31": 320.0},
    }
    balance_sheet = {
        "Total Assets": {"2024-03-31": 1500.0, "2023-03-31": 1400.0},
        "Current Assets": {"2024-03-31": 800.0, "2023-03-31": 700.0},
        "Current Liabilities": {"2024-03-31": 400.0, "2023-03-31": 450.0},
        "Long Term Debt": {"2024-03-31": 200.0, "2023-03-31": 300.0},
        "Share Issued": {"2024-03-31": 100.0, "2023-03-31": 100.0},
    }
    cashflow = {
        "Operating Cash Flow": {"2024-03-31": 160.0, "2023-03-31": 100.0},
    }

    res = fund_service.calculate_piotroski_f_score(financials, balance_sheet, cashflow, is_financial=False)
    assert res.is_applicable is True
    assert res.score is not None
    assert res.score >= 7  # Strong financial health signals
    assert len(res.signals) == 9
    assert any(s.passed for s in res.signals)

def test_altman_z_score_non_mfg_emerging_markets_with_constant(fund_service):
    # Emerging markets / non-mfg 4-variable model: Z'' = 3.25 + 6.56*X1 + 3.26*X2 + 6.72*X3 + 1.05*X4
    financials = {
        "Operating Income": {"2024-03-31": 200.0},
    }
    balance_sheet = {
        "Total Assets": {"2024-03-31": 1000.0},
        "Current Assets": {"2024-03-31": 600.0},
        "Current Liabilities": {"2024-03-31": 200.0},
        "Retained Earnings": {"2024-03-31": 400.0},
        "Total Liabilities Net Minority Interest": {"2024-03-31": 300.0},
        "Stockholders Equity": {"2024-03-31": 700.0},
    }
    info = {"marketCap": 2000.0}

    res = fund_service.calculate_altman_z_score(financials, balance_sheet, info, is_financial=False)
    assert res.is_applicable is True
    assert res.score is not None
    assert res.score > 2.60  # Healthy company in Safe Zone
    assert res.zone == "Safe Zone"
    assert "Emerging Markets" in res.variant
    # Verify the +3.25 constant term is included in the model components
    assert res.components.get("constant") == 3.25

def test_altman_z_score_financial_sector(fund_service):
    res = fund_service.calculate_altman_z_score({}, {}, {}, is_financial=True)
    assert res.is_applicable is False
    assert res.score is None
    assert res.zone == "Not Applicable"

def test_zero_division_and_missing_data_resilience(fund_service):
    # Empty data should not raise ZeroDivisionError or crash
    empty_piot = fund_service.calculate_piotroski_f_score({}, {}, {}, is_financial=False)
    assert empty_piot.score is None or empty_piot.score == 0

    empty_altman = fund_service.calculate_altman_z_score({}, {}, {}, is_financial=False)
    assert empty_altman.score is None
    assert empty_altman.zone == "Insufficient Data"

    # Zero total assets
    zero_assets = {
        "Total Assets": {"2024-03-31": 0.0},
        "Current Assets": {"2024-03-31": 0.0},
        "Current Liabilities": {"2024-03-31": 0.0},
    }
    zero_altman = fund_service.calculate_altman_z_score({}, zero_assets, {}, is_financial=False)
    assert zero_altman.score is None
    assert zero_altman.zone == "Insufficient Data"

def test_composite_fundamental_score_weighting(fund_service):
    ratios = [
        RatioItem(key="roe", name="ROE", category="profitability", value=18.5, unit="%", description="ROE", benchmark=">15%", status="good", is_applicable=True),
        RatioItem(key="debt_to_equity", name="D/E", category="solvency", value=0.4, unit="x", description="D/E", benchmark="<0.5x", status="good", is_applicable=True),
        RatioItem(key="trailing_pe", name="P/E", category="valuation", value=18.0, unit="x", description="P/E", benchmark="<25x", status="good", is_applicable=True),
    ]
    piot = PiotroskiScoreResult(score=8, max_score=9, category="Strong (8-9)", description="", signals=[], is_applicable=True)
    altman = AltmanZScoreResult(score=4.5, zone="Safe Zone", variant="Non-Mfg", description="", is_applicable=True)
    val_pct = ValuationPercentile(current_pe=18.0, percentile=45.0, is_approximate=True, history_months=12, data_points=50, caveat="Approx")
    trends = [AnnualFinancialTrend(year="2024", revenue=1000.0, net_income=120.0, operating_cash_flow=150.0)]

    score_res = fund_service.calculate_fundamental_score(ratios, piot, altman, val_pct, trends, is_financial=False)
    assert 0 <= score_res.total_score <= 100
    assert len(score_res.pillar_scores) == 4
    # Check weights sum to 1.0 (or 100%)
    total_weights = sum(p.weight for p in score_res.pillar_scores)
    assert pytest.approx(total_weights, 0.01) == 1.0

def test_composite_score_financial_sector_reweighting(fund_service):
    ratios = [
        RatioItem(key="roe", name="ROE", category="profitability", value=16.0, unit="%", description="ROE", benchmark=">12%", status="good", is_applicable=True),
        RatioItem(key="debt_to_equity", name="D/E", category="solvency", value=None, unit="x", description="D/E", is_applicable=False, status="not_applicable"),
    ]
    piot = PiotroskiScoreResult(score=None, max_score=9, category="Not Applicable", description="", signals=[], is_applicable=False)
    altman = AltmanZScoreResult(score=None, zone="Not Applicable", variant="", description="", is_applicable=False)
    val_pct = ValuationPercentile(current_pe=12.0, percentile=30.0, is_approximate=True, history_months=12, data_points=50, caveat="Approx")

    score_res = fund_service.calculate_fundamental_score(ratios, piot, altman, val_pct, [], is_financial=True)
    assert score_res.is_financial_sector is True
    assert 0 <= score_res.total_score <= 100
    assert score_res.coverage_note is not None
    assert "financial" in score_res.coverage_note.lower() or "banking" in score_res.coverage_note.lower()

def test_combined_verdict_purely_descriptive_taxonomy(fund_service):
    # 1. Quality Compounder (Strong Fund >= 60, Bullish Tech >= 20)
    v1 = fund_service.calculate_combined_verdict(fundamental_score=75.0, technical_signal_score=40.0)
    assert "Quality Compounder" in v1.quadrant_label
    assert "Strong Fundamentals" in v1.quadrant_label

    # 2. Quality on Pullback (Strong Fund >= 60, Bearish Tech < 20)
    v2 = fund_service.calculate_combined_verdict(fundamental_score=72.0, technical_signal_score=-15.0)
    assert "Quality on Pullback" in v2.quadrant_label

    # 3. Speculative Momentum (Weak Fund < 60, Bullish Tech >= 20)
    v3 = fund_service.calculate_combined_verdict(fundamental_score=35.0, technical_signal_score=35.0)
    assert "Speculative Momentum" in v3.quadrant_label

    # 4. Distress (Weak Fund < 60, Bearish Tech < 20)
    v4 = fund_service.calculate_combined_verdict(fundamental_score=25.0, technical_signal_score=-30.0)
    assert "Distress" in v4.quadrant_label

    # Confirm purely descriptive, no buy/sell recommendation language
    for v in [v1, v2, v3, v4]:
        assert "buy" not in v.quadrant_label.lower()
        assert "sell" not in v.quadrant_label.lower()
        assert "NOT FINANCIAL ADVICE" in v.disclaimer
