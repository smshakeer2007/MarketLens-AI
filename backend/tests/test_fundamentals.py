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
    assert len(score_res.pillars) == 4
    # Check weights sum to 1.0 (or 100%)
    total_weights = sum(p.weight for p in score_res.pillars)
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
    assert score_res.methodology_note is not None
    assert "financial" in score_res.methodology_note.lower() or "banking" in score_res.methodology_note.lower()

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


def test_extract_metric_exact_match_before_substring():
    """Regression: Operating Income must not match 'Other Non Operating Income Expenses'."""
    stmt = {
        "Other Non Operating Income Expenses": {"2026-03-31": 59_000_000.0},
        "Operating Income": {"2026-03-31": 1_772_900_000.0},
        "Other Current Liabilities": {"2026-03-31": 168_800_000.0},
        "Current Liabilities": {"2026-03-31": 3_556_700_000.0},
    }
    ebit = FundamentalService._extract_metric_from_statement(stmt, ["Operating Income", "EBIT"])
    cl = FundamentalService._extract_metric_from_statement(stmt, ["Current Liabilities", "Total Current Liabilities"])
    assert ebit["2026-03-31"] == 1_772_900_000.0
    assert cl["2026-03-31"] == 3_556_700_000.0


def test_dividend_yield_not_inflated_100x():
    """Regression: yfinance dividendYield (1.66 = 1.66%) must not become 166%,
    and dual-listed INR/USD ADR mismatch in trailingAnnualDividendYield must not override dividendRate/price."""
    info_nrb = {"dividendYield": 1.66, "trailingAnnualDividendYield": 0.01662}
    info_aapl = {"dividendYield": 0.31, "trailingAnnualDividendYield": 0.00306}
    info_infy_adr_quirk = {
        "currentPrice": 1212.5,
        "dividendRate": 52.0,
        "dividendYield": 4.44,
        "trailingAnnualDividendYield": 0.00045,  # USD dividend / INR price Yahoo bug
    }
    info_dy_only = {"dividendYield": 2.45}
    info_none = {}
    assert FundamentalService.extract_dividend_yield_pct(info_nrb) == pytest.approx(1.66, 0.01)
    assert FundamentalService.extract_dividend_yield_pct(info_aapl) == pytest.approx(0.31, 0.01)
    assert FundamentalService.extract_dividend_yield_pct(info_infy_adr_quirk) == pytest.approx(4.29, 0.01)
    assert FundamentalService.extract_dividend_yield_pct(info_dy_only) == pytest.approx(2.45, 0.01)
    assert FundamentalService.extract_dividend_yield_pct(info_none) is None


def test_interest_coverage_missing_not_fabricated_99x():
    """Regression: Missing Interest Expense (None) must return N/A, not fabricate 99x."""
    import asyncio
    from unittest.mock import patch, AsyncMock

    fake_raw = {
        "info": {
            "sector": "Technology",
            "industry": "Consumer Electronics",
            "currentPrice": 345.0,
            "trailingPE": 38.5,
            "dividendYield": 0.31,
            "trailingAnnualDividendYield": 0.0031,
        },
        "financials": {
            "Operating Income": {"2026-09-30": 158_063_000_000.0},
            "Interest Expense": {"2026-09-30": None},
        },
        "balance_sheet": {
            "Total Assets": {"2026-09-30": 404_548_000_000.0},
            "Current Liabilities": {"2026-09-30": 169_915_000_000.0},
            "Total Debt": {"2026-09-30": 80_111_000_000.0},
        },
        "cashflow": {},
        "quarterly_financials": {},
        "quarterly_balance_sheet": {},
        "quarterly_cashflow": {},
    }
    svc = FundamentalService()
    with patch("backend.app.services.fundamental_service.data_service.get_financial_statements", new=AsyncMock(return_value=fake_raw)), \
         patch("backend.app.services.fundamental_service.data_service.get_history_df", new=AsyncMock(return_value=None)):
        res = asyncio.run(svc.get_fundamentals("AAPL"))
    ic = next(r for r in res.ratios if r.key == "interest_coverage")
    dy = next(r for r in res.ratios if r.key == "dividend_yield")
    assert ic.value is None
    assert ic.display_value == "N/A"
    assert dy.value == pytest.approx(0.31, 0.01)


def test_dividend_yield_sanity_guards():
    """Sanity guards: return None if yield > 25% or two positive sources disagree by > 5x."""
    # Exceeds 25% cap
    assert FundamentalService.extract_dividend_yield_pct({"dividendYield": 32.0}) is None
    assert FundamentalService.extract_dividend_yield_pct({"currentPrice": 100.0, "dividendRate": 30.0}) is None
    # Disagreement > 5x between dividendRate/price (1.0%) and dividendYield (6.0%)
    assert FundamentalService.extract_dividend_yield_pct({
        "currentPrice": 100.0,
        "dividendRate": 1.0,
        "dividendYield": 6.0,
    }) is None
    # Disagreement > 5x between dividendYield (5.0%) and trailingAnnualDividendYield*100 (0.5%) when dividendRate absent
    assert FundamentalService.extract_dividend_yield_pct({
        "dividendYield": 5.0,
        "trailingAnnualDividendYield": 0.005,
    }) is None
    # Reasonable agreement (within 5x) and <= 25% passes cleanly
    assert FundamentalService.extract_dividend_yield_pct({
        "currentPrice": 100.0,
        "dividendRate": 3.0,
        "dividendYield": 3.1,
    }) == pytest.approx(3.0, 0.01)


def test_earnings_quality_flag_margin_gap_and_non_operating_gains():
    """Synthetic tests for descriptive earnings-quality warning (e.g. GOOGL-like security gains)."""
    # 1. Net margin exceeds operating margin by > 10 pp (50% vs 33%) + large security gains
    googl_like_info = {"profitMargins": 0.5003, "operatingMargins": 0.3332}
    googl_like_qfin = {
        "Net Income": {"2026-09-30": 26e9, "2026-06-30": 112e9, "2026-03-31": 62e9, "2025-12-31": 35e9},
        "Gain On Sale Of Security": {"2026-09-30": -9e9, "2026-06-30": 98e9, "2026-03-31": 37e9, "2025-12-31": 2e9},
    }
    flag = FundamentalService.assess_earnings_quality(googl_like_info, quarterly_financials=googl_like_qfin)
    assert flag.has_warning is True
    assert flag.margin_gap_pct == pytest.approx(16.71, 0.05)
    assert flag.non_operating_share_pct is not None and flag.non_operating_share_pct > 50.0
    assert "non-operating gains" in flag.message.lower()
    assert "p/e and roe" in flag.message.lower()
    assert "buy" not in flag.message.lower() and "sell" not in flag.message.lower()

    # 2. Normal operating company (operating margin > net margin, no large non-op gains)
    normal_info = {"profitMargins": 0.25, "operatingMargins": 0.31}
    normal_fin = {
        "Net Income": {"2026-03-31": 1000.0},
        "Other Non Operating Income Expenses": {"2026-03-31": 50.0},
    }
    clean = FundamentalService.assess_earnings_quality(normal_info, financials=normal_fin)
    assert clean.has_warning is False
    assert clean.message == ""

    # 3. Margin gap <= 10pp but non-operating gains > 25% of net income still triggers flag
    nonop_only_info = {"profitMargins": 0.20, "operatingMargins": 0.14}
    nonop_only_fin = {
        "Net Income": {"2026-03-31": 1000.0},
        "Gain On Sale Of Security": {"2026-03-31": 400.0},
    }
    flag2 = FundamentalService.assess_earnings_quality(nonop_only_info, financials=nonop_only_fin)
    assert flag2.has_warning is True
    assert flag2.non_operating_share_pct == pytest.approx(40.0, 0.1)

