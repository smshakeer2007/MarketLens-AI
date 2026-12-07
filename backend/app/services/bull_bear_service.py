"""
Phase 8 Deterministic Bull vs Bear Service.

Produces a structured side-by-side Bullish vs Bearish (+ Neutral/Unavailable)
breakdown from a ticker's FactsBundleResponse using explicit, transparent rules.
Works with zero LLM calls by default.

Optional `paraphrase=True` mode uses server-side Gemini strictly to rephrase the
existing deterministic bullet prose (adding no new facts or advice) and validates
the rephrased output through the same number-checker and advice-filter.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.schemas.ai_layer import (
    BullBearBullet,
    BullBearResponse,
    FactsBundleResponse,
)
from backend.app.services.ai_chat_service import (
    UNVERIFIED_WARNING_TEXT,
    call_gemini_text,
    contains_recommendation_language,
    verify_numbers_against_bundle,
)
from backend.app.services.facts_bundle_service import facts_bundle_service

logger = logging.getLogger(__name__)


def _val(bundle: FactsBundleResponse, key: str) -> Any:
    item = bundle.facts.get(key)
    return item.value if item is not None else None


def _reason(bundle: FactsBundleResponse, key: str) -> str:
    item = bundle.facts.get(key)
    return (item.reason if item and item.reason else "Not available from current data source")


def build_bull_bear_from_bundle(bundle: FactsBundleResponse) -> BullBearResponse:
    """Pure, deterministic rule engine converting a FactsBundleResponse into Bull vs Bear bullets."""
    bullish: List[BullBearBullet] = []
    bearish: List[BullBearBullet] = []
    neutral: List[BullBearBullet] = []

    def add(
        side: str,
        bid: str,
        category: str,
        metric: str,
        value_display: str,
        rule: str,
        fact_keys: List[str],
        text: str,
    ) -> None:
        b = BullBearBullet(
            id=bid,
            side=side,  # type: ignore[arg-type]
            category=category,
            metric=metric,
            value_display=value_display,
            rule=rule,
            fact_keys=fact_keys,
            text=text,
        )
        if side == "bullish":
            bullish.append(b)
        elif side == "bearish":
            bearish.append(b)
        else:
            neutral.append(b)

    # ── 1. Technicals: Signal Score ───────────────────────────────────────────
    sig = _val(bundle, "signal.score")
    sig_cat = _val(bundle, "signal.category")
    if sig is not None:
        prov_note = " (provisional intraday bar)" if bundle.is_provisional else ""
        if sig >= 20:
            add(
                "bullish", "tech_signal", "Technicals", "Signal Score", f"{sig:+.1f} pts ({sig_cat})",
                "Signal Score >= +20 pts", ["signal.score", "signal.category"],
                f"Composite technical Signal Score is positive at {sig:+.1f} ({sig_cat}){prov_note}.",
            )
        elif sig <= -20:
            add(
                "bearish", "tech_signal", "Technicals", "Signal Score", f"{sig:+.1f} pts ({sig_cat})",
                "Signal Score <= -20 pts", ["signal.score", "signal.category"],
                f"Composite technical Signal Score is negative at {sig:+.1f} ({sig_cat}){prov_note}.",
            )
        else:
            add(
                "neutral", "tech_signal", "Technicals", "Signal Score", f"{sig:+.1f} pts ({sig_cat})",
                "Signal Score between -20 and +20 pts", ["signal.score", "signal.category"],
                f"Composite technical Signal Score is neutral at {sig:+.1f} ({sig_cat}){prov_note}.",
            )

    # ── 2. Technicals: Moving Average Structure (Price vs SMA 50 & SMA 200) ───
    price = _val(bundle, "price.current")
    sma50 = _val(bundle, "indicators.sma_50")
    sma200 = _val(bundle, "indicators.sma_200")
    ccy = _val(bundle, "info.currency") or ""
    if price is not None and sma50 is not None and sma200 is not None:
        if price > sma50 and price > sma200:
            add(
                "bullish", "tech_ma", "Technicals", "Price vs SMA 50 / 200",
                f"{price} > {sma50} & {sma200} {ccy}".strip(),
                "Price above both SMA 50 and SMA 200",
                ["price.current", "indicators.sma_50", "indicators.sma_200"],
                f"Price ({price} {ccy}) trades above both the 50-day SMA ({sma50}) and 200-day SMA ({sma200}).",
            )
        elif price < sma50 and price < sma200:
            add(
                "bearish", "tech_ma", "Technicals", "Price vs SMA 50 / 200",
                f"{price} < {sma50} & {sma200} {ccy}".strip(),
                "Price below both SMA 50 and SMA 200",
                ["price.current", "indicators.sma_50", "indicators.sma_200"],
                f"Price ({price} {ccy}) trades below both the 50-day SMA ({sma50}) and 200-day SMA ({sma200}).",
            )
        else:
            add(
                "neutral", "tech_ma", "Technicals", "Price vs SMA 50 / 200",
                f"Price {price} vs SMA50 {sma50} / SMA200 {sma200}",
                "Price split between SMA 50 and SMA 200",
                ["price.current", "indicators.sma_50", "indicators.sma_200"],
                f"Price ({price} {ccy}) is between the 50-day SMA ({sma50}) and 200-day SMA ({sma200}), showing mixed moving-average positioning.",
            )

    # ── 3. Technicals: RSI(14) & MACD Momentum ────────────────────────────────
    rsi = _val(bundle, "indicators.rsi_14")
    if rsi is not None:
        if rsi >= 70:
            add(
                "bearish", "tech_rsi", "Technicals", "RSI(14)", f"{rsi:.1f}",
                "RSI(14) >= 70 (overbought zone)", ["indicators.rsi_14"],
                f"RSI(14) is {rsi:.1f}, in the overbought zone (>= 70), indicating stretched short-term momentum.",
            )
        elif rsi <= 30:
            add(
                "bearish", "tech_rsi", "Technicals", "RSI(14)", f"{rsi:.1f}",
                "RSI(14) <= 30 (oversold / weak momentum)", ["indicators.rsi_14"],
                f"RSI(14) is {rsi:.1f}, in the oversold zone (<= 30), reflecting heavy recent selling pressure.",
            )
        elif 50 <= rsi < 70:
            add(
                "bullish", "tech_rsi", "Technicals", "RSI(14)", f"{rsi:.1f}",
                "RSI(14) in 50–70 constructive range", ["indicators.rsi_14"],
                f"RSI(14) stands at {rsi:.1f}, reflecting positive momentum without reaching overbought levels.",
            )
        else:
            add(
                "neutral", "tech_rsi", "Technicals", "RSI(14)", f"{rsi:.1f}",
                "RSI(14) in 30–50 subdued range", ["indicators.rsi_14"],
                f"RSI(14) stands at {rsi:.1f}, indicating subdued momentum between 30 and 50.",
            )

    macd_hist = _val(bundle, "indicators.macd_hist")
    if macd_hist is not None:
        if macd_hist > 0:
            add(
                "bullish", "tech_macd", "Technicals", "MACD Histogram", f"{macd_hist:+.3f}",
                "MACD histogram > 0", ["indicators.macd_hist", "indicators.macd"],
                f"MACD histogram is positive ({macd_hist:+.3f}), indicating MACD sits above its signal line.",
            )
        elif macd_hist < 0:
            add(
                "bearish", "tech_macd", "Technicals", "MACD Histogram", f"{macd_hist:+.3f}",
                "MACD histogram < 0", ["indicators.macd_hist", "indicators.macd"],
                f"MACD histogram is negative ({macd_hist:+.3f}), indicating MACD sits below its signal line.",
            )

    # ── 4. Technicals: Multi-Timeframe & Advanced Trend Overlay ───────────────
    mtf_sum = _val(bundle, "mtf.agreement_summary")
    if isinstance(mtf_sum, str) and mtf_sum:
        low = mtf_sum.lower()
        if "bullish" in low and ("all" in low or "3 of 3" in low or "2 of 3" in low):
            add(
                "bullish", "tech_mtf", "Technicals", "Multi-Timeframe Alignment", mtf_sum,
                "Majority of timeframes bullish", ["mtf.agreement_summary"],
                f"Multi-timeframe summary reports upward alignment: {mtf_sum}.",
            )
        elif "bearish" in low and ("all" in low or "3 of 3" in low or "2 of 3" in low):
            add(
                "bearish", "tech_mtf", "Technicals", "Multi-Timeframe Alignment", mtf_sum,
                "Majority of timeframes bearish", ["mtf.agreement_summary"],
                f"Multi-timeframe summary reports downward alignment: {mtf_sum}.",
            )
        else:
            add(
                "neutral", "tech_mtf", "Technicals", "Multi-Timeframe Alignment", mtf_sum,
                "Timeframes mixed or neutral", ["mtf.agreement_summary"],
                f"Multi-timeframe signals are mixed: {mtf_sum}.",
            )

    # ── 5. Fundamentals: Composite Score ──────────────────────────────────────
    f_score = _val(bundle, "fundamentals.fundamental_score")
    f_rating = _val(bundle, "fundamentals.fundamental_rating")
    if f_score is not None:
        if f_score >= 65:
            add(
                "bullish", "fund_score", "Fundamentals", "Fundamental Score", f"{f_score}/100 ({f_rating})",
                "Fundamental Score >= 65/100", ["fundamentals.fundamental_score", "fundamentals.fundamental_rating"],
                f"Fundamental Score is strong at {f_score}/100 ({f_rating}).",
            )
        elif f_score <= 40:
            add(
                "bearish", "fund_score", "Fundamentals", "Fundamental Score", f"{f_score}/100 ({f_rating})",
                "Fundamental Score <= 40/100", ["fundamentals.fundamental_score", "fundamentals.fundamental_rating"],
                f"Fundamental Score is weak at {f_score}/100 ({f_rating}).",
            )
        else:
            add(
                "neutral", "fund_score", "Fundamentals", "Fundamental Score", f"{f_score}/100 ({f_rating})",
                "Fundamental Score between 40 and 65/100", ["fundamentals.fundamental_score", "fundamentals.fundamental_rating"],
                f"Fundamental Score is moderate at {f_score}/100 ({f_rating}).",
            )

    # ── 6. Fundamentals: Profitability (ROE & ROCE) ───────────────────────────
    roe = _val(bundle, "fundamentals.roe_pct")
    if roe is not None:
        if roe >= 15.0:
            add(
                "bullish", "fund_roe", "Fundamentals", "Return on Equity (ROE)", f"{roe:.1f}%",
                "ROE >= 15%", ["fundamentals.roe_pct"],
                f"ROE is {roe:.1f}%, above the 15% benchmark for capital efficiency.",
            )
        elif roe < 8.0:
            add(
                "bearish", "fund_roe", "Fundamentals", "Return on Equity (ROE)", f"{roe:.1f}%",
                "ROE < 8%", ["fundamentals.roe_pct"],
                f"ROE is relatively low at {roe:.1f}% (below 8%).",
            )

    roce = _val(bundle, "fundamentals.roce_pct")
    if roce is not None:
        if roce >= 15.0:
            add(
                "bullish", "fund_roce", "Fundamentals", "ROCE", f"{roce:.1f}%",
                "ROCE >= 15%", ["fundamentals.roce_pct"],
                f"ROCE is {roce:.1f}%, indicating strong pre-tax return on capital employed.",
            )
        elif roce < 8.0:
            add(
                "bearish", "fund_roce", "Fundamentals", "ROCE", f"{roce:.1f}%",
                "ROCE < 8%", ["fundamentals.roce_pct"],
                f"ROCE is low at {roce:.1f}% (below 8%).",
            )
    elif _val(bundle, "fundamentals.is_financial_sector") is True:
        add(
            "neutral", "fund_fin_sector", "Fundamentals", "Financial-Sector Metrics", "N/A (Bank / Financial)",
            "ROCE, D/E, Piotroski & Altman Z not applicable to financials",
            ["fundamentals.is_financial_sector", "fundamentals.roce_pct", "fundamentals.debt_to_equity"],
            "Financial-sector firm: ROCE, Debt/Equity, Piotroski F-Score, and Altman Z-Score are intentionally marked N/A.",
        )

    # ── 7. Fundamentals: Leverage, Piotroski & Altman Z ───────────────────────
    de = _val(bundle, "fundamentals.debt_to_equity")
    if de is not None:
        if de <= 0.5:
            add(
                "bullish", "fund_de", "Fundamentals", "Debt / Equity", f"{de:.2f}x",
                "Debt/Equity <= 0.5x", ["fundamentals.debt_to_equity"],
                f"Conservative balance-sheet leverage with Debt/Equity at {de:.2f}x (<= 0.5x).",
            )
        elif de > 1.5:
            add(
                "bearish", "fund_de", "Fundamentals", "Debt / Equity", f"{de:.2f}x",
                "Debt/Equity > 1.5x", ["fundamentals.debt_to_equity"],
                f"Elevated leverage with Debt/Equity at {de:.2f}x (> 1.5x).",
            )

    piotroski = _val(bundle, "fundamentals.piotroski_f_score")
    if piotroski is not None:
        if piotroski >= 7:
            add(
                "bullish", "fund_piotroski", "Fundamentals", "Piotroski F-Score", f"{piotroski}/9",
                "Piotroski F-Score >= 7/9", ["fundamentals.piotroski_f_score"],
                f"Piotroski F-Score is {piotroski}/9, indicating broad year-over-year financial improvement.",
            )
        elif piotroski <= 3:
            add(
                "bearish", "fund_piotroski", "Fundamentals", "Piotroski F-Score", f"{piotroski}/9",
                "Piotroski F-Score <= 3/9", ["fundamentals.piotroski_f_score"],
                f"Piotroski F-Score is {piotroski}/9, signaling weak recent financial momentum.",
            )

    altman = _val(bundle, "fundamentals.altman_z_score")
    altman_zone = _val(bundle, "fundamentals.altman_zone")
    if altman is not None:
        if altman > 2.99:
            add(
                "bullish", "fund_altman", "Fundamentals", "Altman Z-Score", f"{altman:.2f} ({altman_zone})",
                "Altman Z-Score > 2.99 (Safe zone)", ["fundamentals.altman_z_score", "fundamentals.altman_zone"],
                f"Altman Z-Score of {altman:.2f} sits in the Safe zone (> 2.99).",
            )
        elif altman < 1.81:
            add(
                "bearish", "fund_altman", "Fundamentals", "Altman Z-Score", f"{altman:.2f} ({altman_zone})",
                "Altman Z-Score < 1.81 (Distress zone)", ["fundamentals.altman_z_score", "fundamentals.altman_zone"],
                f"Altman Z-Score of {altman:.2f} sits in the Distress zone (< 1.81), signaling balance-sheet risk.",
            )

    # ── 8. Valuation: Trailing P/E & Historical Percentile ────────────────────
    pe = _val(bundle, "fundamentals.trailing_pe")
    eq_warn = _val(bundle, "fundamentals.earnings_quality_warning")
    if pe is not None and pe > 0:
        if pe <= 20.0:
            caveat = " (note: earnings-quality warning active)" if eq_warn else ""
            add(
                "bullish", "val_pe", "Valuation", "Trailing P/E", f"{pe:.1f}x",
                "Trailing P/E <= 20x", ["fundamentals.trailing_pe"],
                f"Trailing P/E is moderate at {pe:.1f}x (<= 20x){caveat}.",
            )
        elif pe >= 40.0:
            add(
                "bearish", "val_pe", "Valuation", "Trailing P/E", f"{pe:.1f}x",
                "Trailing P/E >= 40x", ["fundamentals.trailing_pe"],
                f"Trailing P/E is elevated at {pe:.1f}x (>= 40x), pricing in high expectations.",
            )

    val_pct = _val(bundle, "fundamentals.valuation_percentile_pct")
    if val_pct is not None:
        if val_pct <= 30.0:
            add(
                "bullish", "val_pct", "Valuation", "Historical P/E Percentile", f"{val_pct:.0f}%",
                "Valuation percentile <= 30th", ["fundamentals.valuation_percentile_pct"],
                f"Current P/E sits at the {val_pct:.0f}th percentile of its own historical range (historically lower multiple).",
            )
        elif val_pct >= 75.0:
            add(
                "bearish", "val_pct", "Valuation", "Historical P/E Percentile", f"{val_pct:.0f}%",
                "Valuation percentile >= 75th", ["fundamentals.valuation_percentile_pct"],
                f"Current P/E sits at the {val_pct:.0f}th percentile of its own historical range (historically rich multiple).",
            )

    # ── 9. Relative Strength vs Benchmark ─────────────────────────────────────
    rs_3m = _val(bundle, "relative_strength.rs_3m_change_pts")
    bench = _val(bundle, "relative_strength.benchmark") or "benchmark"
    if rs_3m is not None:
        if rs_3m > 2.0:
            add(
                "bullish", "rs_3m", "Relative Strength", f"3M RS vs {bench}", f"{rs_3m:+.1f} pts",
                "3M RS change > +2 pts", ["relative_strength.rs_3m_change_pts", "relative_strength.benchmark"],
                f"Outperforming {bench} over the past 3 months (RS change {rs_3m:+.1f} pts).",
            )
        elif rs_3m < -2.0:
            add(
                "bearish", "rs_3m", "Relative Strength", f"3M RS vs {bench}", f"{rs_3m:+.1f} pts",
                "3M RS change < -2 pts", ["relative_strength.rs_3m_change_pts", "relative_strength.benchmark"],
                f"Underperforming {bench} over the past 3 months (RS change {rs_3m:+.1f} pts).",
            )
        else:
            add(
                "neutral", "rs_3m", "Relative Strength", f"3M RS vs {bench}", f"{rs_3m:+.1f} pts",
                "3M RS change within +/-2 pts", ["relative_strength.rs_3m_change_pts", "relative_strength.benchmark"],
                f"Trading roughly in line with {bench} over the past 3 months (RS change {rs_3m:+.1f} pts).",
            )

    # ── 10. Risks & Data Caveats ──────────────────────────────────────────────
    if eq_warn is True:
        eq_msg = _val(bundle, "fundamentals.earnings_quality_message") or (
            "Earnings include large non-operating gains, so P/E and ROE may overstate profitability."
        )
        add(
            "bearish", "risk_earnings_quality", "Risks", "Earnings Quality", "Warning Active",
            "Net margin >> operating margin or large non-operating gains",
            ["fundamentals.earnings_quality_warning", "fundamentals.earnings_quality_message"],
            eq_msg,
        )

    vol = _val(bundle, "indicators.annualized_volatility_pct")
    if vol is not None and vol >= 35.0:
        add(
            "bearish", "risk_vol", "Risks", "Annualized Volatility", f"{vol:.1f}%",
            "Annualized volatility >= 35%", ["indicators.annualized_volatility_pct"],
            f"Elevated historical price volatility at {vol:.1f}% annualized (>= 35%).",
        )

    if bundle.is_provisional:
        add(
            "neutral", "risk_provisional", "Data Notes", "Intraday Bar Status", "Provisional",
            "Exchange open and last daily bar is dated today", ["signal.is_provisional"],
            "The latest daily bar is provisional (intraday); technical scores can shift before market close.",
        )

    # Explicit honest notice for unavailable ownership/pledging data
    add(
        "neutral", "data_fii_dii", "Data Notes", "FII/DII & Promoter Pledging", "Not Available",
        "Unavailable in Yahoo Finance data feed", ["fundamentals.fii_dii_pledging"],
        _reason(bundle, "fundamentals.fii_dii_pledging"),
    )

    return BullBearResponse(
        ticker=bundle.ticker,
        as_of=bundle.as_of,
        is_provisional=bundle.is_provisional,
        bullish=bullish,
        bearish=bearish,
        neutral_or_unavailable=neutral,
        paraphrased=False,
        paraphrase_mode="deterministic",
        unverified_numbers=[],
        verification_warning="",
        disclaimer=settings.LEGAL_DISCLAIMER,
    )


async def get_bull_bear(
    ticker: str,
    paraphrase: bool = False,
    db: Optional[AsyncSession] = None,
    bundle_override: Optional[FactsBundleResponse] = None,
) -> BullBearResponse:
    clean_ticker = ticker.strip().upper()
    bundle = bundle_override or await facts_bundle_service.get_facts_bundle(clean_ticker, db=db)
    result = build_bull_bear_from_bundle(bundle)

    if not paraphrase or not (settings.GEMINI_API_KEY or "").strip():
        return result

    # Optional Gemini paraphrase strictly of existing bullet texts
    bullets_in = [
        {"id": b.id, "text": b.text}
        for b in (result.bullish + result.bearish + result.neutral_or_unavailable)
    ]
    if not bullets_in:
        return result

    sys_prompt = (
        "You are an editor for an educational financial data tool. "
        "Rephrase each bullet's `text` into slightly smoother plain English. "
        "STRICT RULES: Keep EVERY number identical; add ZERO new facts or claims; "
        "NEVER add buy/sell/hold advice or price targets. "
        "Return ONLY valid JSON: an object mapping each bullet `id` to its rephrased string."
    )
    user_prompt = f"Ticker: {clean_ticker}\nBULLETS_JSON:\n{json.dumps(bullets_in, separators=(',', ':'))}"

    try:
        raw = await call_gemini_text(sys_prompt, user_prompt, max_output_tokens=600)
        if not raw:
            return result
        # Strip optional markdown code fences
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        parsed: Dict[str, Any] = json.loads(cleaned)
        if not isinstance(parsed, dict):
            return result

        all_unverified: List[str] = []
        changed_any = False

        for group in (result.bullish, result.bearish, result.neutral_or_unavailable):
            for bullet in group:
                new_txt = parsed.get(bullet.id)
                if not isinstance(new_txt, str) or not new_txt.strip():
                    continue
                new_txt = new_txt.strip()
                # Reject any bullet where model injected recommendation language
                if contains_recommendation_language(new_txt):
                    continue
                unv = verify_numbers_against_bundle(new_txt, bundle)
                for u in unv:
                    if u not in all_unverified:
                        all_unverified.append(u)
                bullet.text = new_txt
                changed_any = True

        if changed_any:
            result.paraphrased = True
            result.paraphrase_mode = "gemini"
            result.unverified_numbers = all_unverified
            result.verification_warning = UNVERIFIED_WARNING_TEXT if all_unverified else ""
    except Exception as exc:
        logger.warning("Bull/Bear paraphrase failed for %s (%s); keeping deterministic bullets", clean_ticker, type(exc).__name__)

    return result
