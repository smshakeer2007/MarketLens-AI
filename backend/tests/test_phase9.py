"""
Phase 9 Engineering Polish & Deployment Readiness Tests (zero network calls):
  1. Abuse protection: global & expensive rate limits (429 + Retry-After, /health skipped),
     CORS production origin lockdown, CSV/ticker request caps, duplicate job guard, access key on refresh/admin.
  2. Observability: X-Request-ID header, secret redaction in logs, /health, /health/ready, /admin/status.
  3. Data provider resilience: mocked failing provider falls back to stale cache with is_stale=True + as_of.
  4. Database migrations: idempotent upgrade from Phase 0 SQLite schema fixture to current version.
  5. CSV & Excel (.xlsx) exports + spreadsheet formula-injection sanitization (=, +, -, @).
"""
from __future__ import annotations

import datetime
import io
import logging
from unittest.mock import AsyncMock, patch

import pandas as pd
import pytest
from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.app.core.config import settings
from backend.app.core.observability import RequestIdAndSecretFilter, request_id_var
from backend.app.core.rate_limit import GlobalEndpointRateLimiter, global_rate_limiter
from backend.app.db.database import Base, get_db
from backend.app.db.migrations import MIGRATIONS, run_versioned_migrations
from backend.app.main import app
from backend.app.providers.base import BaseDataProvider
from backend.app.services.data_service import DataService
from backend.app.services.export_service import (
    build_csv_bytes,
    build_xlsx_bytes,
    sanitize_spreadsheet_cell,
)


# ── 1. Abuse Protection Tests ─────────────────────────────────────────────────

class TestAbuseProtection:
    def test_rate_limiter_skips_health_and_enforces_expensive_vs_global(self):
        rl = GlobalEndpointRateLimiter()
        t0 = 1_700_000_000.0

        # /health & /health/ready never rate-limited
        for i in range(20):
            ok, _, _ = rl.check("1.2.3.4", "/health", now_ts=t0 + i, global_limit=2, expensive_limit=1)
            assert ok is True
            ok2, _, _ = rl.check("1.2.3.4", "/health/ready", now_ts=t0 + i, global_limit=2, expensive_limit=1)
            assert ok2 is True

        # Expensive endpoint capped at 2/min even when global is 10/min
        assert rl.check("1.2.3.4", "/api/v1/stocks/AAPL/chat", now_ts=t0, global_limit=10, expensive_limit=2)[0] is True
        assert rl.check("1.2.3.4", "/api/v1/backtest/sweep", now_ts=t0 + 1, global_limit=10, expensive_limit=2)[0] is True
        ok_exp, retry_exp, reason_exp = rl.check(
            "1.2.3.4", "/api/v1/screener/refresh", now_ts=t0 + 2, global_limit=10, expensive_limit=2
        )
        assert ok_exp is False
        assert retry_exp >= 1
        assert "expensive" in reason_exp.lower()

    @pytest.mark.asyncio
    async def test_middleware_returns_429_with_retry_after_and_request_id(self):
        global_rate_limiter.reset()
        try:
            with patch.object(settings, "GLOBAL_RATE_LIMIT_PER_MINUTE", 2):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    r1 = await client.get("/api/v1/glossary")
                    r2 = await client.get("/api/v1/glossary")
                    r3 = await client.get("/api/v1/glossary")
                    r_health = await client.get("/health")

            assert r1.status_code == 200
            assert "x-request-id" in r1.headers
            assert r2.status_code == 200
            assert r3.status_code == 429
            assert "retry-after" in r3.headers
            assert r_health.status_code == 200
        finally:
            global_rate_limiter.reset()

    def test_cors_strips_wildcard_in_production(self):
        with (
            patch.object(settings, "ENVIRONMENT", "production"),
            patch.object(settings, "ALLOWED_ORIGINS", ["https://smshakeer2007.github.io", "*"]),
        ):
            origins = settings.get_effective_cors_origins()
            assert "*" not in origins
            assert origins == ["https://smshakeer2007.github.io"]

    @pytest.mark.asyncio
    async def test_request_caps_and_duplicate_screener_refresh_guard(self):
        global_rate_limiter.reset()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Compare > MAX_COMPARE_TICKERS rejected
            r_cmp = await client.post("/api/v1/compare", json={"tickers": [f"T{i}" for i in range(12)], "range": "1y"})
            assert r_cmp.status_code in (400, 422)

            # Basket > MAX_BASKET_TICKERS rejected
            r_bask = await client.post(
                "/api/v1/backtest/basket",
                json={"source": "custom", "tickers": [f"T{i}" for i in range(60)]},
            )
            assert r_bask.status_code == 400

            # Oversized CSV rejected with 413
            with patch.object(settings, "APP_ACCESS_KEY", ""):
                huge_csv = "Symbol,Qty,Avg. cost\n" + ("AAPL,1,100\n" * 300)
                with patch.object(settings, "MAX_CSV_UPLOAD_BYTES", 500):
                    r_csv = await client.post("/api/v1/portfolio/import/preview", json={"csv_text": huge_csv})
                assert r_csv.status_code == 413

            # Screener refresh requires access key when APP_ACCESS_KEY is set
            with patch.object(settings, "APP_ACCESS_KEY", "super-secret-key"):
                r_unauth = await client.post("/api/v1/screener/refresh", json={"universe": "nifty50"})
                assert r_unauth.status_code == 401

                # Duplicate running refresh returns 409
                with patch("backend.app.api.v1.endpoints.screener.screener_service.is_refresh_running", return_value=True):
                    r_dup = await client.post(
                        "/api/v1/screener/refresh",
                        json={"universe": "nifty50"},
                        headers={"X-Access-Key": "super-secret-key"},
                    )
                assert r_dup.status_code == 409


# ── 2. Observability Tests ────────────────────────────────────────────────────

class TestObservability:
    def test_log_filter_redacts_secrets_and_attaches_request_id(self):
        filt = RequestIdAndSecretFilter()
        token = request_id_var.set("req-abc-123")
        try:
            with patch.object(settings, "APP_ACCESS_KEY", "my-secret-access-key"), \
                 patch.object(settings, "GEMINI_API_KEY", "AIzaFakeSecretKey1234"):
                rec = logging.LogRecord(
                    name="test", level=logging.INFO, pathname=__file__, lineno=1,
                    msg="Attempt with my-secret-access-key and AIzaFakeSecretKey1234", args=(), exc_info=None,
                )
                assert filt.filter(rec) is True
                assert rec.request_id == "req-abc-123"
                assert "my-secret-access-key" not in rec.msg
                assert "AIzaFakeSecretKey1234" not in rec.msg
                assert "[REDACTED]" in rec.msg
        finally:
            request_id_var.reset(token)

    @pytest.mark.asyncio
    async def test_health_ready_and_protected_admin_status(self):
        global_rate_limiter.reset()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r_live = await client.get("/health")
            assert r_live.status_code == 200
            assert r_live.json()["status"] == "healthy"

            with patch("backend.app.main.check_db_ready", new=AsyncMock(return_value=True)):
                r_ready = await client.get("/health/ready")
            assert r_ready.status_code == 200
            assert r_ready.json()["database_reachable"] is True

            with patch.object(settings, "APP_ACCESS_KEY", "admin-secret"):
                r_no_key = await client.get("/api/v1/admin/status")
                assert r_no_key.status_code == 401

                r_ok = await client.get("/api/v1/admin/status", headers={"X-Access-Key": "admin-secret"})
                assert r_ok.status_code == 200
                body = r_ok.json()
                assert "provider_health" in body
                assert "scheduler" in body
                assert "database" in body
                assert "database_path" in body["database"]
                assert "ephemeral_storage_warning" in body["database"]
                assert "git_commit" in body

    @pytest.mark.asyncio
    async def test_proxy_headers_trusted_vs_untrusted_for_global_and_chat_limiters(self):
        from backend.app.schemas.ai_layer import FactItem, FactsBundleResponse
        from backend.app.services.ai_chat_service import ai_chat_service

        bundle = FactsBundleResponse(
            ticker="AAPL",
            as_of="2026-12-07T08:00:00Z",
            is_provisional=False,
            facts={"price.current": FactItem(key="price.current", value=200.0, unit="USD", as_of="2026-12-07T08:00:00Z")},
            news_headlines=[],
            missing_keys=[],
            disclaimer=settings.LEGAL_DISCLAIMER,
        )

        # 1. TRUST_PROXY_HEADERS=false -> spoofed X-Forwarded-For is IGNORED
        global_rate_limiter.reset()
        ai_chat_service.rate_limiter.reset()
        try:
            with (
                patch.object(settings, "TRUST_PROXY_HEADERS", False),
                patch.object(settings, "GLOBAL_RATE_LIMIT_PER_MINUTE", 2),
                patch.object(settings, "EXPENSIVE_RATE_LIMIT_PER_MINUTE", 10),
            ):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    r1 = await client.get("/api/v1/glossary", headers={"X-Forwarded-For": "198.51.100.1"})
                    r2 = await client.get("/api/v1/glossary", headers={"X-Forwarded-For": "198.51.100.2"})
                    r3 = await client.get("/api/v1/glossary", headers={"X-Forwarded-For": "198.51.100.3"})
                assert r1.status_code == 200
                assert r2.status_code == 200
                assert r3.status_code == 429  # Same client.host bucket despite spoofed headers

            # 2. TRUST_PROXY_HEADERS=true -> different forwarded IPs get separate buckets (both global & chat)
            global_rate_limiter.reset()
            ai_chat_service.rate_limiter.reset()
            with (
                patch.object(settings, "TRUST_PROXY_HEADERS", True),
                patch.object(settings, "GLOBAL_RATE_LIMIT_PER_MINUTE", 20),
                patch.object(settings, "EXPENSIVE_RATE_LIMIT_PER_MINUTE", 2),
                patch.object(settings, "CHAT_RATE_LIMIT_PER_MINUTE", 2),
                patch.object(settings, "GEMINI_API_KEY", ""),
                patch("backend.app.services.ai_chat_service.facts_bundle_service.get_facts_bundle", new=AsyncMock(return_value=bundle)),
            ):
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    # IP A hits chat limit after 2 requests
                    a1 = await client.post("/api/v1/stocks/AAPL/chat", json={"question": "Price?"}, headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.1"})
                    a2 = await client.post("/api/v1/stocks/AAPL/chat", json={"question": "Price?"}, headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.1"})
                    a3 = await client.post("/api/v1/stocks/AAPL/chat", json={"question": "Price?"}, headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.1"})
                    # IP B still has its own fresh bucket
                    b1 = await client.post("/api/v1/stocks/AAPL/chat", json={"question": "Price?"}, headers={"X-Forwarded-For": "203.0.113.11, 10.0.0.1"})
                assert a1.status_code == 200
                assert a2.status_code == 200
                assert a3.status_code == 429
                assert b1.status_code == 200
        finally:
            global_rate_limiter.reset()
            ai_chat_service.rate_limiter.reset()


# ── 3. Data Provider Resilience (Stale Cache Fallback) ────────────────────────

class _MockResilientProvider(BaseDataProvider):
    def __init__(self) -> None:
        self.should_fail = False

    async def get_history(self, ticker: str, range_val: str = "1y", interval: str = "1d") -> pd.DataFrame:
        if self.should_fail:
            raise RuntimeError("Yahoo Finance 503 Service Unavailable")
        return pd.DataFrame(
            {
                "Date": pd.date_range("2026-11-01", periods=5, freq="B"),
                "Open": [100.0] * 5,
                "High": [102.0] * 5,
                "Low": [99.0] * 5,
                "Close": [101.0] * 5,
                "Volume": [100_000] * 5,
            }
        )

    async def get_ticker_info(self, ticker: str):
        if self.should_fail:
            raise RuntimeError("Yahoo Finance timeout")
        return {"ticker": ticker.upper(), "name": "Mock Corp", "current_price": 101.0}

    async def search_tickers(self, query: str):
        return []

    async def get_news(self, ticker: str, limit: int = 10):
        return []

    async def get_financial_statements(self, ticker: str):
        if self.should_fail:
            raise RuntimeError("Yahoo Finance fundamentals error")
        return {"ticker": ticker.upper(), "info": {"trailingPE": 20.0}}


class TestDataProviderResilience:
    @pytest.mark.asyncio
    async def test_stale_cache_fallback_when_provider_fails(self):
        provider = _MockResilientProvider()
        ds = DataService(provider=provider)

        # 1. Warm cache while healthy
        df_fresh = await ds.get_history_df("MOCK.NS", range_val="1y", interval="1d")
        assert df_fresh.attrs.get("is_stale") is False
        info_fresh = await ds.get_ticker_info("MOCK.NS")
        assert info_fresh["is_stale"] is False
        fund_fresh = await ds.get_financial_statements("MOCK.NS")
        assert fund_fresh["is_stale"] is False

        # 2. Force cache expiry & simulate provider failure
        for entry in ds._memory_cache.values():
            entry["timestamp"] = datetime.datetime.utcnow() - datetime.timedelta(days=2)
        for entry in ds._info_cache.values():
            entry["timestamp"] = datetime.datetime.utcnow() - datetime.timedelta(days=2)
        provider.should_fail = True

        # 3. Verify graceful stale-cache fallback with is_stale=True & as_of
        df_stale = await ds.get_history_df("MOCK.NS", range_val="1y", interval="1d")
        assert len(df_stale) == 5
        assert df_stale.attrs.get("is_stale") is True
        assert df_stale.attrs.get("as_of")

        info_stale = await ds.get_ticker_info("MOCK.NS")
        assert info_stale["current_price"] == 101.0
        assert info_stale["is_stale"] is True

        fund_stale = await ds.get_financial_statements("MOCK.NS")
        assert fund_stale["info"]["trailingPE"] == 20.0
        assert fund_stale["is_stale"] is True

        health = ds.get_provider_health()
        assert health["error_count"] >= 3
        assert health["last_error_message"]


# ── 4. Versioned Database Migration Tests ─────────────────────────────────────

class TestDatabaseMigrations:
    @pytest.mark.asyncio
    async def test_upgrade_phase0_schema_fixture_idempotently(self, tmp_path):
        db_file = tmp_path / "phase0.db"
        engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")

        # Create a Phase 0-like legacy schema WITHOUT newer columns or schema_version
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "CREATE TABLE screener_snapshots ("
                    "id INTEGER PRIMARY KEY, "
                    "universe_id VARCHAR(64) NOT NULL, "
                    "ticker VARCHAR(32) NOT NULL, "
                    "signal_score FLOAT, "
                    "updated_at DATETIME NOT NULL)"
                )
            )
            await conn.execute(
                text(
                    "CREATE TABLE news_sentiment_snapshots ("
                    "id INTEGER PRIMARY KEY, "
                    "ticker VARCHAR(32) NOT NULL, "
                    "snapshot_date DATE NOT NULL)"
                )
            )

            # First run upgrades from v0 -> latest
            v1 = await run_versioned_migrations(conn, "sqlite")
            assert v1 == MIGRATIONS[-1][0]

            cols = {r[1] for r in (await conn.execute(text("PRAGMA table_info(screener_snapshots)"))).fetchall()}
            assert "earnings_quality_warning" in cols
            assert "earnings_quality_note" in cols
            assert "score_basis" in cols
            assert "live_signal_score" in cols

            # Second run is a clean idempotent no-op
            v2 = await run_versioned_migrations(conn, "sqlite")
            assert v2 == v1

        await engine.dispose()


# ── 5. Exports & Formula-Injection Sanitization Tests ─────────────────────────

class TestExportsAndSanitization:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("=CMD|' /C calc'!A0", "'=CMD|' /C calc'!A0"),
            ("+SUM(A1:A2)", "'+SUM(A1:A2)"),
            ("-1+1", "'-1+1"),
            ("@SUM(1,1)", "'@SUM(1,1)"),
            ("  =HYPERLINK(\"http://evil\")", "'  =HYPERLINK(\"http://evil\")"),
            ("AAPL", "AAPL"),
            (-18.25, -18.25),
            (42, 42),
            (None, ""),
        ],
    )
    def test_sanitize_spreadsheet_cell(self, raw, expected):
        assert sanitize_spreadsheet_cell(raw) == expected

    def test_csv_and_xlsx_builders_escape_formulas(self):
        sheets = [
            (
                "Holdings",
                ["Ticker", "Note", "Qty"],
                [["AAPL", "=1+1", 10], ["MSFT", "+danger", -5.5]],
            )
        ]
        csv_text = build_csv_bytes(sheets, disclaimer="Educational only").decode("utf-8-sig")
        assert "'=1+1" in csv_text
        assert "'+danger" in csv_text

        xlsx_bytes = build_xlsx_bytes(sheets, disclaimer="Educational only")
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        ws = wb["Holdings"]
        assert ws["B2"].value == "'=1+1"
        assert ws["B3"].value == "'+danger"
        assert ws["C2"].value == 10
        assert ws["C3"].value == -5.5

    @pytest.mark.asyncio
    async def test_export_endpoints_and_portfolio_access_key(self):
        global_rate_limiter.reset()
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        async def override_get_db():
            async with session_factory() as s:
                yield s

        app.dependency_overrides[get_db] = override_get_db
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # Backtest XLSX export
                r_bt = await client.post(
                    "/api/v1/exports/backtest?fmt=xlsx",
                    json={
                        "ticker": "AAPL",
                        "trades": [{"entry_date": "2026-01-05", "exit_date": "2026-02-01", "return_pct": 5.2, "exit_reason": "=evil"}],
                        "monthly_returns": [{"year": 2026, "month": 1, "return_pct": 5.2}],
                    },
                )
                assert r_bt.status_code == 200
                wb = load_workbook(io.BytesIO(r_bt.content))
                assert "Trade Ledger" in wb.sheetnames
                assert "Monthly Returns" in wb.sheetnames
                assert wb["Trade Ledger"]["H2"].value == "'=evil"

                # Portfolio export requires access key when configured
                with patch.object(settings, "APP_ACCESS_KEY", "port-key"):
                    r_no = await client.get("/api/v1/exports/portfolio?fmt=xlsx")
                    assert r_no.status_code == 401
                    r_yes = await client.get(
                        "/api/v1/exports/portfolio?fmt=xlsx",
                        headers={"X-Access-Key": "port-key"},
                    )
                    assert r_yes.status_code == 200
                    wb_p = load_workbook(io.BytesIO(r_yes.content))
                    assert "Holdings" in wb_p.sheetnames
                    assert "Transactions" in wb_p.sheetnames
        finally:
            app.dependency_overrides.pop(get_db, None)
            await engine.dispose()
