import math
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional
import numpy as np
import pandas as pd

from backend.app.services.data_service import data_service
from backend.app.services.indicator_service import IndicatorService
from backend.app.services.trend_service import TrendService
from backend.app.schemas.fundamental import (
    EarningsQualityFlag,
    StockFundamentalsResponse,
    RatioItem,
    AnnualFinancialTrend,
    QuarterlyFinancialTrend,
    PiotroskiScoreResult,
    PiotroskiSignal,
    AltmanZScoreResult,
    ShareholdingPattern,
    ValuationPercentile,
    ScorePillar,
    ScoreComponent,
    FundamentalScoreResult,
    CombinedVerdict,
)

logger = logging.getLogger(__name__)

class FundamentalService:
    """
    Comprehensive fundamental analytics engine.
    Computes key financial ratios, multi-year annual/quarterly trends,
    Piotroski F-Score, Altman Z-Score, transparent 0-100 Fundamental Score,
    approximate valuation percentiles, and combined technical-fundamental verdicts.
    """

    FINANCIAL_SECTOR_KEYWORDS = [
        "financial services",
        "financials",
        "banking",
        "finance",
        "insurance",
        "banks",
        "nbfc",
        "asset management",
        "credit services",
    ]

    @classmethod
    def is_financial_sector(cls, sector: str, industry: str) -> bool:
        s = (sector or "").lower()
        ind = (industry or "").lower()
        return any(k in s for k in cls.FINANCIAL_SECTOR_KEYWORDS) or any(k in ind for k in cls.FINANCIAL_SECTOR_KEYWORDS)

    @staticmethod
    def extract_dividend_yield_pct(info: Dict[str, Any]) -> Optional[float]:
        """
        Extracts dividend yield as a percentage (e.g. 1.66 for 1.66%).

        Sanity guards (because yfinance dividendYield semantics have changed across versions):
          - Computes yield from native-currency dividendRate / price when available.
          - Compares available positive sources: if two sources disagree by more than
            a factor of 5 (max/min > 5.0), returns None and logs the reason.
          - If the computed yield exceeds 25.0%, returns None and logs the reason.
        """
        if not info:
            return None

        rate_yield: Optional[float] = None
        div_rate = info.get("dividendRate")
        price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
        if div_rate is not None and price is not None:
            try:
                dr, pr = float(div_rate), float(price)
                if math.isfinite(dr) and math.isfinite(pr) and pr > 0 and dr >= 0:
                    rate_yield = round((dr / pr) * 100.0, 2)
            except (TypeError, ValueError):
                pass

        dy_pct: Optional[float] = None
        dy = info.get("dividendYield")
        if dy is not None:
            try:
                v = float(dy)
                if math.isfinite(v) and v >= 0:
                    dy_pct = round(v, 2)
            except (TypeError, ValueError):
                pass

        trailing_pct: Optional[float] = None
        trailing_dy = info.get("trailingAnnualDividendYield")
        if trailing_dy is not None:
            try:
                v = float(trailing_dy)
                if math.isfinite(v) and v >= 0:
                    trailing_pct = round(v * 100.0, 2)
            except (TypeError, ValueError):
                pass

        # Sanity check: compare primary pair when both are positive
        # Prefer (rate_yield vs dy_pct) when both exist (both native currency);
        # otherwise compare (dy_pct vs trailing_pct).
        pair: Optional[tuple] = None
        pair_names = ("", "")
        if rate_yield is not None and dy_pct is not None and rate_yield > 0 and dy_pct > 0:
            pair = (rate_yield, dy_pct)
            pair_names = ("dividendRate/price", "dividendYield")
        elif rate_yield is None and dy_pct is not None and trailing_pct is not None and dy_pct > 0 and trailing_pct > 0:
            pair = (dy_pct, trailing_pct)
            pair_names = ("dividendYield", "trailingAnnualDividendYield*100")

        if pair is not None:
            lo, hi = min(pair), max(pair)
            if lo > 0 and (hi / lo) > 5.0:
                logger.warning(
                    "Dividend yield sanity guard triggered: %s (%.2f%%) and %s (%.2f%%) disagree by %.1fx (>5x); returning None.",
                    pair_names[0], pair[0], pair_names[1], pair[1], hi / lo,
                )
                return None

        chosen = rate_yield if rate_yield is not None else (dy_pct if dy_pct is not None else trailing_pct)
        if chosen is None:
            return None

        if chosen > 25.0:
            logger.warning(
                "Dividend yield sanity guard triggered: computed yield %.2f%% exceeds 25%% threshold; returning None.",
                chosen,
            )
            return None

        return chosen

    @classmethod
    def assess_earnings_quality(
        cls,
        info: Dict[str, Any],
        financials: Optional[Dict[str, Any]] = None,
        quarterly_financials: Optional[Dict[str, Any]] = None,
    ) -> EarningsQualityFlag:
        """
        Descriptive earnings-quality check (not investment advice).

        Flags when:
          1. Net profit margin exceeds operating margin by > 10 percentage points, OR
          2. Non-operating / security gain rows account for > 25% of positive Net Income
             (checked on trailing 4 quarters when available, or latest annual statement).
        """
        npm_raw = info.get("profitMargins")
        opm_raw = info.get("operatingMargins")
        net_margin_pct: Optional[float] = None
        operating_margin_pct: Optional[float] = None
        margin_gap_pct: Optional[float] = None

        try:
            if npm_raw is not None and math.isfinite(float(npm_raw)):
                net_margin_pct = round(float(npm_raw) * 100.0, 2)
            if opm_raw is not None and math.isfinite(float(opm_raw)):
                operating_margin_pct = round(float(opm_raw) * 100.0, 2)
            if net_margin_pct is not None and operating_margin_pct is not None:
                margin_gap_pct = round(net_margin_pct - operating_margin_pct, 2)
        except (TypeError, ValueError):
            pass

        # Check non-operating / security gains as a share of Net Income
        non_op_share_pct: Optional[float] = None
        gain_keys = [
            "Gain On Sale Of Security",
            "Other Non Operating Income Expenses",
            "Other Income Expense",
            "Special Income Charges",
        ]

        def _compute_non_op_share(stmt: Dict[str, Any], take_n: int) -> Optional[float]:
            if not stmt:
                return None
            ni_map = cls._extract_metric_from_statement(stmt, ["Net Income", "Net Income Common Stockholders"])
            dates = sorted([d for d, v in ni_map.items() if v is not None], reverse=True)[:take_n]
            if not dates:
                return None
            total_ni = sum(float(ni_map[d]) for d in dates if ni_map.get(d) is not None)
            if total_ni <= 0:
                return None
            # Prefer specific security-gain row if present, else sum positive non-op items without double counting
            # (Note: Other Income Expense often equals Gain On Sale Of Security + Other Non Operating Income)
            sec_gain_map = cls._extract_metric_from_statement(stmt, ["Gain On Sale Of Security"])
            other_inc_map = cls._extract_metric_from_statement(stmt, ["Other Income Expense"])
            other_nonop_map = cls._extract_metric_from_statement(stmt, ["Other Non Operating Income Expenses"])

            candidates: List[float] = []
            for m in (sec_gain_map, other_inc_map, other_nonop_map):
                if m:
                    s = sum(float(m[d]) for d in dates if m.get(d) is not None)
                    if math.isfinite(s):
                        candidates.append(s)
            if not candidates:
                return None
            max_gain = max(candidates)
            if max_gain <= 0:
                return 0.0
            return round((max_gain / total_ni) * 100.0, 1)

        if quarterly_financials:
            non_op_share_pct = _compute_non_op_share(quarterly_financials, take_n=4)
        if non_op_share_pct is None and financials:
            non_op_share_pct = _compute_non_op_share(financials, take_n=1)

        has_margin_gap = margin_gap_pct is not None and margin_gap_pct > 10.0
        has_large_non_op = non_op_share_pct is not None and non_op_share_pct > 25.0
        has_warning = bool(has_margin_gap or has_large_non_op)

        message = ""
        if has_warning:
            details: List[str] = []
            if has_margin_gap:
                details.append(
                    f"net margin ({net_margin_pct:.1f}%) exceeds operating margin ({operating_margin_pct:.1f}%) by {margin_gap_pct:.1f} pp"
                )
            if has_large_non_op:
                details.append(
                    f"non-operating gains represent ~{non_op_share_pct:.1f}% of net income"
                )
            detail_str = "; ".join(details)
            message = (
                f"Earnings include large non-operating gains ({detail_str}), "
                "so P/E and ROE may overstate profitability."
            )

        return EarningsQualityFlag(
            has_warning=has_warning,
            message=message,
            net_margin_pct=net_margin_pct,
            operating_margin_pct=operating_margin_pct,
            margin_gap_pct=margin_gap_pct,
            non_operating_share_pct=non_op_share_pct,
        )

    @staticmethod
    def _extract_metric_from_statement(stmt_dict: Dict[str, Dict[str, Any]], possible_names: List[str]) -> Dict[str, Optional[float]]:
        """
        Finds row in financial statement dictionary matching any of the possible names
        and returns {date_str: float_val}.
        """
        if not stmt_dict:
            return {}

        def _parse_row(row_data: Dict[str, Any]) -> Dict[str, Optional[float]]:
            res: Dict[str, Optional[float]] = {}
            for d_str, v in row_data.items():
                try:
                    if v is not None and not (isinstance(v, float) and math.isnan(v)):
                        res[d_str] = float(v)
                    else:
                        res[d_str] = None
                except (ValueError, TypeError):
                    res[d_str] = None
            return res

        # Pass 1: exact case-insensitive match
        for name in possible_names:
            target = name.lower()
            for key, row_data in stmt_dict.items():
                if key.lower() == target:
                    return _parse_row(row_data)

        # Pass 2: substring fallback when no exact match exists
        for name in possible_names:
            target = name.lower()
            for key, row_data in stmt_dict.items():
                if target in key.lower():
                    return _parse_row(row_data)
        return {}

    @classmethod
    def calculate_piotroski_f_score(
        cls,
        financials: Dict[str, Any],
        balance_sheet: Dict[str, Any],
        cashflow: Dict[str, Any],
        is_financial: bool
    ) -> PiotroskiScoreResult:
        """
        Calculates 9-criteria Piotroski F-Score for non-financial companies.
        Requires at least 2 consecutive annual periods.
        """
        if is_financial:
            return PiotroskiScoreResult(
                score=None,
                category="Not Applicable",
                signals=[],
                is_applicable=False,
                status="not_applicable",
                description="Piotroski F-Score is not applicable to the financial sector (banks/NBFCs) due to unique debt/deposit capital structures."
            )

        # Extract statement timeseries
        net_income_map = cls._extract_metric_from_statement(financials, ["Net Income", "Net Income Common Stockholders", "Net Income Applicable To Common Shares"])
        total_assets_map = cls._extract_metric_from_statement(balance_sheet, ["Total Assets"])
        cfo_map = cls._extract_metric_from_statement(cashflow, ["Operating Cash Flow", "Total Cash From Operating Activities", "Cash Flowsfromusedin Operating Activities"])
        lt_debt_map = cls._extract_metric_from_statement(balance_sheet, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation", "Total Non Current Liabilities"])
        current_assets_map = cls._extract_metric_from_statement(balance_sheet, ["Current Assets", "Total Current Assets"])
        current_liab_map = cls._extract_metric_from_statement(balance_sheet, ["Current Liabilities", "Total Current Liabilities"])
        shares_map = cls._extract_metric_from_statement(balance_sheet, ["Share Issued", "Ordinary Shares Number", "Common Stock Shares Outstanding"])
        gross_profit_map = cls._extract_metric_from_statement(financials, ["Gross Profit"])
        revenue_map = cls._extract_metric_from_statement(financials, ["Total Revenue", "Operating Revenue", "Revenue"])

        # Determine common sorted annual dates (descending: t0 is latest, t1 is previous year)
        dates_with_assets = sorted([d for d, v in total_assets_map.items() if v is not None], reverse=True)
        if len(dates_with_assets) < 2:
            return PiotroskiScoreResult(
                score=None,
                category="Insufficient Data",
                signals=[],
                status="insufficient_data",
                description="Insufficient historical annual balance sheet periods (minimum 2 consecutive fiscal years required for Piotroski analysis)."
            )

        t0 = dates_with_assets[0]
        t1 = dates_with_assets[1]

        signals: List[PiotroskiSignal] = []

        # --- 1. Profitability Signals (4 points) ---
        # Signal 1: Positive ROA in current year
        ni_0 = net_income_map.get(t0)
        ta_0 = total_assets_map.get(t0, 1.0) or 1.0
        roa_0 = (ni_0 / ta_0) if (ni_0 is not None and ta_0 > 0) else None
        s1_passed = bool(roa_0 is not None and roa_0 > 0)
        signals.append(PiotroskiSignal(
            name="Positive Net Return on Assets (ROA)",
            category="Profitability",
            passed=s1_passed,
            score=1 if s1_passed else 0,
            reason=f"Current ROA is {f'{roa_0*100:.2f}%' if roa_0 is not None else 'N/A'} (> 0)"
        ))

        # Signal 2: Positive Cash Flow from Operations
        cfo_0 = cfo_map.get(t0)
        s2_passed = bool(cfo_0 is not None and cfo_0 > 0)
        signals.append(PiotroskiSignal(
            name="Positive Operating Cash Flow (CFO)",
            category="Profitability",
            passed=s2_passed,
            score=1 if s2_passed else 0,
            reason=f"CFO is {f'{cfo_0:,.0f}' if cfo_0 is not None else 'N/A'} (> 0)"
        ))

        # Signal 3: Quality of Earnings (CFO > Net Income)
        s3_passed = bool(cfo_0 is not None and ni_0 is not None and cfo_0 > ni_0)
        signals.append(PiotroskiSignal(
            name="Quality of Earnings (CFO > Net Income)",
            category="Profitability",
            passed=s3_passed,
            score=1 if s3_passed else 0,
            reason="Cash earnings exceed reported accrual accounting net income" if s3_passed else "Net income exceeds cash generated from operations"
        ))

        # Signal 4: Change in ROA (ROA_t0 > ROA_t1)
        ni_1 = net_income_map.get(t1)
        ta_1 = total_assets_map.get(t1, 1.0) or 1.0
        roa_1 = (ni_1 / ta_1) if (ni_1 is not None and ta_1 > 0) else None
        s4_passed = bool(roa_0 is not None and roa_1 is not None and roa_0 > roa_1)
        signals.append(PiotroskiSignal(
            name="YoY Increase in ROA",
            category="Profitability",
            passed=s4_passed,
            score=1 if s4_passed else 0,
            reason=f"ROA shifted from {f'{roa_1*100:.2f}%' if roa_1 is not None else 'N/A'} to {f'{roa_0*100:.2f}%' if roa_0 is not None else 'N/A'}"
        ))

        # --- 2. Leverage & Liquidity Signals (3 points) ---
        # Signal 5: Decrease in Long-Term Debt / Assets
        ltd_0 = lt_debt_map.get(t0, 0.0) or 0.0
        ltd_1 = lt_debt_map.get(t1, 0.0) or 0.0
        lev_0 = (ltd_0 / ta_0) if ta_0 > 0 else 0.0
        lev_1 = (ltd_1 / ta_1) if ta_1 > 0 else 0.0
        s5_passed = bool(lev_0 <= lev_1)
        signals.append(PiotroskiSignal(
            name="Lower Long-Term Debt Leverage",
            category="Leverage/Liquidity",
            passed=s5_passed,
            score=1 if s5_passed else 0,
            reason=f"Long-term debt ratio improved or remained steady ({lev_0:.3f} vs {lev_1:.3f})"
        ))

        # Signal 6: Increase in Current Ratio
        ca_0 = current_assets_map.get(t0)
        cl_0 = current_liab_map.get(t0)
        ca_1 = current_assets_map.get(t1)
        cl_1 = current_liab_map.get(t1)
        cr_0 = (ca_0 / cl_0) if (ca_0 is not None and cl_0 and cl_0 > 0) else None
        cr_1 = (ca_1 / cl_1) if (ca_1 is not None and cl_1 and cl_1 > 0) else None
        s6_passed = bool(cr_0 is not None and cr_1 is not None and cr_0 > cr_1)
        signals.append(PiotroskiSignal(
            name="Improvement in Current Ratio",
            category="Leverage/Liquidity",
            passed=s6_passed,
            score=1 if s6_passed else 0,
            reason=f"Current ratio changed from {f'{cr_1:.2f}' if cr_1 is not None else 'N/A'} to {f'{cr_0:.2f}' if cr_0 is not None else 'N/A'}"
        ))

        # Signal 7: No Dilution (Shares t0 <= Shares t1)
        sh_0 = shares_map.get(t0)
        sh_1 = shares_map.get(t1)
        s7_passed = bool(sh_0 is not None and sh_1 is not None and sh_0 <= sh_1 * 1.01) if (sh_0 and sh_1) else True
        signals.append(PiotroskiSignal(
            name="Zero Dilution / Share Count Discipline",
            category="Leverage/Liquidity",
            passed=s7_passed,
            score=1 if s7_passed else 0,
            reason="No substantial new equity share issuance over the past fiscal year"
        ))

        # --- 3. Operating Efficiency Signals (2 points) ---
        # Signal 8: Higher Gross Margin
        gp_0 = gross_profit_map.get(t0)
        rev_0 = revenue_map.get(t0)
        gp_1 = gross_profit_map.get(t1)
        rev_1 = revenue_map.get(t1)
        gm_0 = (gp_0 / rev_0) if (gp_0 is not None and rev_0 and rev_0 > 0) else None
        gm_1 = (gp_1 / rev_1) if (gp_1 is not None and rev_1 and rev_1 > 0) else None
        s8_passed = bool(gm_0 is not None and gm_1 is not None and gm_0 > gm_1) if (gm_0 is not None and gm_1 is not None) else False
        signals.append(PiotroskiSignal(
            name="Expansion in Gross Margin",
            category="Operating Efficiency",
            passed=s8_passed,
            score=1 if s8_passed else 0,
            reason=f"Gross margin shifted from {f'{gm_1*100:.1f}%' if gm_1 is not None else 'N/A'} to {f'{gm_0*100:.1f}%' if gm_0 is not None else 'N/A'}"
        ))

        # Signal 9: Higher Asset Turnover
        at_0 = (rev_0 / ta_0) if (rev_0 is not None and ta_0 > 0) else None
        at_1 = (rev_1 / ta_1) if (rev_1 is not None and ta_1 > 0) else None
        s9_passed = bool(at_0 is not None and at_1 is not None and at_0 > at_1)
        signals.append(PiotroskiSignal(
            name="Increase in Asset Turnover Ratio",
            category="Operating Efficiency",
            passed=s9_passed,
            score=1 if s9_passed else 0,
            reason=f"Asset turnover shifted from {f'{at_1:.2f}' if at_1 is not None else 'N/A'} to {f'{at_0:.2f}' if at_0 is not None else 'N/A'}"
        ))

        total_score = sum(s.score for s in signals)
        category = "Strong (8-9)" if total_score >= 8 else ("Moderate (5-7)" if total_score >= 5 else "Weak (0-4)")

        return PiotroskiScoreResult(
            score=total_score,
            max_score=9,
            category=category,
            signals=signals,
            status="available",
            description=f"Piotroski F-Score evaluates 9 discrete fundamental signals of profitability, solvency, and operational efficiency. Score: {total_score}/9 ({category})."
        )

    @classmethod
    def calculate_altman_z_score(
        cls,
        financials: Dict[str, Any],
        balance_sheet: Dict[str, Any],
        info: Dict[str, Any],
        is_financial: bool
    ) -> AltmanZScoreResult:
        """
        Calculates Altman Z'' Score (Non-Manufacturing & Emerging Markets Variant).
        Formula: Z'' = 3.25 + 6.56*X1 + 3.26*X2 + 6.72*X3 + 1.05*X4
        """
        if is_financial:
            return AltmanZScoreResult(
                score=None,
                zone="Not Applicable",
                variant="Altman Z'' (Non-Manufacturing / Emerging Markets Variant)",
                is_applicable=False,
                status="not_applicable",
                description="Altman Z-Score is not applicable to banking, NBFC, and insurance companies as liabilities are predominantly customer deposits.",
                note="Not applicable (financial sector)",
                components={}
            )

        # Extract statement items
        ca_map = cls._extract_metric_from_statement(balance_sheet, ["Current Assets", "Total Current Assets"])
        cl_map = cls._extract_metric_from_statement(balance_sheet, ["Current Liabilities", "Total Current Liabilities"])
        ta_map = cls._extract_metric_from_statement(balance_sheet, ["Total Assets"])
        re_map = cls._extract_metric_from_statement(balance_sheet, ["Retained Earnings", "Retained Earnings Total Equity"])
        ebit_map = cls._extract_metric_from_statement(financials, ["Operating Income", "EBIT", "Operating Revenue", "Pretax Income"])
        tl_map = cls._extract_metric_from_statement(balance_sheet, ["Total Liabilities Net Minority Interest", "Total Liabilities"])

        sorted_dates = sorted([d for d, v in ta_map.items() if v is not None], reverse=True)
        if not sorted_dates:
            return AltmanZScoreResult(
                score=None,
                zone="Insufficient Data",
                variant="Altman Z'' (Non-Manufacturing / Emerging Markets Variant)",
                is_applicable=True,
                status="insufficient_data",
                description="Insufficient balance sheet data to compute Altman Z-Score.",
                note="Insufficient balance sheet data",
                components={}
            )

        t0 = sorted_dates[0]
        total_assets = ta_map.get(t0)
        if not total_assets or total_assets <= 0:
            return AltmanZScoreResult(
                score=None,
                zone="Insufficient Data",
                variant="Altman Z'' (Non-Manufacturing / Emerging Markets Variant)",
                is_applicable=True,
                status="insufficient_data",
                description="Total assets missing or non-positive.",
                note="Total assets non-positive",
                components={}
            )

        # X1: Working Capital / Total Assets
        current_assets = ca_map.get(t0, 0.0) or 0.0
        current_liab = cl_map.get(t0, 0.0) or 0.0
        working_capital = current_assets - current_liab
        x1 = working_capital / total_assets

        # X2: Retained Earnings / Total Assets
        retained_earnings = re_map.get(t0, 0.0) or 0.0
        x2 = retained_earnings / total_assets

        # X3: EBIT / Total Assets
        ebit = ebit_map.get(t0, 0.0) or 0.0
        x3 = ebit / total_assets

        # X4: Market Cap / Total Liabilities
        mcap = info.get("marketCap") or (info.get("currentPrice", 0) * (info.get("sharesOutstanding", 0) or 1))
        total_liab = tl_map.get(t0)
        if not total_liab or total_liab <= 0:
            # Estimate from Total Assets - Stockholders Equity
            se_map = cls._extract_metric_from_statement(balance_sheet, ["Stockholders Equity", "Total Stockholder Equity"])
            eq = se_map.get(t0, 0.0) or 0.0
            total_liab = max(total_assets - eq, 1.0)

        x4 = (mcap / total_liab) if (mcap and total_liab and total_liab > 0) else 1.0

        # Emerging Markets / Non-manufacturing Altman Z'' equation with +3.25 constant term
        z_score = 3.25 + 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4
        z_round = round(z_score, 2)

        if z_round >= 2.60:
            zone = "Safe Zone"
            desc = f"Altman Z'' score is {z_round} (Safe Zone, > 2.60). Strong balance sheet solvency with minimal credit default risk."
        elif z_round >= 1.10:
            zone = "Grey Zone"
            desc = f"Altman Z'' score is {z_round} (Grey Zone, 1.10 - 2.60). Moderate financial solvency requiring monitoring."
        else:
            zone = "Distress Zone"
            desc = f"Altman Z'' score is {z_round} (Distress Zone, < 1.10). Elevated financial leverage and potential balance sheet stress."

        return AltmanZScoreResult(
            score=z_round,
            zone=zone,
            variant="Altman Z'' (Non-Manufacturing / Emerging Markets Variant)",
            is_applicable=True,
            status="available",
            description=desc,
            note=None,
            components={
                "constant": 3.25,
                "working_capital_to_assets_X1": round(x1, 3),
                "retained_earnings_to_assets_X2": round(x2, 3),
                "ebit_to_assets_X3": round(x3, 3),
                "market_cap_to_liabilities_X4": round(x4, 3)
            }
        )

    @classmethod
    async def calculate_approximate_valuation_percentile(
        cls,
        ticker: str,
        trailing_eps: Optional[float],
        current_pe: Optional[float]
    ) -> ValuationPercentile:
        """
        Computes approximate historical P/E percentile based on 1-2 year historical close prices
        divided by trailing EPS. Explicitly marked as approximate.
        """
        caveat = (
            "This valuation percentile is mathematically approximated from 1-year daily price history and trailing EPS, "
            "not point-in-time P/E from accounting balance sheets. Historical point-in-time P/E is not provided by the current "
            "data source; treat this metric as an indicative relative benchmark."
        )

        if not trailing_eps or trailing_eps <= 0 or not current_pe or current_pe <= 0:
            return ValuationPercentile(
                percentile=None,
                current_pe=current_pe,
                historical_low_pe=None,
                min_pe=None,
                historical_high_pe=None,
                max_pe=None,
                historical_median_pe=None,
                median_pe=None,
                label="Approximate Historical Valuation Percentile",
                is_approximate=True,
                history_months=12,
                data_points=0,
                caveat=caveat
            )

        try:
            df = await data_service.get_history_df(ticker, range_val="1y", interval="1d")
            if df.empty or len(df) < 30:
                return ValuationPercentile(
                    percentile=None,
                    current_pe=current_pe,
                    historical_low_pe=None,
                    min_pe=None,
                    historical_high_pe=None,
                    max_pe=None,
                    historical_median_pe=None,
                    median_pe=None,
                    label="Approximate Historical Valuation Percentile",
                    is_approximate=True,
                    history_months=12,
                    data_points=0,
                    caveat=caveat
                )

            close_series = df["Close"].dropna()
            hist_pes = (close_series / trailing_eps).values
            # Filter non-sensical outliers
            valid_pes = hist_pes[(hist_pes > 0) & (hist_pes < 300)]
            if len(valid_pes) < 20:
                return ValuationPercentile(
                    percentile=None,
                    current_pe=current_pe,
                    historical_low_pe=None,
                    min_pe=None,
                    historical_high_pe=None,
                    max_pe=None,
                    historical_median_pe=None,
                    median_pe=None,
                    label="Approximate Historical Valuation Percentile",
                    is_approximate=True,
                    history_months=12,
                    data_points=len(valid_pes),
                    caveat=caveat
                )

            percentile_rank = float((np.sum(valid_pes < current_pe) / len(valid_pes)) * 100.0)
            min_val = round(float(np.min(valid_pes)), 2)
            max_val = round(float(np.max(valid_pes)), 2)
            med_val = round(float(np.median(valid_pes)), 2)
            return ValuationPercentile(
                percentile=round(percentile_rank, 1),
                current_pe=round(current_pe, 2),
                min_pe=min_val,
                max_pe=max_val,
                median_pe=med_val,
                label="Approximate Historical Valuation Percentile",
                is_approximate=True,
                history_months=12,
                data_points=len(valid_pes),
                caveat=caveat
            )
        except Exception as e:
            logger.warning(f"Error calculating valuation percentile for {ticker}: {e}")
            return ValuationPercentile(
                percentile=None,
                current_pe=current_pe,
                min_pe=None,
                max_pe=None,
                median_pe=None,
                label="Approximate Historical Valuation Percentile",
                is_approximate=True,
                caveat=caveat
            )

    @classmethod
    def calculate_fundamental_score(
        cls,
        ratios: Dict[str, RatioItem],
        piotroski: PiotroskiScoreResult,
        altman: AltmanZScoreResult,
        val_pct: ValuationPercentile,
        annual_trends: List[AnnualFinancialTrend],
        is_financial: bool
    ) -> FundamentalScoreResult:
        """
        Transparent 0-100 Fundamental Composite Score across 4 pillars:
        1. Profitability & Returns (30% or 40% for financials)
        2. Financial Health & Solvency (25% or 15% for financials)
        3. Growth Trajectory (25%)
        4. Valuation (20%)
        """
        # Helper to get ratio value safely
        def _val(key: str) -> Optional[float]:
            if isinstance(ratios, dict):
                item = ratios.get(key)
            elif isinstance(ratios, list):
                item = next((r for r in ratios if r.key == key), None)
            else:
                item = None
            return item.value if item and (item.is_applicable or item.status in ["available", "good", "neutral", "poor"]) else None

        pillars: List[ScorePillar] = []

        # -------------------------------------------------------------
        # Pillar 1: Profitability & Returns
        # -------------------------------------------------------------
        p1_weight = 40.0 if is_financial else 30.0
        p1_components: List[ScoreComponent] = []

        # ROE
        roe = _val("roe")
        if roe is not None:
            if roe >= 20.0:
                sc, r = 100.0, "Exceptional ROE (>= 20%)"
            elif roe >= 15.0:
                sc, r = 85.0, "Strong ROE (15-20%)"
            elif roe >= 10.0:
                sc, r = 65.0, "Moderate ROE (10-15%)"
            elif roe > 0.0:
                sc, r = 40.0, "Low positive ROE (0-10%)"
            else:
                sc, r = 0.0, "Negative ROE"
            p1_components.append(ScoreComponent(name="Return on Equity (ROE)", metric_value=roe, score=sc, max_score=100.0, reason=r))

        # Net Margin
        npm = _val("net_profit_margin")
        if npm is not None:
            if npm >= 20.0:
                sc, r = 100.0, "High Net Profit Margin (>= 20%)"
            elif npm >= 10.0:
                sc, r = 80.0, "Healthy Net Margin (10-20%)"
            elif npm >= 5.0:
                sc, r = 60.0, "Modest Net Margin (5-10%)"
            elif npm > 0:
                sc, r = 35.0, "Slim Net Margin (0-5%)"
            else:
                sc, r = 0.0, "Negative Net Margin"
            p1_components.append(ScoreComponent(name="Net Profit Margin", metric_value=npm, score=sc, max_score=100.0, reason=r))

        # Operating Margin or ROCE
        if not is_financial:
            opm = _val("operating_margin")
            if opm is not None:
                sc = min(max(opm * 4.0, 0.0), 100.0)
                p1_components.append(ScoreComponent(name="Operating Margin", metric_value=opm, score=sc, max_score=100.0, reason=f"Operating margin of {opm:.1f}%"))

        p1_score = float(np.mean([c.score for c in p1_components])) if p1_components else 50.0
        pillars.append(ScorePillar(
            name="Profitability & Returns",
            weight=round(p1_weight / 100.0, 4),
            score=round(p1_score, 1),
            weighted_score=round(p1_score * (p1_weight / 100.0), 2),
            components=p1_components,
            summary=f"Capital returns efficiency: {p1_score:.0f}/100"
        ))

        # -------------------------------------------------------------
        # Pillar 2: Financial Health & Solvency
        # -------------------------------------------------------------
        p2_weight = 15.0 if is_financial else 25.0
        p2_components: List[ScoreComponent] = []

        if not is_financial:
            # Debt-to-Equity
            de = _val("debt_to_equity")
            if de is not None:
                if de <= 0.3:
                    sc, r = 100.0, "Very low leverage (D/E <= 0.3)"
                elif de <= 0.8:
                    sc, r = 85.0, "Conservative leverage (0.3 - 0.8)"
                elif de <= 1.5:
                    sc, r = 60.0, "Moderate leverage (0.8 - 1.5)"
                elif de <= 2.5:
                    sc, r = 35.0, "High debt load (1.5 - 2.5)"
                else:
                    sc, r = 10.0, "Substantial debt burden (> 2.5)"
                p2_components.append(ScoreComponent(name="Debt-to-Equity Ratio", metric_value=de, score=sc, max_score=100.0, reason=r))

            # Current Ratio
            cr = _val("current_ratio")
            if cr is not None:
                if cr >= 2.0:
                    sc, r = 100.0, "Ample working capital liquidity (CR >= 2.0)"
                elif cr >= 1.3:
                    sc, r = 80.0, "Adequate current liquidity (1.3 - 2.0)"
                elif cr >= 1.0:
                    sc, r = 55.0, "Tight short-term coverage (1.0 - 1.3)"
                else:
                    sc, r = 20.0, "Current liabilities exceed current assets (CR < 1.0)"
                p2_components.append(ScoreComponent(name="Current Ratio", metric_value=cr, score=sc, max_score=100.0, reason=r))

            # Piotroski F-Score contribution
            if piotroski.score is not None:
                pio_sc = (piotroski.score / 9.0) * 100.0
                p2_components.append(ScoreComponent(name="Piotroski Quality Index", metric_value=float(piotroski.score), score=round(pio_sc, 1), max_score=100.0, reason=f"Piotroski Score {piotroski.score}/9"))
        else:
            # Financial sector proxy: current ratio / liquidity placeholder
            p2_components.append(ScoreComponent(name="Financial Solvency Proxy", metric_value=None, score=70.0, max_score=100.0, reason="Regulated financial institution balance sheet"))

        p2_score = float(np.mean([c.score for c in p2_components])) if p2_components else 50.0
        pillars.append(ScorePillar(
            name="Solvency & Balance Sheet Health",
            weight=round(p2_weight / 100.0, 4),
            score=round(p2_score, 1),
            weighted_score=round(p2_score * (p2_weight / 100.0), 2),
            components=p2_components,
            summary=f"Balance sheet robustness: {p2_score:.0f}/100"
        ))

        # -------------------------------------------------------------
        # Pillar 3: Growth Trajectory
        # -------------------------------------------------------------
        p3_weight = 25.0
        p3_components: List[ScoreComponent] = []

        # Annual Revenue growth if at least 2 periods
        if len(annual_trends) >= 2:
            rev_now = annual_trends[0].revenue
            rev_prev = annual_trends[1].revenue
            if rev_now and rev_prev and rev_prev > 0:
                rev_growth = ((rev_now - rev_prev) / rev_prev) * 100.0
                if rev_growth >= 20.0:
                    sc, r = 100.0, "Rapid top-line expansion (>= 20% YoY)"
                elif rev_growth >= 10.0:
                    sc, r = 80.0, "Healthy revenue growth (10-20% YoY)"
                elif rev_growth >= 0.0:
                    sc, r = 55.0, "Positive revenue growth (0-10% YoY)"
                else:
                    sc, r = 20.0, "Contraction in top-line revenue"
                p3_components.append(ScoreComponent(name="Annual Revenue YoY Growth", metric_value=round(rev_growth, 2), score=sc, max_score=100.0, reason=r))

            ni_now = annual_trends[0].net_income
            ni_prev = annual_trends[1].net_income
            if ni_now and ni_prev and ni_prev > 0:
                ni_growth = ((ni_now - ni_prev) / ni_prev) * 100.0
                sc = min(max((ni_growth + 20.0) * 2.0, 0.0), 100.0)
                p3_components.append(ScoreComponent(name="Annual Net Profit Growth", metric_value=round(ni_growth, 2), score=sc, max_score=100.0, reason=f"Net profit growth of {ni_growth:.1f}%"))

        p3_score = float(np.mean([c.score for c in p3_components])) if p3_components else 50.0
        pillars.append(ScorePillar(
            name="Growth Trajectory",
            weight=round(p3_weight / 100.0, 4),
            score=round(p3_score, 1),
            weighted_score=round(p3_score * (p3_weight / 100.0), 2),
            components=p3_components,
            summary=f"Revenue & profit expansion: {p3_score:.0f}/100"
        ))

        # -------------------------------------------------------------
        # Pillar 4: Valuation (20% weight)
        # -------------------------------------------------------------
        p4_weight = 20.0
        p4_components: List[ScoreComponent] = []

        pe = _val("trailing_pe")
        if pe is not None and pe > 0:
            if pe <= 15.0:
                sc, r = 95.0, "Attractive low P/E valuation (<= 15x)"
            elif pe <= 25.0:
                sc, r = 75.0, "Reasonable valuation (15-25x P/E)"
            elif pe <= 40.0:
                sc, r = 50.0, "Premium multiple (25-40x P/E)"
            elif pe <= 70.0:
                sc, r = 30.0, "Elevated valuation multiple (40-70x)"
            else:
                sc, r = 10.0, "Extreme growth multiple (> 70x P/E)"
            p4_components.append(ScoreComponent(name="Price-to-Earnings (P/E)", metric_value=pe, score=sc, max_score=100.0, reason=r))

        pb = _val("price_to_book")
        if pb is not None and pb > 0:
            if pb <= 1.5:
                sc, r = 90.0, "Discount to book value (P/B <= 1.5)"
            elif pb <= 3.5:
                sc, r = 70.0, "Fair book value multiple (1.5 - 3.5)"
            elif pb <= 7.0:
                sc, r = 45.0, "High P/B multiple (3.5 - 7.0)"
            else:
                sc, r = 20.0, "Heavy premium to book value (> 7.0)"
            p4_components.append(ScoreComponent(name="Price-to-Book (P/B)", metric_value=pb, score=sc, max_score=100.0, reason=r))

        if val_pct.percentile is not None:
            pct = val_pct.percentile
            # Lower percentile = cheaper relative to own history
            pct_score = max(0.0, min(100.0, 100.0 - pct))
            p4_components.append(ScoreComponent(
                name="Historical Valuation Percentile",
                metric_value=pct,
                score=round(pct_score, 1),
                max_score=100.0,
                reason=f"Trading at the {pct:.0f}th percentile of historical P/E range"
            ))

        p4_score = float(np.mean([c.score for c in p4_components])) if p4_components else 50.0
        pillars.append(ScorePillar(
            name="Valuation Multiples",
            weight=round(p4_weight / 100.0, 4),
            score=round(p4_score, 1),
            weighted_score=round(p4_score * (p4_weight / 100.0), 2),
            components=p4_components,
            summary=f"Pricing vs earnings & book: {p4_score:.0f}/100"
        ))

        total_fundamental_score = round(sum(p.weighted_score for p in pillars), 1)

        if total_fundamental_score >= 80.0:
            cat = "Superior"
        elif total_fundamental_score >= 65.0:
            cat = "Healthy"
        elif total_fundamental_score >= 50.0:
            cat = "Fair"
        elif total_fundamental_score >= 35.0:
            cat = "Weak"
        else:
            cat = "Stressed"

        coverage = "limited (financial sector)" if is_financial else "full"
        coverage_note = "Financial sector valuation and solvency metrics have been adapted with limited coverage" if is_financial else None
        methodology = (
            "Multi-factor fundamental scoring framework assessing Profitability (ROE, margins), "
            "Solvency (leverage, liquidity, Piotroski), Growth (YoY revenue/income), and Valuation (P/E, P/B, percentiles). "
            "Scores range from 0 to 100."
        )

        return FundamentalScoreResult(
            total_score=total_fundamental_score,
            rating=cat,
            pillars=pillars,
            is_financial_sector=is_financial,
            methodology_note=coverage_note or methodology
        )

    @classmethod
    def calculate_combined_verdict(
        cls,
        fundamental_score: float,
        technical_signal_score: float
    ) -> CombinedVerdict:
        """
        Synthesizes Fundamental Score (0-100) and Technical Signal Score (-100 to +100)
        into a purely descriptive multi-factor matrix with honest thresholds and disclaimer.
        Avoids buy/sell language.
        """
        is_strong_fund = fundamental_score >= 60.0
        is_bullish_tech = technical_signal_score >= 20.0

        if is_strong_fund and is_bullish_tech:
            quadrant = "Quadrant I"
            label = "Quality Compounder (Strong Fundamentals & Bullish Momentum)"
            desc = (
                "The asset pairs healthy balance sheet quality, profitability, and reasonable valuation "
                "with constructive price action and bullish momentum alignment."
            )
        elif is_strong_fund and not is_bullish_tech:
            quadrant = "Quadrant II"
            label = "Quality on Pullback (Strong Fundamentals & Consolidating/Bearish)"
            desc = (
                "Underlying corporate solvency, return on capital, and profitability remain sound, "
                "while technical market indicators reflect consolidation, pullback, or negative trend momentum."
            )
        elif not is_strong_fund and is_bullish_tech:
            quadrant = "Quadrant III"
            label = "Speculative Momentum (Weak Fundamentals & Bullish Momentum)"
            desc = (
                "Price momentum and technical trend oscillators indicate active upward momentum, "
                "contrasting with weaker solvency, stretched valuation multiples, or compressed profitability."
            )
        else:
            quadrant = "Quadrant IV"
            label = "Lagging / Distress (Weak Fundamentals & Bearish Momentum)"
            desc = (
                "Both fundamental corporate health (margins, solvency) and technical price action "
                "reflect subdued conditions or persistent downward pressure."
            )

        thresholds_used = "Fundamental >= 60.0 (Healthy), Technical >= +20.0 (Bullish)"

        disclaimer = (
            "EDUCATIONAL ANALYTICAL ASSESSMENT ONLY • NOT FINANCIAL ADVICE. "
            "MarketLens AI quantitative verdicts are probabilistic mathematical models based on historical "
            "financial filings and past technical price series. Never make investment decisions based solely on algorithmic scores."
        )

        return CombinedVerdict(
            fundamental_score=round(fundamental_score, 1),
            technical_score=round(technical_signal_score, 1),
            quadrant=quadrant,
            quadrant_label=label,
            quadrant_description=desc,
            thresholds_used=thresholds_used,
            disclaimer=disclaimer
        )

    async def get_fundamentals(self, ticker: str, db: Optional[Any] = None) -> StockFundamentalsResponse:
        """
        Main entry point for generating complete fundamental analysis package.
        """
        clean_ticker = ticker.strip().upper()

        # 1. Fetch statements & info (using 24h cache)
        raw_data = await data_service.get_financial_statements(clean_ticker)
        info = raw_data.get("info", {})
        financials = raw_data.get("financials", {})
        quarterly_financials = raw_data.get("quarterly_financials", {})
        balance_sheet = raw_data.get("balance_sheet", {})
        quarterly_balance_sheet = raw_data.get("quarterly_balance_sheet", {})
        cashflow = raw_data.get("cashflow", {})
        quarterly_cashflow = raw_data.get("quarterly_cashflow", {})
        last_refreshed = raw_data.get("last_refreshed", datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"))

        sector = info.get("sector", "N/A")
        industry = info.get("industry", "N/A")
        currency = info.get("currency") or ("INR" if clean_ticker.endswith(".NS") or clean_ticker.endswith(".BO") else "USD")
        company_name = info.get("shortName") or info.get("longName") or clean_ticker
        is_financial = self.is_financial_sector(sector, industry)

        # 2. Compute standardized ratios
        ratios: Dict[str, RatioItem] = {}

        # Valuation
        pe_val = info.get("trailingPE")
        ratios["trailing_pe"] = RatioItem(
            key="trailing_pe",
            name="Trailing P/E",
            category="valuation",
            value=round(float(pe_val), 2) if pe_val else None,
            display_value=f"{pe_val:.2f}x" if pe_val else "N/A",
            unit="x",
            description="Price-to-Earnings ratio based on past 12-month diluted EPS.",
            benchmark="< 25x",
            status="good" if (pe_val and pe_val < 25) else ("neutral" if pe_val else "poor"),
            is_applicable=True
        )

        f_pe = info.get("forwardPE")
        ratios["forward_pe"] = RatioItem(
            key="forward_pe",
            name="Forward P/E",
            category="valuation",
            value=round(float(f_pe), 2) if f_pe else None,
            display_value=f"{f_pe:.2f}x" if f_pe else "N/A",
            unit="x",
            description="Price-to-Earnings ratio based on consensus future earnings projections.",
            benchmark="< 20x",
            status="good" if (f_pe and f_pe < 20) else ("neutral" if f_pe else "poor"),
            is_applicable=True
        )

        pb_val = info.get("priceToBook")
        ratios["price_to_book"] = RatioItem(
            key="price_to_book",
            name="Price-to-Book (P/B)",
            category="valuation",
            value=round(float(pb_val), 2) if pb_val else None,
            display_value=f"{pb_val:.2f}x" if pb_val else "N/A",
            unit="x",
            description="Market capitalization compared to total book equity value.",
            benchmark="< 3.0x",
            status="good" if (pb_val and pb_val < 3.0) else ("neutral" if pb_val else "poor"),
            is_applicable=True
        )

        if is_financial:
            ratios["ev_to_ebitda"] = RatioItem(
                key="ev_to_ebitda",
                name="EV / EBITDA",
                category="valuation",
                value=None,
                display_value="Not applicable (financial sector)",
                unit="x",
                description="EV/EBITDA is not applicable to banking, NBFC, and insurance companies.",
                benchmark="< 15x",
                status="not_applicable",
                status_message="Not applicable (financial sector)",
                is_applicable=False
            )
        else:
            ev_ebitda = info.get("enterpriseToEbitda")
            ratios["ev_to_ebitda"] = RatioItem(
                key="ev_to_ebitda",
                name="EV / EBITDA",
                category="valuation",
                value=round(float(ev_ebitda), 2) if ev_ebitda else None,
                display_value=f"{ev_ebitda:.2f}x" if ev_ebitda else "N/A",
                unit="x",
                description="Enterprise Value over Operating Profit (EBITDA), capital structure-neutral.",
                benchmark="< 15x",
                status="good" if (ev_ebitda and ev_ebitda < 15) else ("neutral" if ev_ebitda else "poor"),
                is_applicable=True
            )

        # Returns & Profitability
        roe_val = info.get("returnOnEquity")
        roe_pct = round(float(roe_val) * 100.0, 2) if roe_val else None
        ratios["roe"] = RatioItem(
            key="roe",
            name="Return on Equity (ROE)",
            category="profitability",
            value=roe_pct,
            display_value=f"{roe_pct:.2f}%" if roe_pct is not None else "N/A",
            unit="%",
            description="Net income generated per unit of shareholder equity capital.",
            benchmark="> 15%",
            status="good" if (roe_pct and roe_pct >= 15) else ("neutral" if (roe_pct and roe_pct > 0) else "poor"),
            is_applicable=True
        )

        # ROCE calculation (EBIT / (Total Assets - Current Liabilities))
        if is_financial:
            ratios["roce"] = RatioItem(
                key="roce",
                name="Return on Capital Employed (ROCE)",
                category="profitability",
                value=None,
                display_value="Not applicable (financial sector)",
                unit="%",
                description="ROCE is not applicable for banking and finance companies.",
                status="not_applicable",
                status_message="Not applicable (financial sector)",
                is_applicable=False
            )
        else:
            ebit_map = self._extract_metric_from_statement(financials, ["Operating Income", "EBIT"])
            ta_map = self._extract_metric_from_statement(balance_sheet, ["Total Assets"])
            cl_map = self._extract_metric_from_statement(balance_sheet, ["Current Liabilities", "Total Current Liabilities"])
            dates = sorted([d for d, v in ta_map.items() if v is not None], reverse=True)
            roce_val = None
            if dates:
                d0 = dates[0]
                ebit = ebit_map.get(d0)
                ta = ta_map.get(d0)
                cl = cl_map.get(d0, 0.0) or 0.0
                cap_employed = (ta - cl) if (ta and ta > cl) else None
                if ebit is not None and cap_employed and cap_employed > 0:
                    roce_val = round((ebit / cap_employed) * 100.0, 2)
            ratios["roce"] = RatioItem(
                key="roce",
                name="Return on Capital Employed (ROCE)",
                category="profitability",
                value=roce_val,
                display_value=f"{roce_val:.2f}%" if roce_val is not None else "N/A",
                unit="%",
                description="Operating efficiency on total capital deployed in business operations.",
                benchmark="> 15%",
                status="good" if (roce_val and roce_val >= 15) else ("neutral" if (roce_val and roce_val > 0) else "poor"),
                is_applicable=True
            )

        npm_val = info.get("profitMargins")
        npm_pct = round(float(npm_val) * 100.0, 2) if npm_val else None
        ratios["net_profit_margin"] = RatioItem(
            key="net_profit_margin",
            name="Net Profit Margin",
            category="profitability",
            value=npm_pct,
            display_value=f"{npm_pct:.2f}%" if npm_pct is not None else "N/A",
            unit="%",
            description="Percentage of top-line revenue retained as bottom-line net profit.",
            benchmark="> 10%",
            status="good" if (npm_pct and npm_pct >= 10) else ("neutral" if (npm_pct and npm_pct > 0) else "poor"),
            is_applicable=True
        )

        opm_val = info.get("operatingMargins")
        opm_pct = round(float(opm_val) * 100.0, 2) if opm_val else None
        ratios["operating_margin"] = RatioItem(
            key="operating_margin",
            name="Operating Margin",
            category="profitability",
            value=opm_pct,
            display_value=f"{opm_pct:.2f}%" if opm_pct is not None else "N/A",
            unit="%",
            description="Operating earnings before interest and taxes as a share of revenue.",
            benchmark="> 12%",
            status="good" if (opm_pct and opm_pct >= 12) else ("neutral" if (opm_pct and opm_pct > 0) else "poor"),
            is_applicable=True
        )

        # Leverage & Liquidity
        if is_financial:
            ratios["debt_to_equity"] = RatioItem(
                key="debt_to_equity",
                name="Debt-to-Equity (D/E)",
                category="solvency",
                value=None,
                display_value="Not applicable (financial sector)",
                unit="x",
                description="Debt-to-Equity is not applicable to banks or NBFCs where customer deposits represent core operational leverage.",
                status="not_applicable",
                status_message="Not applicable (financial sector)",
                is_applicable=False
            )
            ratios["interest_coverage"] = RatioItem(
                key="interest_coverage",
                name="Interest Coverage Ratio",
                category="solvency",
                value=None,
                display_value="Not applicable (financial sector)",
                unit="x",
                description="Interest coverage is not applicable to financial institutions (interest paid is part of cost of funds).",
                status="not_applicable",
                status_message="Not applicable (financial sector)",
                is_applicable=False
            )
            ratios["current_ratio"] = RatioItem(
                key="current_ratio",
                name="Current Ratio",
                category="solvency",
                value=None,
                display_value="Not applicable (financial sector)",
                unit="x",
                description="Current Ratio is not standard for banks/financial institutions.",
                status="not_applicable",
                status_message="Not applicable (financial sector)",
                is_applicable=False
            )
        else:
            de_raw = info.get("debtToEquity")
            de_val = round(float(de_raw) / 100.0, 2) if de_raw is not None else None
            ratios["debt_to_equity"] = RatioItem(
                key="debt_to_equity",
                name="Debt-to-Equity (D/E)",
                category="solvency",
                value=de_val,
                display_value=f"{de_val:.2f}x" if de_val is not None else "N/A",
                unit="x",
                description="Total debt liabilities divided by total shareholder equity capital.",
                benchmark="< 1.0x",
                status="good" if (de_val is not None and de_val <= 1.0) else ("neutral" if (de_val is not None and de_val <= 2.0) else "poor"),
                is_applicable=True
            )

            # Interest coverage = Operating Income / Interest Expense
            # Never fabricate coverage when Interest Expense is missing (None).
            ebit_map = self._extract_metric_from_statement(financials, ["Operating Income", "EBIT"])
            int_map = self._extract_metric_from_statement(financials, ["Interest Expense", "Interest Expense Non Operating"])
            dates = sorted([d for d, v in ebit_map.items() if v is not None], reverse=True)
            ic_val = None
            if dates:
                d0 = dates[0]
                ebit = ebit_map.get(d0)
                raw_int = int_map.get(d0)
                if ebit is not None and raw_int is not None:
                    int_exp = abs(float(raw_int))
                    if int_exp > 0:
                        ic_val = round(ebit / int_exp, 2)
            ratios["interest_coverage"] = RatioItem(
                key="interest_coverage",
                name="Interest Coverage Ratio",
                category="solvency",
                value=ic_val,
                display_value=f"{ic_val:.2f}x" if ic_val is not None else "N/A",
                unit="x",
                description="Ability to service annual borrowing interest payments from operating income.",
                benchmark="> 3.0x",
                status="good" if (ic_val is not None and ic_val >= 3.0) else ("neutral" if (ic_val is not None and ic_val >= 1.5) else ("poor" if ic_val is not None else "neutral")),
                is_applicable=True
            )

            cr_val = info.get("currentRatio")
            ratios["current_ratio"] = RatioItem(
                key="current_ratio",
                name="Current Ratio",
                category="solvency",
                value=round(float(cr_val), 2) if cr_val else None,
                display_value=f"{cr_val:.2f}x" if cr_val else "N/A",
                unit="x",
                description="Short-term solvency ratio: total current assets divided by current liabilities.",
                benchmark="> 1.5x",
                status="good" if (cr_val and cr_val >= 1.5) else ("neutral" if (cr_val and cr_val >= 1.0) else "poor"),
                is_applicable=True
            )

        # Per Share & Dividends
        # Newer yfinance returns `dividendYield` already in percentage (e.g. 1.66 for 1.66%),
        # whereas `trailingAnnualDividendYield` is always a decimal (e.g. 0.0166).
        div_pct = self.extract_dividend_yield_pct(info)
        ratios["dividend_yield"] = RatioItem(
            key="dividend_yield",
            name="Dividend Yield",
            category="efficiency",
            value=div_pct,
            display_value=f"{div_pct:.2f}%" if div_pct is not None else "N/A",
            unit="%",
            description="Annual dividend payout as a percentage of current share price.",
            benchmark="> 1.5%",
            status="good" if (div_pct is not None and div_pct >= 1.5) else "neutral",
            is_applicable=True
        )

        eps_trail = info.get("trailingEps")
        ratios["trailing_eps"] = RatioItem(
            key="trailing_eps",
            name="Diluted Trailing EPS",
            category="efficiency",
            value=round(float(eps_trail), 2) if eps_trail else None,
            display_value=f"{eps_trail:.2f}" if eps_trail else "N/A",
            unit="",
            description="Diluted Net Earnings per Share over the trailing 12-month period.",
            benchmark="Positive",
            status="good" if (eps_trail and eps_trail > 0) else "poor",
            is_applicable=True
        )

        # 3. Multi-Year Annual Trends
        annual_trends: List[AnnualFinancialTrend] = []
        rev_a = self._extract_metric_from_statement(financials, ["Total Revenue", "Operating Revenue", "Revenue"])
        opinc_a = self._extract_metric_from_statement(financials, ["Operating Income", "EBIT"])
        ni_a = self._extract_metric_from_statement(financials, ["Net Income", "Net Income Common Stockholders"])
        eps_a = self._extract_metric_from_statement(financials, ["Diluted EPS", "Basic EPS"])
        cfo_a = self._extract_metric_from_statement(cashflow, ["Operating Cash Flow", "Total Cash From Operating Activities"])
        fcf_a = self._extract_metric_from_statement(cashflow, ["Free Cash Flow"])

        annual_sets = [set(m.keys()) for m in [rev_a, ni_a, opinc_a] if m]
        annual_dates = sorted(list(set().union(*annual_sets)), reverse=True)[:5] if annual_sets else []
        for p in annual_dates:
            r = rev_a.get(p)
            op = opinc_a.get(p)
            ni = ni_a.get(p)
            op_m = round((op / r) * 100.0, 2) if (op and r and r > 0) else None
            ni_m = round((ni / r) * 100.0, 2) if (ni and r and r > 0) else None
            annual_trends.append(AnnualFinancialTrend(
                year=p[:4] if len(p) >= 4 else p,
                revenue=r,
                operating_income=op,
                net_income=ni,
                operating_margin_pct=op_m,
                net_margin_pct=ni_m,
                diluted_eps=eps_a.get(p),
                operating_cash_flow=cfo_a.get(p),
                free_cash_flow=fcf_a.get(p)
            ))

        # 4. Multi-Quarter Financial Trends
        quarterly_trends: List[QuarterlyFinancialTrend] = []
        rev_q = self._extract_metric_from_statement(quarterly_financials, ["Total Revenue", "Operating Revenue", "Revenue"])
        ni_q = self._extract_metric_from_statement(quarterly_financials, ["Net Income", "Net Income Common Stockholders"])
        eps_q = self._extract_metric_from_statement(quarterly_financials, ["Diluted EPS", "Basic EPS"])

        quarterly_sets = [set(m.keys()) for m in [rev_q, ni_q] if m]
        quarterly_dates = sorted(list(set().union(*quarterly_sets)), reverse=True)[:5] if quarterly_sets else []
        for i, q in enumerate(quarterly_dates):
            r = rev_q.get(q)
            ni = ni_q.get(q)
            eps = eps_q.get(q)

            # YoY: compare with quarter 4 periods prior
            yoy_rev = None
            yoy_ni = None
            if i + 4 < len(quarterly_dates):
                old_q = quarterly_dates[i + 4]
                r_old = rev_q.get(old_q)
                ni_old = ni_q.get(old_q)
                if r and r_old and r_old > 0:
                    yoy_rev = round(((r - r_old) / r_old) * 100.0, 2)
                if ni and ni_old and ni_old > 0:
                    yoy_ni = round(((ni - ni_old) / ni_old) * 100.0, 2)

            # QoQ: compare with immediately preceding quarter (i + 1)
            qoq_rev = None
            qoq_ni = None
            if i + 1 < len(quarterly_dates):
                prev_q = quarterly_dates[i + 1]
                r_prev = rev_q.get(prev_q)
                ni_prev = ni_q.get(prev_q)
                if r and r_prev and r_prev > 0:
                    qoq_rev = round(((r - r_prev) / r_prev) * 100.0, 2)
                if ni and ni_prev and ni_prev > 0:
                    qoq_ni = round(((ni - ni_prev) / ni_prev) * 100.0, 2)

            quarterly_trends.append(QuarterlyFinancialTrend(
                quarter=q,
                revenue=r,
                net_income=ni,
                diluted_eps=eps,
                yoy_revenue_growth_pct=yoy_rev,
                qoq_revenue_growth_pct=qoq_rev,
                yoy_net_income_growth_pct=yoy_ni,
                qoq_net_income_growth_pct=qoq_ni
            ))

        # 5. Shareholding Pattern
        insiders = info.get("heldPercentInsiders")
        institutions = info.get("heldPercentInstitutions")
        ins_pct = round(float(insiders) * 100.0, 2) if insiders is not None else None
        inst_pct = round(float(institutions) * 100.0, 2) if institutions is not None else None
        pub_pct = None
        if ins_pct is not None and inst_pct is not None:
            pub_pct = max(0.0, round(100.0 - (ins_pct + inst_pct), 2))

        shareholding = ShareholdingPattern(
            insiders_pct=ins_pct,
            institutions_pct=inst_pct,
            fii_pct=None,
            fii_status="Not available from current data source",
            dii_pct=None,
            dii_status="Not available from current data source",
            promoter_pledging_pct=None,
            promoter_pledging_status="Not available from current data source",
            public_other_pct=pub_pct,
            note="Yahoo Finance does not supply FII/DII institutional breakdown or promoter pledging figures for Indian exchanges. Dedicated domestic provider interface prepared."
        )

        # 6. Approximate Valuation Percentile
        curr_pe = info.get("trailingPE")
        val_percentile = await self.calculate_approximate_valuation_percentile(clean_ticker, eps_trail, curr_pe)

        # 7. Solvency & Quality Scores: Piotroski & Altman
        piotroski = self.calculate_piotroski_f_score(financials, balance_sheet, cashflow, is_financial)
        altman = self.calculate_altman_z_score(financials, balance_sheet, info, is_financial)

        # 8. Composite 0-100 Fundamental Score
        fund_score = self.calculate_fundamental_score(ratios, piotroski, altman, val_percentile, annual_trends, is_financial)

        # 9. Combined Verdict (Technical + Fundamental)
        from backend.app.services.market_hours import compute_provisional_status, extract_last_bar_date
        tech_score = 0.0
        tech_is_provisional = False
        tech_as_of: Optional[str] = None
        try:
            hist_df = await data_service.get_history_df(clean_ticker, range_val="1y", interval="1d", db=db)
            if len(hist_df) >= 20:
                last_dt = extract_last_bar_date(hist_df)
                tech_is_provisional, tech_as_of = compute_provisional_status(clean_ticker, last_dt)
                snap = IndicatorService.get_summary_snapshot(hist_df)
                pats = TrendService.detect_candlestick_patterns(hist_df, lookback=10)
                sig_res = TrendService.calculate_signal_score(hist_df, snap, pats)
                tech_score = sig_res.get("score", 0.0)
        except Exception as e:
            logger.warning(f"Error calculating technical signal for combined verdict: {e}")

        combined_verdict = self.calculate_combined_verdict(fund_score.total_score, tech_score)
        combined_verdict.is_provisional = tech_is_provisional
        combined_verdict.as_of = tech_as_of

        disclaimer = (
            "EDUCATIONAL AND RESEARCH TOOL ONLY • NOT FINANCIAL ADVICE. "
            "MarketLens AI probabilistic metrics are generated algorithmically from public financial reports. "
            "Past accounting metrics and quantitative scoring models do not guarantee future returns."
        )

        earnings_quality = self.assess_earnings_quality(
            info=info,
            financials=financials,
            quarterly_financials=quarterly_financials,
        )

        return StockFundamentalsResponse(
            ticker=clean_ticker,
            company_name=company_name,
            sector=sector,
            industry=industry,
            currency=currency,
            is_financial_sector=is_financial,
            ratios=list(ratios.values()),
            annual_trends=annual_trends,
            quarterly_trends=quarterly_trends,
            shareholding=shareholding,
            valuation_percentile=val_percentile,
            piotroski_f_score=piotroski,
            altman_z_score=altman,
            fundamental_score=fund_score,
            combined_verdict=combined_verdict,
            earnings_quality=earnings_quality,
            last_refreshed=last_refreshed,
            disclaimer=disclaimer
        )

fundamental_service = FundamentalService()
