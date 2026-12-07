"""
Phase 3 Screener unit & integration tests (zero live network calls):
  - Universe file integrity
  - Strict filter-spec validation & unknown field rejection
  - Filter evaluation including missing-value exclusion and counting
  - Preset definitions & transparency
  - Natural-language parser (deterministic fallback + Gemini strict whitelist)
  - Snapshot job per-ticker error isolation
  - Sorting & pagination (including None-last guarantee)
  - REST API endpoints via HTTPX AsyncClient
"""
from __future__ import annotations

import math
import re
from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.app.db.database import Base
from backend.app.main import app
from backend.app.schemas.screener import (
    SCREENER_FIELD_SPECS,
    ScreenerFilter,
    ScreenerQueryRequest,
)
from backend.app.services.screener_service import (
    SCREENER_PRESETS,
    ScreenerService,
    compute_technical_metrics,
    evaluate_filters,
    load_all_universes,
    sort_and_paginate,
)


# ── 1. Universe Integrity ─────────────────────────────────────────────────────

class TestUniverseFiles:
    def test_all_four_universes_present_and_well_formed(self):
        universes = load_all_universes()
        for uid in ("nifty50", "nifty_next50", "india_mid_small", "us_largecap"):
            assert uid in universes, f"Missing universe file {uid}.json"
            u = universes[uid]
            tickers = u["tickers"]
            assert len(tickers) == u["count"]
            assert len(tickers) >= 40
            assert len(set(tickers)) == len(tickers), f"Duplicate tickers in {uid}"
            assert str(u["count"]) in u["name"], f"Universe label must include real count: {u['name']}"
            ticker_re = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,14}(\.(NS|BO))?$")
            for t in tickers:
                assert ticker_re.match(t), f"Malformed ticker {t!r} in {uid}"


# ── 2. Filter-Spec Validation & Rejection of Unknown Fields ───────────────────

class TestFilterValidation:
    def test_rejects_unknown_field(self):
        with pytest.raises(ValidationError, match="Unknown screener field"):
            ScreenerFilter(field="secret_alpha_score", operator="gt", value=10)

    def test_rejects_invalid_operator_for_string_field(self):
        with pytest.raises(ValidationError, match="not allowed"):
            ScreenerFilter(field="sector", operator="gt", value="Technology")

    def test_rejects_invalid_cross_signal_option(self):
        with pytest.raises(ValidationError, match="Invalid value"):
            ScreenerFilter(field="cross_signal", operator="eq", value="triple_cross")

    def test_rejects_between_with_missing_or_inverted_bounds(self):
        with pytest.raises(ValidationError, match="requires both min_value and max_value"):
            ScreenerFilter(field="pe_ratio", operator="between", min_value=5)
        with pytest.raises(ValidationError, match="must be <="):
            ScreenerFilter(field="pe_ratio", operator="between", min_value=30, max_value=10)

    def test_rejects_non_numeric_value_for_numeric_field(self):
        with pytest.raises(ValidationError, match="numeric value"):
            ScreenerFilter(field="roe", operator="gt", value="not_a_number")

    def test_rejects_unsupported_sort_field(self):
        with pytest.raises(ValidationError, match="Unsupported sort_by"):
            ScreenerQueryRequest(universe="nifty50", sort_by="dropped_table_col")

    def test_accepts_valid_filters(self):
        f1 = ScreenerFilter(field="pe_ratio", operator="between", min_value=5, max_value=25)
        f2 = ScreenerFilter(field="cross_signal", operator="eq", value="golden_cross")
        f3 = ScreenerFilter(field="roe", operator="gt", value=15)
        assert f1.min_value == 5 and f1.max_value == 25
        assert f2.value == "golden_cross"
        assert f3.value == 15.0


# ── 3. Filter Evaluation Including Missing Values ─────────────────────────────

class TestFilterEvaluation:
    def _sample_rows(self):
        return [
            {"ticker": "AAA.NS", "pe_ratio": 15.0, "roe": 20.0, "debt_to_equity": 0.2, "cross_signal": "golden_cross", "sector": "Technology"},
            {"ticker": "BBB.NS", "pe_ratio": 35.0, "roe": 18.0, "debt_to_equity": 0.3, "cross_signal": "none", "sector": "Technology"},
            {"ticker": "BANK.NS", "pe_ratio": 18.0, "roe": 16.0, "debt_to_equity": None, "cross_signal": "none", "sector": "Financial Services"},
            {"ticker": "MISS.NS", "pe_ratio": None, "roe": None, "debt_to_equity": 0.1, "cross_signal": "death_cross", "sector": "Industrials"},
            {"ticker": "NAN.NS", "pe_ratio": float("nan"), "roe": 25.0, "debt_to_equity": 0.1, "cross_signal": "none", "sector": "Healthcare"},
        ]

    def test_missing_values_never_match_and_are_counted(self):
        rows = self._sample_rows()
        filters = [ScreenerFilter(field="debt_to_equity", operator="lt", value=0.5)]
        matched, missing_excluded, missing_by_field = evaluate_filters(rows, filters)
        tickers = [r["ticker"] for r in matched]
        assert "BANK.NS" not in tickers  # None D/E must NOT silently match lt 0.5!
        assert "AAA.NS" in tickers
        assert missing_excluded == 1
        assert missing_by_field == {"debt_to_equity": 1}

    def test_nan_values_excluded_and_counted(self):
        rows = self._sample_rows()
        filters = [ScreenerFilter(field="pe_ratio", operator="between", min_value=1, max_value=25)]
        matched, missing_excluded, missing_by_field = evaluate_filters(rows, filters)
        tickers = [r["ticker"] for r in matched]
        assert tickers == ["AAA.NS", "BANK.NS"]
        assert missing_excluded == 2  # MISS.NS (None) + NAN.NS (NaN)
        assert missing_by_field == {"pe_ratio": 2}

    def test_combined_filters_and_string_eq(self):
        rows = self._sample_rows()
        filters = [
            ScreenerFilter(field="sector", operator="eq", value="technology"),
            ScreenerFilter(field="pe_ratio", operator="lt", value=20),
            ScreenerFilter(field="cross_signal", operator="eq", value="golden_cross"),
        ]
        matched, missing_excluded, _ = evaluate_filters(rows, filters)
        assert [r["ticker"] for r in matched] == ["AAA.NS"]
        assert missing_excluded == 2  # MISS.NS & NAN.NS missing pe_ratio

    def test_empty_filters_returns_all(self):
        rows = self._sample_rows()
        matched, missing_excluded, missing_by_field = evaluate_filters(rows, [])
        assert len(matched) == len(rows)
        assert missing_excluded == 0
        assert missing_by_field == {}


# ── 4. Presets ────────────────────────────────────────────────────────────────

class TestPresets:
    def test_required_five_presets_defined_and_transparent(self):
        ids = {p.id for p in SCREENER_PRESETS}
        assert ids == {
            "oversold_quality",
            "breakout_candidates",
            "undervalued_bullish",
            "high_dividend",
            "low_debt_compounders",
        }
        for preset in SCREENER_PRESETS:
            assert len(preset.filters) >= 2
            assert "buy" not in preset.name.lower()
            assert "sell" not in preset.name.lower()
            for flt in preset.filters:
                assert flt.field in SCREENER_FIELD_SPECS


# ── 5. Natural-Language Parser (Fallback + Gemini Strict Validation) ──────────

class TestNLParser:
    def test_deterministic_fallback_common_phrases(self):
        filters, rejected = ScreenerService.deterministic_nl_parse(
            "Find oversold stocks with low debt, high ROE and PE under 20"
        )
        by_field = {f.field: f for f in filters}
        assert "rsi_14" in by_field and by_field["rsi_14"].operator == "lt"
        assert "debt_to_equity" in by_field and by_field["debt_to_equity"].value == 0.5
        assert "roe" in by_field and by_field["roe"].value == 15.0
        assert "pe_ratio" in by_field and by_field["pe_ratio"].operator == "lt" and by_field["pe_ratio"].value == 20.0
        assert rejected == []

    def test_deterministic_fallback_golden_cross_and_dividend(self):
        filters, _ = ScreenerService.deterministic_nl_parse(
            "high dividend technology stocks with golden cross and ROE above 18"
        )
        by_field = {f.field: f for f in filters}
        assert by_field["dividend_yield"].operator == "gt"
        assert by_field["cross_signal"].value == "golden_cross"
        assert by_field["sector"].value == "Technology"
        assert by_field["roe"].value == 18.0

    def test_deterministic_fallback_unrecognized_returns_guidance(self):
        filters, rejected = ScreenerService.deterministic_nl_parse("show me unicorns on mars")
        assert filters == []
        assert len(rejected) == 1

    @pytest.mark.asyncio
    async def test_parse_nl_uses_fallback_when_no_gemini_key(self):
        svc = ScreenerService()
        with patch("backend.app.services.screener_service.settings.GEMINI_API_KEY", ""):
            resp = await svc.parse_nl_query("low debt high roe")
        assert resp.parser_mode == "fallback"
        assert "fallback" in resp.parser_note.lower()
        assert len(resp.filters) == 2

    @pytest.mark.asyncio
    async def test_gemini_parser_rejects_unknown_fields_strictly(self):
        svc = ScreenerService()
        fake_llm_resp = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": '{"filters": [{"field": "roe", "operator": "gt", "value": 15}, {"field": "magic_pick", "operator": "eq", "value": "AAPL"}]}'
                    }]
                }
            }]
        }

        class FakeResp:
            def raise_for_status(self): pass
            def json(self): return fake_llm_resp

        with patch("backend.app.services.screener_service.settings.GEMINI_API_KEY", "fake-key"), \
             patch("httpx.AsyncClient.post", new=AsyncMock(return_value=FakeResp())):
            resp = await svc.parse_nl_query("high roe")

        assert resp.parser_mode == "gemini"
        assert len(resp.filters) == 1
        assert resp.filters[0].field == "roe"
        assert len(resp.rejected_clauses) == 1
        assert "magic_pick" in resp.rejected_clauses[0]


# ── 6. Sorting & Pagination ───────────────────────────────────────────────────

class TestSortingAndPagination:
    def test_sorting_puts_none_last_in_both_directions(self):
        rows = [
            {"ticker": "A", "pe_ratio": 25.0},
            {"ticker": "B", "pe_ratio": None},
            {"ticker": "C", "pe_ratio": 10.0},
            {"ticker": "D", "pe_ratio": 18.0},
        ]
        asc_rows, _ = sort_and_paginate(rows, "pe_ratio", "asc", page=1, page_size=10)
        desc_rows, _ = sort_and_paginate(rows, "pe_ratio", "desc", page=1, page_size=10)
        assert [r["ticker"] for r in asc_rows] == ["C", "D", "A", "B"]
        assert [r["ticker"] for r in desc_rows] == ["A", "D", "C", "B"]

    def test_pagination_slices_and_computes_total_pages(self):
        rows = [{"ticker": f"T{i:02d}", "roe": float(i)} for i in range(1, 26)]
        p1, total_pages = sort_and_paginate(rows, "roe", "desc", page=1, page_size=10)
        p3, _ = sort_and_paginate(rows, "roe", "desc", page=3, page_size=10)
        assert total_pages == 3
        assert len(p1) == 10 and p1[0]["ticker"] == "T25"
        assert len(p3) == 5 and p3[-1]["ticker"] == "T01"


# ── 7. Technical Calculation & Snapshot Job Error Handling ────────────────────

class TestSnapshotJobAndTechnicals:
    def _synthetic_ohlcv(self, n: int = 230, golden_cross: bool = False) -> pd.DataFrame:
        dates = pd.date_range("2025-01-01", periods=n, freq="B")
        if golden_cross:
            # Downtrend then sharp rally so SMA50 crosses above SMA200 near end
            prices = np.concatenate([
                np.linspace(150, 90, 170),
                np.linspace(92, 165, n - 170),
            ])
        else:
            prices = np.linspace(100, 140, n)
        return pd.DataFrame({
            "Open": prices * 0.995,
            "High": prices * 1.01,
            "Low": prices * 0.99,
            "Close": prices,
            "Volume": np.concatenate([np.full(n - 1, 1_000_000.0), [2_500_000.0]]),
        }, index=dates)

    def test_compute_technical_metrics_volume_spike_and_52w(self):
        df = self._synthetic_ohlcv(230)
        m = compute_technical_metrics(df, cross_lookback_days=20)
        assert m["price"] == pytest.approx(140.0, 0.1)
        assert m["volume_spike_ratio"] == pytest.approx(2.5, 0.05)
        assert m["pct_from_52w_high"] <= 0.0
        assert m["pct_from_52w_low"] > 30.0
        assert m["price_vs_sma50_pct"] > 0
        assert m["price_vs_sma200_pct"] > 0

    @pytest.mark.asyncio
    async def test_snapshot_job_isolates_failed_tickers(self, tmp_path):
        """One failing ticker must never abort the snapshot job, and failure reason must be recorded."""
        db_url = f"sqlite+aiosqlite:///{tmp_path / 'test_screener.db'}"
        engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

        fake_universe = {
            "id": "mini_test",
            "name": "Mini Test (3)",
            "market": "IN",
            "description": "Test",
            "count": 3,
            "verified_at": "2026-12-07T00:00:00Z",
            "tickers": ["GOOD.NS", "NO_PRICE.NS", "FUND_FAIL.NS"],
        }
        good_df = self._synthetic_ohlcv(220)

        def fake_download_batch(tickers):
            return {t: good_df for t in tickers if t != "NO_PRICE.NS"}

        async def fake_fin_stmts(ticker):
            if ticker == "FUND_FAIL.NS":
                raise RuntimeError("Yahoo 429 rate limit")
            return {
                "info": {
                    "shortName": "Good Corp",
                    "sector": "Technology",
                    "industry": "IT Services",
                    "trailingPE": 20.5,
                    "priceToBook": 3.2,
                    "returnOnEquity": 0.22,
                    "debtToEquity": 15.0,
                    "marketCap": 500_000_000_000,
                    "trailingAnnualDividendYield": 0.025,
                    "revenueGrowth": 0.16,
                    "earningsGrowth": 0.18,
                    "trailingEps": 7.0,
                },
                "financials": {},
                "balance_sheet": {},
                "cashflow": {},
            }

        svc = ScreenerService()
        with patch("backend.app.services.screener_service.load_universe", return_value=fake_universe), \
             patch("backend.app.services.screener_service._download_prices_batch", side_effect=fake_download_batch), \
             patch("backend.app.services.screener_service.data_service.get_financial_statements", side_effect=fake_fin_stmts), \
             patch("backend.app.services.screener_service._FUNDAMENTALS_MAX_RETRIES", 0):
            status = await svc.run_refresh_sync("mini_test", session_factory=session_factory)

        assert status.status == "completed"
        assert status.total_tickers == 3
        assert status.processed_tickers == 3
        assert status.succeeded_tickers == 2  # GOOD.NS + FUND_FAIL.NS (price/technicals stored!)
        assert status.failed_tickers == 2     # NO_PRICE.NS + FUND_FAIL.NS (fundamentals warning)
        fail_map = {f.ticker: f.reason for f in status.failures}
        assert "NO_PRICE.NS" in fail_map and "price" in fail_map["NO_PRICE.NS"].lower()
        assert "FUND_FAIL.NS" in fail_map and "429" in fail_map["FUND_FAIL.NS"]

        await engine.dispose()


# ── 8. API Endpoints ──────────────────────────────────────────────────────────

class TestScreenerAPI:
    @pytest.mark.asyncio
    async def test_presets_and_fields_endpoints(self):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_presets = await client.get("/api/v1/screener/presets")
            r_fields = await client.get("/api/v1/screener/fields")
            assert r_presets.status_code == 200
            assert len(r_presets.json()) == 5
            assert r_fields.status_code == 200
            field_names = {f["field"] for f in r_fields.json()}
            assert {"pe_ratio", "roe", "debt_to_equity", "rsi_14", "fundamental_score"} <= field_names

    @pytest.mark.asyncio
    async def test_screener_endpoint_rejects_unknown_field_422(self):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post("/api/v1/screener", json={
                "universe": "nifty50",
                "filters": [{"field": "unknown_hack_field", "operator": "gt", "value": 1}],
            })
            assert r.status_code == 422

    @pytest.mark.asyncio
    async def test_parse_nl_endpoint_fallback(self):
        transport = ASGITransport(app=app)
        with patch("backend.app.services.screener_service.settings.GEMINI_API_KEY", ""):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r = await client.post("/api/v1/screener/parse-nl", json={"query": "low debt high roe"})
        assert r.status_code == 200
        body = r.json()
        assert body["parser_mode"] == "fallback"
        assert len(body["filters"]) == 2
