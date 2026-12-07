"""
Phase 8 Facts Bundle Service.

Assembles ONE canonical JSON "facts bundle" per ticker strictly from existing
MarketLens AI computed services — zero external scraping, zero fabricated values.
Every fact has a stable key (e.g. `fundamentals.roe_pct`), value, unit, as_of timestamp,
and an explicit `reason` whenever `value is None`. Cached with existing 5-minute TTL.
"""
from __future__ import annotations

import datetime
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.schemas.ai_layer import FactItem, FactsBundleResponse, NewsHeadlineItem
from backend.app.services.advanced_analysis_service import advanced_analysis_service
from backend.app.services.data_service import data_service
from backend.app.services.fundamental_service import fundamental_service
from backend.app.services.indicator_service import IndicatorService
from backend.app.services.market_hours import (
    compute_provisional_status,
    detect_exchange_market,
    extract_last_bar_date,
)
from backend.app.services.news_trend_service import (
    analyze_real_news_with_scope,
    upsert_daily_sentiment_snapshot,
)
from backend.app.services import peer_service, rs_service
from backend.app.services.trend_service import TrendService

logger = logging.getLogger(__name__)


def _add_fact(
    facts: Dict[str, FactItem],
    key: str,
    value: Any,
    unit: str,
    as_of: str,
    reason_if_none: str = "Not available from current data source",
) -> None:
    facts[key] = FactItem(
        key=key,
        value=value,
        unit=unit,
        as_of=as_of,
        reason=None if value is not None else reason_if_none,
    )


class FactsBundleService:
    def __init__(self) -> None:
        # {ticker: (monotonic_ts, FactsBundleResponse)}
        self._cache: Dict[str, Tuple[float, FactsBundleResponse]] = {}

    def clear_cache(self, ticker: Optional[str] = None) -> None:
        if ticker:
            self._cache.pop(ticker.strip().upper(), None)
        else:
            self._cache.clear()

    async def get_facts_bundle(
        self,
        ticker: str,
        db: Optional[AsyncSession] = None,
        force_refresh: bool = False,
    ) -> FactsBundleResponse:
        clean_ticker = ticker.strip().upper()
        now_m = time.monotonic()
        cached = self._cache.get(clean_ticker)
        if not force_refresh and cached and (now_m - cached[0]) < settings.CACHE_EXPIRATION_SECONDS:
            return cached[1]

        now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        facts: Dict[str, FactItem] = {}
        is_provisional = False

        # 1. Basic Ticker Info
        info: Dict[str, Any] = {}
        try:
            info = await data_service.get_ticker_info(clean_ticker)
        except Exception as exc:
            logger.warning("Facts bundle info fetch failed for %s: %s", clean_ticker, exc)

        currency = info.get("currency") or ("INR" if clean_ticker.endswith((".NS", ".BO")) else "USD")
        company_name = info.get("name") or clean_ticker
        sector = info.get("sector") if info.get("sector") not in (None, "", "N/A") else None
        industry = info.get("industry") if info.get("industry") not in (None, "", "N/A") else None

        _add_fact(facts, "info.ticker", clean_ticker, "", now_iso)
        _add_fact(facts, "info.name", company_name, "", now_iso)
        _add_fact(facts, "info.exchange", info.get("exchange"), "", now_iso)
        _add_fact(facts, "info.currency", currency, "", now_iso)
        _add_fact(facts, "info.sector", sector, "", now_iso, "Sector not provided by data source")
        _add_fact(facts, "info.industry", industry, "", now_iso, "Industry not provided by data source")
        _add_fact(facts, "info.market_cap", info.get("market_cap"), currency, now_iso)

        # 2. Canonical 1Y Price, Technical Indicators, Trend & Signal Score
        df_1y = None
        try:
            df_1y = await data_service.get_history_df(clean_ticker, range_val="1y", interval="1d", db=db)
        except Exception as exc:
            logger.warning("Facts bundle 1y history failed for %s: %s", clean_ticker, exc)

        curr_price = info.get("current_price")
        if df_1y is not None and len(df_1y) >= 20:
            last_dt = extract_last_bar_date(df_1y)
            is_provisional, sig_as_of = compute_provisional_status(clean_ticker, last_dt)
            snap = IndicatorService.get_summary_snapshot(df_1y)
            patterns = TrendService.detect_candlestick_patterns(df_1y, lookback=10)
            classification = TrendService.classify_trend(df_1y, snap)
            sig = TrendService.calculate_signal_score(df_1y, snap, patterns)

            if curr_price is None:
                curr_price = snap.get("close")

            high_52w = info.get("fifty_two_week_high") or float(df_1y["High"].max())
            low_52w = info.get("fifty_two_week_low") or float(df_1y["Low"].min())
            pct_from_hi = round(((curr_price - high_52w) / high_52w) * 100.0, 2) if (curr_price and high_52w) else None
            pct_from_lo = round(((curr_price - low_52w) / low_52w) * 100.0, 2) if (curr_price and low_52w) else None

            _add_fact(facts, "price.current", round(float(curr_price), 2) if curr_price is not None else None, currency, sig_as_of)
            _add_fact(facts, "price.change_pct_1d", round(float(snap.get("return_1d_pct", 0.0)), 2), "%", sig_as_of)
            _add_fact(facts, "price.change_pct_1m", round(float(snap.get("return_1m_pct", 0.0)), 2), "%", sig_as_of)
            _add_fact(facts, "price.high_52w", round(float(high_52w), 2) if high_52w else None, currency, sig_as_of)
            _add_fact(facts, "price.low_52w", round(float(low_52w), 2) if low_52w else None, currency, sig_as_of)
            _add_fact(facts, "price.pct_from_52w_high", pct_from_hi, "%", sig_as_of)
            _add_fact(facts, "price.pct_from_52w_low", pct_from_lo, "%", sig_as_of)

            _add_fact(facts, "signal.score", sig["score"], "pts", sig_as_of)
            _add_fact(facts, "signal.category", sig["category"], "", sig_as_of)
            _add_fact(facts, "signal.is_provisional", is_provisional, "", sig_as_of)
            for comp in sig.get("components", []):
                cname = comp["name"].lower()
                if "moving average" in cname:
                    ckey = "signal.ma_alignment_score"
                elif "rsi" in cname:
                    ckey = "signal.rsi_score"
                elif "macd" in cname:
                    ckey = "signal.macd_score"
                elif "trend strength" in cname or "adx" in cname:
                    ckey = "signal.adx_score"
                elif "bollinger" in cname:
                    ckey = "signal.bb_score"
                else:
                    ckey = "signal.pattern_score"
                _add_fact(facts, ckey, comp["score"], "pts", sig_as_of)

            _add_fact(facts, "indicators.rsi_14", snap.get("rsi_14"), "", sig_as_of)
            _add_fact(facts, "indicators.macd", snap.get("macd"), "", sig_as_of)
            _add_fact(facts, "indicators.macd_signal", snap.get("macd_signal"), "", sig_as_of)
            _add_fact(facts, "indicators.macd_hist", snap.get("macd_hist"), "", sig_as_of)
            _add_fact(facts, "indicators.sma_20", snap.get("sma_20"), currency, sig_as_of)
            _add_fact(facts, "indicators.sma_50", snap.get("sma_50"), currency, sig_as_of)
            _add_fact(facts, "indicators.sma_200", snap.get("sma_200"), currency, sig_as_of)
            _add_fact(facts, "indicators.adx", snap.get("adx"), "", sig_as_of)
            _add_fact(facts, "indicators.atr_14", snap.get("atr_14"), currency, sig_as_of)
            _add_fact(facts, "indicators.bb_percent_b", snap.get("bb_percent_b"), "", sig_as_of)
            _add_fact(facts, "indicators.annualized_volatility_pct", snap.get("annualized_volatility_pct"), "%", sig_as_of)

            _add_fact(facts, "trend.primary_trend", classification.get("primary_trend"), "", sig_as_of)
            _add_fact(facts, "trend.trend_strength", classification.get("trend_strength"), "", sig_as_of)
            cross_ev = classification.get("cross_event")
            _add_fact(
                facts,
                "trend.cross_event",
                cross_ev.get("label") if isinstance(cross_ev, dict) else None,
                "",
                sig_as_of,
                "No recent Golden Cross or Death Cross detected",
            )
        else:
            for k in (
                "price.current", "signal.score", "signal.category",
                "indicators.rsi_14", "indicators.macd", "trend.primary_trend",
            ):
                _add_fact(facts, k, None, "", now_iso, "Insufficient daily price history (<20 bars)")

        # 3. Multi-Timeframe Summary
        try:
            mtf = await advanced_analysis_service.get_multi_timeframe(clean_ticker, db=db)
            _add_fact(facts, "mtf.agreement_summary", mtf.agreement_summary, "", now_iso)
            for tf in mtf.timeframes:
                _add_fact(
                    facts,
                    f"mtf.{tf.timeframe}_score",
                    tf.signal_score,
                    "pts",
                    tf.as_of or now_iso,
                    tf.note or "Not enough history",
                )
                _add_fact(
                    facts,
                    f"mtf.{tf.timeframe}_trend",
                    tf.trend_state if tf.available else None,
                    "",
                    tf.as_of or now_iso,
                    tf.note or "Not enough history",
                )
        except Exception as exc:
            logger.warning("Facts bundle MTF failed for %s: %s", clean_ticker, exc)
            _add_fact(facts, "mtf.agreement_summary", None, "", now_iso, "Multi-timeframe data unavailable")

        # 4. Advanced Indicator States (Supertrend, SAR, Ichimoku)
        try:
            adv = await advanced_analysis_service.get_advanced_indicators(clean_ticker, range_val="1y", db=db)
            _add_fact(facts, "advanced.supertrend_direction", adv.supertrend.current_direction, "", now_iso)
            _add_fact(facts, "advanced.parabolic_sar_trend", adv.parabolic_sar.current_trend, "", now_iso)
            _add_fact(facts, "advanced.ichimoku_cloud_state", adv.ichimoku.cloud_state, "", now_iso)
        except Exception as exc:
            logger.warning("Facts bundle advanced indicators failed for %s: %s", clean_ticker, exc)
            for k in ("advanced.supertrend_direction", "advanced.parabolic_sar_trend", "advanced.ichimoku_cloud_state"):
                _add_fact(facts, k, None, "", now_iso, "Advanced indicators unavailable")

        # 5. Fundamentals (Ratios, Scores, Financial Sector Applicability, Earnings Quality)
        try:
            fund = await fundamental_service.get_fundamentals(clean_ticker, db=db)
            f_as_of = fund.last_refreshed or now_iso
            ratio_map = {r.key: r for r in fund.ratios}

            def _add_ratio(fact_key: str, r_key: str, unit: str) -> None:
                item = ratio_map.get(r_key)
                if item is None:
                    _add_fact(facts, fact_key, None, unit, f_as_of, "Not available from current data source")
                elif not item.is_applicable:
                    _add_fact(facts, fact_key, None, unit, f_as_of, "Not applicable for financial-sector firms")
                else:
                    _add_fact(facts, fact_key, item.value, unit, f_as_of, "Not available from current data source")

            _add_ratio("fundamentals.trailing_pe", "trailing_pe", "x")
            _add_ratio("fundamentals.forward_pe", "forward_pe", "x")
            _add_ratio("fundamentals.price_to_book", "price_to_book", "x")
            _add_ratio("fundamentals.ev_ebitda", "ev_ebitda", "x")
            _add_ratio("fundamentals.roe_pct", "roe", "%")
            _add_ratio("fundamentals.roce_pct", "roce", "%")
            _add_ratio("fundamentals.debt_to_equity", "debt_to_equity", "x")
            _add_ratio("fundamentals.interest_coverage", "interest_coverage", "x")
            _add_ratio("fundamentals.operating_margin_pct", "operating_margin", "%")
            _add_ratio("fundamentals.net_margin_pct", "net_margin", "%")
            _add_ratio("fundamentals.dividend_yield_pct", "dividend_yield", "%")
            _add_ratio("fundamentals.current_ratio", "current_ratio", "x")
            _add_ratio("fundamentals.eps_trailing", "eps", currency)

            _add_fact(facts, "fundamentals.fundamental_score", fund.fundamental_score.total_score, "/100", f_as_of)
            _add_fact(facts, "fundamentals.fundamental_rating", fund.fundamental_score.rating, "", f_as_of)
            _add_fact(facts, "fundamentals.is_financial_sector", fund.is_financial_sector, "", f_as_of)
            _add_fact(
                facts,
                "fundamentals.piotroski_f_score",
                fund.piotroski_f_score.score if fund.piotroski_f_score.is_applicable else None,
                "/9",
                f_as_of,
                "Not applicable for financial-sector firms" if not fund.piotroski_f_score.is_applicable else "Insufficient financial statements",
            )
            _add_fact(
                facts,
                "fundamentals.altman_z_score",
                fund.altman_z_score.score if fund.altman_z_score.is_applicable else None,
                "",
                f_as_of,
                "Not applicable for financial-sector firms" if not fund.altman_z_score.is_applicable else "Insufficient balance-sheet rows",
            )
            _add_fact(facts, "fundamentals.altman_zone", fund.altman_z_score.zone, "", f_as_of)
            eq = fund.earnings_quality
            _add_fact(facts, "fundamentals.earnings_quality_warning", bool(eq.has_warning) if eq else False, "", f_as_of)
            _add_fact(
                facts,
                "fundamentals.earnings_quality_message",
                eq.message if (eq and eq.has_warning) else None,
                "",
                f_as_of,
                "No non-operating earnings-quality distortion flagged",
            )
            _add_fact(
                facts,
                "fundamentals.valuation_percentile_pct",
                fund.valuation_percentile.percentile if fund.valuation_percentile else None,
                "%",
                f_as_of,
                "Insufficient trailing P/E history for percentile",
            )
            # Explicit unavailable Indian ownership fields (honesty rule)
            _add_fact(
                facts,
                "fundamentals.fii_dii_pledging",
                None,
                "",
                f_as_of,
                "Not available from current data source (yfinance does not provide Indian FII/DII or promoter pledging)",
            )
        except Exception as exc:
            logger.warning("Facts bundle fundamentals failed for %s: %s", clean_ticker, exc)
            _add_fact(facts, "fundamentals.fundamental_score", None, "/100", now_iso, "Fundamentals temporarily unavailable")

        # 6. Relative Strength Summary
        try:
            rs = await rs_service.get_relative_strength(clean_ticker, sector=sector, period="1y")
            rs_points = rs.get("rs_vs_benchmark") or []
            rs_3m_change: Optional[float] = None
            if len(rs_points) >= 2:
                window_3m = rs_points[-63:] if len(rs_points) >= 63 else rs_points
                rs_3m_change = round(float(window_3m[-1]["rs"]) - float(window_3m[0]["rs"]), 2)
            _add_fact(facts, "relative_strength.benchmark", rs.get("benchmark"), "", rs.get("last_refreshed") or now_iso)
            _add_fact(facts, "relative_strength.latest_rs_1y", rs.get("latest_rs_vs_benchmark"), "pts", rs.get("last_refreshed") or now_iso)
            _add_fact(facts, "relative_strength.rs_3m_change_pts", rs_3m_change, "pts", rs.get("last_refreshed") or now_iso)
            _add_fact(facts, "relative_strength.summary", rs.get("summary"), "", rs.get("last_refreshed") or now_iso)
        except Exception as exc:
            logger.warning("Facts bundle relative strength failed for %s: %s", clean_ticker, exc)
            _add_fact(facts, "relative_strength.rs_3m_change_pts", None, "pts", now_iso, "Relative strength unavailable")

        # 7. Curated Peers
        try:
            peer_list = peer_service.get_peers(clean_ticker, sector=sector, industry=industry)
            _add_fact(
                facts,
                "peers.tickers",
                ", ".join(peer_list) if peer_list else None,
                "",
                now_iso,
                "No curated peers available in peer_map.json",
            )
            _add_fact(facts, "peers.count", len(peer_list), "", now_iso)
        except Exception as exc:
            logger.warning("Facts bundle peers failed for %s: %s", clean_ticker, exc)
            _add_fact(facts, "peers.tickers", None, "", now_iso, "Peer lookup unavailable")

        # 8. Market Context (relevant market: India vs US)
        try:
            mc = await advanced_analysis_service.get_market_context()
            mkt_key = "india" if detect_exchange_market(clean_ticker) == "IN" else "us"
            idx_item = next((i for i in mc.items if i.market == mkt_key and i.kind == "index"), None)
            vix_item = next((i for i in mc.items if i.market == mkt_key and i.kind == "volatility"), None)
            _add_fact(facts, "market_context.index_name", idx_item.name if idx_item else None, "", mc.last_refreshed)
            _add_fact(facts, "market_context.index_level", idx_item.level if idx_item else None, "", mc.last_refreshed)
            _add_fact(facts, "market_context.index_1m_pct", idx_item.change_1m_pct if idx_item else None, "%", mc.last_refreshed)
            _add_fact(facts, "market_context.vix_name", vix_item.name if vix_item else None, "", mc.last_refreshed)
            _add_fact(facts, "market_context.vix_level", vix_item.level if vix_item else None, "", mc.last_refreshed)
            _add_fact(facts, "market_context.vix_1y_percentile", vix_item.vix_1y_percentile if vix_item else None, "%", mc.last_refreshed)
        except Exception as exc:
            logger.warning("Facts bundle market context failed for %s: %s", clean_ticker, exc)
            _add_fact(facts, "market_context.vix_level", None, "", now_iso, "Market context unavailable")

        # 9. Real News Headlines & Sentiment (and upsert daily snapshot if DB provided)
        headlines: List[NewsHeadlineItem] = []
        try:
            real_arts = await analyze_real_news_with_scope(clean_ticker, company_name=company_name, limit=10)
            if real_arts:
                if db is not None:
                    try:
                        await upsert_daily_sentiment_snapshot(db, clean_ticker, real_arts, company_name=company_name)
                    except Exception:
                        pass
                scores = [a["score"] for a in real_arts]
                avg_c = round(sum(scores) / len(scores), 3)
                comp_cnt = sum(1 for a in real_arts if a["scope"] == "company")
                mkt_cnt = len(real_arts) - comp_cnt
                lbl = "Bullish" if avg_c >= 0.10 else ("Bearish" if avg_c <= -0.10 else "Neutral")
                _add_fact(facts, "news.sentiment_label", lbl, "", now_iso)
                _add_fact(facts, "news.avg_compound", avg_c, "", now_iso)
                _add_fact(facts, "news.headline_count", len(real_arts), "", now_iso)
                _add_fact(facts, "news.company_specific_count", comp_cnt, "", now_iso)
                _add_fact(facts, "news.market_wide_count", mkt_cnt, "", now_iso)
                headlines = [
                    NewsHeadlineItem(
                        title=a["title"],
                        publisher=a["publisher"],
                        date=a["date"],
                        score=a["score"],
                        sentiment=a["sentiment"],
                        scope=a["scope"],
                    )
                    for a in real_arts
                ]
            else:
                _add_fact(facts, "news.sentiment_label", None, "", now_iso, "No recent headlines returned by Yahoo Finance")
                _add_fact(facts, "news.avg_compound", None, "", now_iso, "No recent headlines returned by Yahoo Finance")
                _add_fact(facts, "news.headline_count", 0, "", now_iso)
        except Exception as exc:
            logger.warning("Facts bundle news failed for %s: %s", clean_ticker, exc)
            _add_fact(facts, "news.sentiment_label", None, "", now_iso, "News feed temporarily unavailable")

        missing_keys = sorted(k for k, v in facts.items() if v.value is None)
        bundle = FactsBundleResponse(
            ticker=clean_ticker,
            as_of=now_iso,
            is_provisional=is_provisional,
            facts=facts,
            news_headlines=headlines,
            missing_keys=missing_keys,
            disclaimer=settings.LEGAL_DISCLAIMER,
        )
        self._cache[clean_ticker] = (now_m, bundle)
        return bundle


facts_bundle_service = FactsBundleService()
