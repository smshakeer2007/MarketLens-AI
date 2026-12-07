"""
Phase 4 Alerts unit & integration tests (zero live network calls):
  - Pure evaluator for all 9 alert types (including crossing logic & no-refire)
  - Cooldown suppression & expiry
  - One-shot vs repeating alerts
  - Market-hours gating (NSE IST, US ET, weekends, single post-close check)
  - Strict parameter & ticker validation
  - Scheduler ticker grouping & failure isolation
  - Telegram skipped when unconfigured & delivery error isolation
  - Full REST API CRUD + events read/read-all + status
"""
from __future__ import annotations

import datetime
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.app.db.database import Base, get_db
from backend.app.main import app
from backend.app.schemas.alerts import AlertCreateRequest
from backend.app.services.alert_service import (
    AlertService,
    evaluate_alert,
    send_telegram_notification,
    should_check_market,
)


# ── 1. Pure Evaluator — All 9 Alert Types + Crossing + No-Refire + Cooldown ──

class TestAlertEvaluator:
    def test_price_above_fires_once_and_does_not_refire_while_above(self):
        r1 = evaluate_alert("AAPL", "price_above", {"threshold": 200}, {"price": 205.0}, prev_state=None)
        assert r1.triggered is True
        assert "205.00" in r1.message
        # Second check while still above -> no refire!
        r2 = evaluate_alert("AAPL", "price_above", {"threshold": 200}, {"price": 210.0}, prev_state=r1.new_state)
        assert r2.triggered is False
        # Dips below -> resets condition_met
        r3 = evaluate_alert("AAPL", "price_above", {"threshold": 200}, {"price": 195.0}, prev_state=r2.new_state)
        assert r3.triggered is False
        # Crosses above again -> fires!
        r4 = evaluate_alert("AAPL", "price_above", {"threshold": 200}, {"price": 201.0}, prev_state=r3.new_state)
        assert r4.triggered is True

    def test_price_below_fires_and_no_refire(self):
        r1 = evaluate_alert("NRBBEARING.NS", "price_below", {"threshold": 450}, {"price": 440.0})
        assert r1.triggered is True
        r2 = evaluate_alert("NRBBEARING.NS", "price_below", {"threshold": 450}, {"price": 430.0}, prev_state=r1.new_state)
        assert r2.triggered is False

    def test_signal_score_cross_up_and_down_requires_crossing(self):
        # First check seeds baseline without firing
        r0 = evaluate_alert("AAPL", "signal_score_cross", {"threshold": 20, "direction": "up"}, {"signal_score": 10.0})
        assert r0.triggered is False
        assert r0.new_state["last_value"] == 10.0
        # Crosses up through 20 -> fires
        r1 = evaluate_alert("AAPL", "signal_score_cross", {"threshold": 20, "direction": "up"}, {"signal_score": 25.0}, prev_state=r0.new_state)
        assert r1.triggered is True
        # Stays above 20 -> does NOT refire
        r2 = evaluate_alert("AAPL", "signal_score_cross", {"threshold": 20, "direction": "up"}, {"signal_score": 35.0}, prev_state=r1.new_state)
        assert r2.triggered is False
        # Downward crossing
        d0 = evaluate_alert("AAPL", "signal_score_cross", {"threshold": -10, "direction": "down"}, {"signal_score": 0.0})
        d1 = evaluate_alert("AAPL", "signal_score_cross", {"threshold": -10, "direction": "down"}, {"signal_score": -15.0}, prev_state=d0.new_state)
        assert d1.triggered is True

    def test_rsi_cross_overbought_and_oversold(self):
        # Oversold crossing down through 30
        r0 = evaluate_alert("INFY.NS", "rsi_cross", {"level": 30, "direction": "down"}, {"rsi_14": 34.0})
        assert r0.triggered is False
        r1 = evaluate_alert("INFY.NS", "rsi_cross", {"level": 30, "direction": "down"}, {"rsi_14": 28.5}, prev_state=r0.new_state)
        assert r1.triggered is True
        # Staying below 30 -> no refire
        r2 = evaluate_alert("INFY.NS", "rsi_cross", {"level": 30, "direction": "down"}, {"rsi_14": 25.0}, prev_state=r1.new_state)
        assert r2.triggered is False
        # Overbought crossing up through 70
        ob0 = evaluate_alert("INFY.NS", "rsi_cross", {"level": 70, "direction": "up"}, {"rsi_14": 68.0})
        ob1 = evaluate_alert("INFY.NS", "rsi_cross", {"level": 70, "direction": "up"}, {"rsi_14": 72.0}, prev_state=ob0.new_state)
        assert ob1.triggered is True

    def test_golden_cross_and_death_cross(self):
        # Golden cross via prev_state transition
        g0 = evaluate_alert("TCS.NS", "golden_death_cross", {"cross_type": "golden_cross"}, {"sma_50": 99.0, "sma_200": 100.0})
        assert g0.triggered is False
        g1 = evaluate_alert("TCS.NS", "golden_death_cross", {"cross_type": "golden_cross"}, {"sma_50": 101.0, "sma_200": 100.0}, prev_state=g0.new_state)
        assert g1.triggered is True
        # No refire next check
        g2 = evaluate_alert("TCS.NS", "golden_death_cross", {"cross_type": "golden_cross"}, {"sma_50": 103.0, "sma_200": 100.5}, prev_state=g1.new_state)
        assert g2.triggered is False
        # Fresh same-day death cross detected from prev_sma_50 / prev_sma_200
        d1 = evaluate_alert(
            "TCS.NS",
            "golden_death_cross",
            {"cross_type": "death_cross"},
            {"sma_50": 99.0, "sma_200": 100.0, "prev_sma_50": 100.5, "prev_sma_200": 100.0},
        )
        assert d1.triggered is True

    def test_sma_50_and_200_price_cross(self):
        s0 = evaluate_alert("MSFT", "sma_cross", {"sma_period": 50, "direction": "up"}, {"price": 445.0, "sma_50": 450.0})
        assert s0.triggered is False
        s1 = evaluate_alert("MSFT", "sma_cross", {"sma_period": 50, "direction": "up"}, {"price": 452.0, "sma_50": 450.0}, prev_state=s0.new_state)
        assert s1.triggered is True
        s2 = evaluate_alert("MSFT", "sma_cross", {"sma_period": 50, "direction": "up"}, {"price": 460.0, "sma_50": 451.0}, prev_state=s1.new_state)
        assert s2.triggered is False

        d0 = evaluate_alert("MSFT", "sma_cross", {"sma_period": 200, "direction": "down"}, {"price": 405.0, "sma_200": 400.0})
        d1 = evaluate_alert("MSFT", "sma_cross", {"sma_period": 200, "direction": "down"}, {"price": 395.0, "sma_200": 400.0}, prev_state=d0.new_state)
        assert d1.triggered is True

    def test_52_week_high_and_low_touch(self):
        hi1 = evaluate_alert("NVDA", "week52_high_touch", {"tolerance_pct": 1.0}, {"price": 149.0, "high_52w": 150.0, "pct_from_52w_high": -0.67})
        assert hi1.triggered is True
        hi2 = evaluate_alert("NVDA", "week52_high_touch", {"tolerance_pct": 1.0}, {"price": 149.5, "high_52w": 150.0, "pct_from_52w_high": -0.33}, prev_state=hi1.new_state)
        assert hi2.triggered is False

        lo1 = evaluate_alert("NVDA", "week52_low_touch", {"tolerance_pct": 2.0}, {"price": 101.0, "low_52w": 100.0, "pct_from_52w_low": 1.0})
        assert lo1.triggered is True

    def test_earnings_dividend_within_days_available_and_missing(self):
        now = datetime.datetime(2026, 12, 7, 10, 0, tzinfo=datetime.timezone.utc)
        # Missing earnings date -> honest data_available=False, does NOT trigger
        miss = evaluate_alert(
            "NRBBEARING.NS",
            "earnings_dividend_within_days",
            {"event_kind": "earnings", "days": 7},
            {"next_earnings_date": None},
            now_utc=now,
        )
        assert miss.triggered is False
        assert miss.data_available is False
        assert "not available" in miss.skip_reason.lower()

        # Upcoming date within 5 days -> triggers once, does not refire for same date
        hit = evaluate_alert(
            "AAPL",
            "earnings_dividend_within_days",
            {"event_kind": "earnings", "days": 7},
            {"next_earnings_date": "2026-12-12"},
            now_utc=now,
        )
        assert hit.triggered is True
        assert hit.trigger_values["days_until"] == 5
        refire = evaluate_alert(
            "AAPL",
            "earnings_dividend_within_days",
            {"event_kind": "earnings", "days": 7},
            {"next_earnings_date": "2026-12-12"},
            prev_state=hit.new_state,
            now_utc=now + datetime.timedelta(days=1),
        )
        assert refire.triggered is False

    def test_cooldown_suppresses_repeat_trigger_until_elapsed(self):
        t0 = datetime.datetime(2026, 12, 7, 10, 0, tzinfo=datetime.timezone.utc)
        # Re-crossed above 200 only 10 minutes after last trigger with 60m cooldown -> suppressed
        suppressed = evaluate_alert(
            "AAPL",
            "price_above",
            {"threshold": 200},
            {"price": 205.0},
            prev_state={"condition_met": False},
            last_triggered_at=t0,
            cooldown_minutes=60,
            now_utc=t0 + datetime.timedelta(minutes=10),
        )
        assert suppressed.triggered is False
        assert "cooldown" in suppressed.skip_reason.lower()

        # After 65 minutes -> allowed to trigger!
        allowed = evaluate_alert(
            "AAPL",
            "price_above",
            {"threshold": 200},
            {"price": 205.0},
            prev_state={"condition_met": False},
            last_triggered_at=t0,
            cooldown_minutes=60,
            now_utc=t0 + datetime.timedelta(minutes=65),
        )
        assert allowed.triggered is True


# ── 2. Market-Hours Gating ────────────────────────────────────────────────────

class TestMarketHoursGating:
    def test_nse_open_closed_weekend_and_post_close_once(self):
        # Monday 2026-12-07 10:00 IST == 04:30 UTC -> NSE open
        open_utc = datetime.datetime(2026, 12, 7, 4, 30, tzinfo=datetime.timezone.utc)
        ok, reason, _ = should_check_market("IN", open_utc, None)
        assert ok is True and reason == "market_open"

        # Monday 08:00 IST == 02:30 UTC -> pre-open, closed
        pre_utc = datetime.datetime(2026, 12, 7, 2, 30, tzinfo=datetime.timezone.utc)
        ok, reason, _ = should_check_market("IN", pre_utc, None)
        assert ok is False and reason == "market_closed"

        # Monday 16:00 IST == 10:30 UTC -> after close, first post-close check runs ONCE
        post_utc = datetime.datetime(2026, 12, 7, 10, 30, tzinfo=datetime.timezone.utc)
        ok1, reason1, d1 = should_check_market("IN", post_utc, None)
        assert ok1 is True and reason1 == "post_close_final" and d1 == "2026-12-07"
        ok2, reason2, _ = should_check_market("IN", post_utc, last_post_close_date=d1)
        assert ok2 is False and reason2 == "market_closed"

        # Sunday 2026-12-06 -> weekend closed
        sun_utc = datetime.datetime(2026, 12, 6, 6, 0, tzinfo=datetime.timezone.utc)
        ok, reason, _ = should_check_market("IN", sun_utc, None)
        assert ok is False and reason == "weekend_closed"

    def test_us_open_closed_and_post_close(self):
        # Monday 2026-12-07 11:00 EST == 16:00 UTC -> US open
        open_utc = datetime.datetime(2026, 12, 7, 16, 0, tzinfo=datetime.timezone.utc)
        ok, reason, _ = should_check_market("US", open_utc, None)
        assert ok is True and reason == "market_open"

        # Monday 17:00 EST == 22:00 UTC -> post-close final check once
        post_utc = datetime.datetime(2026, 12, 7, 22, 0, tzinfo=datetime.timezone.utc)
        ok1, reason1, d1 = should_check_market("US", post_utc, None)
        assert ok1 is True and reason1 == "post_close_final"
        ok2, _, _ = should_check_market("US", post_utc, last_post_close_date=d1)
        assert ok2 is False


# ── 3. Strict Parameter Validation ────────────────────────────────────────────

class TestAlertParamValidation:
    def test_rejects_invalid_ticker_and_params(self):
        with pytest.raises(ValidationError):
            AlertCreateRequest(ticker="BAD TICKER!", alert_type="price_above", params={"threshold": 100})
        with pytest.raises(ValidationError):
            AlertCreateRequest(ticker="AAPL", alert_type="price_above", params={"threshold": -5})
        with pytest.raises(ValidationError):
            AlertCreateRequest(ticker="AAPL", alert_type="signal_score_cross", params={"threshold": 150, "direction": "up"})
        with pytest.raises(ValidationError):
            AlertCreateRequest(ticker="AAPL", alert_type="rsi_cross", params={"level": 105, "direction": "up"})
        with pytest.raises(ValidationError):
            AlertCreateRequest(ticker="AAPL", alert_type="sma_cross", params={"sma_period": 100, "direction": "up"})
        with pytest.raises(ValidationError):
            AlertCreateRequest(ticker="AAPL", alert_type="earnings_dividend_within_days", params={"event_kind": "earnings", "days": 90})

    def test_accepts_valid_alert_creation(self):
        req = AlertCreateRequest(ticker="  nrbearing.ns ", alert_type="price_above", params={"threshold": 400})
        assert req.ticker == "NRBEARING.NS"
        assert req.params == {"threshold": 400.0}


# ── 4. Telegram Skipped & Failure Isolation + One-Shot Behaviour ──────────────

class TestDeliveryAndSchedulerIsolation:
    @pytest.mark.asyncio
    async def test_telegram_skipped_gracefully_when_unconfigured(self):
        with patch("backend.app.services.alert_service.settings.TELEGRAM_BOT_TOKEN", ""), \
             patch("backend.app.services.alert_service.settings.TELEGRAM_CHAT_ID", ""):
            res = await send_telegram_notification("test alert")
        assert res["status"] == "skipped"
        assert "not configured" in res["reason"].lower()

    @pytest.mark.asyncio
    async def test_scheduler_groups_by_ticker_isolates_failures_and_enforces_one_shot(self, tmp_path):
        db_url = f"sqlite+aiosqlite:///{tmp_path / 'alerts_test.db'}"
        engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

        svc = AlertService()
        async with session_factory() as db:
            # Two alerts on GOOD.NS (should fetch GOOD.NS only ONCE), one one-shot, one repeating
            a1 = await svc.create_alert(
                AlertCreateRequest(ticker="GOOD.NS", alert_type="price_above", params={"threshold": 100}, one_shot=True),
                db,
            )
            a2 = await svc.create_alert(
                AlertCreateRequest(ticker="GOOD.NS", alert_type="week52_high_touch", params={"tolerance_pct": 2.0}, one_shot=False),
                db,
            )
            # One alert on BROKEN.NS whose data fetch throws
            await svc.create_alert(
                AlertCreateRequest(ticker="BROKEN.NS", alert_type="price_above", params={"threshold": 50}),
                db,
            )

        fetch_calls = []

        async def fake_fetch(ticker, need_calendar=False):
            fetch_calls.append(ticker)
            if ticker == "BROKEN.NS":
                raise RuntimeError("Upstream 503 error")
            return {
                "price": 120.0,
                "high_52w": 121.0,
                "pct_from_52w_high": -0.83,
                "low_52w": 80.0,
                "pct_from_52w_low": 50.0,
            }

        with patch("backend.app.services.alert_service.fetch_ticker_alert_data", side_effect=fake_fetch), \
             patch("backend.app.services.alert_service.settings.TELEGRAM_BOT_TOKEN", ""), \
             patch("backend.app.services.alert_service.settings.SMTP_HOST", ""):
            res = await svc.run_check_cycle(ignore_market_hours=True, session_factory=session_factory)

        # GOOD.NS fetched only ONCE despite 2 active alerts; BROKEN.NS isolated cleanly
        assert fetch_calls.count("GOOD.NS") == 1
        assert res.alerts_checked == 2
        assert res.events_created == 2
        assert len(res.errors) == 1 and res.errors[0].ticker == "BROKEN.NS"

        # Verify one-shot alert became "triggered", repeating stayed "active"
        async with session_factory() as db:
            alerts = {a.id: a for a in await svc.list_alerts(db)}
            assert alerts[a1.id].status == "triggered"
            assert alerts[a2.id].status == "active"

        await engine.dispose()


# ── 5. REST API CRUD & Events Endpoints ───────────────────────────────────────

class TestAlertsAPICRUD:
    @pytest.mark.asyncio
    async def test_full_crud_and_events_endpoints(self, tmp_path):
        db_url = f"sqlite+aiosqlite:///{tmp_path / 'alerts_api.db'}"
        engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

        async def override_get_db():
            async with session_factory() as s:
                yield s

        app.dependency_overrides[get_db] = override_get_db
        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # Create valid alert
                r_create = await client.post("/api/v1/alerts", json={
                    "ticker": "AAPL",
                    "alert_type": "price_above",
                    "params": {"threshold": 250},
                    "cooldown_minutes": 30,
                    "one_shot": True,
                })
                assert r_create.status_code == 201
                aid = r_create.json()["id"]

                # Invalid alert rejected with 422
                r_bad = await client.post("/api/v1/alerts", json={
                    "ticker": "AAPL",
                    "alert_type": "unknown_type",
                    "params": {},
                })
                assert r_bad.status_code == 422

                # List
                r_list = await client.get("/api/v1/alerts")
                assert r_list.status_code == 200 and len(r_list.json()) == 1

                # Pause then resume
                r_pause = await client.patch(f"/api/v1/alerts/{aid}", json={"status": "paused"})
                assert r_pause.status_code == 200 and r_pause.json()["status"] == "paused"
                r_resume = await client.patch(f"/api/v1/alerts/{aid}", json={"status": "active"})
                assert r_resume.status_code == 200 and r_resume.json()["status"] == "active"

                # Status endpoint
                r_status = await client.get("/api/v1/alerts/status")
                assert r_status.status_code == 200
                assert r_status.json()["active_alerts_count"] == 1
                assert r_status.json()["channels"]["in_app"] is True

                # Events endpoint + read-all
                r_ev = await client.get("/api/v1/alerts/events?unread_only=true")
                assert r_ev.status_code == 200 and r_ev.json()["unread_count"] == 0
                r_ra = await client.post("/api/v1/alerts/events/read-all")
                assert r_ra.status_code == 200

                # Delete
                r_del = await client.delete(f"/api/v1/alerts/{aid}")
                assert r_del.status_code == 200 and r_del.json()["deleted"] is True
        finally:
            app.dependency_overrides.pop(get_db, None)
            await engine.dispose()


@pytest.mark.asyncio
async def test_part_a_indicator_alerts_ignore_partial_intraday_bar_but_price_uses_live():
    """
    PART A regression test:
    - An intraday partial bar that spikes Signal Score / RSI while the exchange is open
      must NOT trigger `signal_score_cross` or `rsi_cross` (evaluated on completed bars only).
    - Once the same bar is completed (after market close), the alert DOES trigger and
      records `bar_date` + "based on the close of YYYY-MM-DD".
    - `price_above` alerts continue to use live intraday price.
    """
    import numpy as np
    import pandas as pd
    from unittest.mock import patch
    from backend.app.services.alert_service import fetch_ticker_alert_data

    # 80 business days ending 2026-12-07; prior 79 days flat/declining, last bar (today) huge spike
    dates = pd.bdate_range(end=pd.Timestamp("2026-12-07"), periods=80)
    closes = np.linspace(120.0, 100.0, 79).tolist() + [145.0]
    df = pd.DataFrame(
        {
            "Date": dates,
            "Open": [c - 0.5 for c in closes],
            "High": [c + 1.0 for c in closes],
            "Low": [c - 1.0 for c in closes],
            "Close": closes,
            "Volume": [500_000.0] * 80,
        }
    )

    # NSE open at 11:00 IST on 2026-12-07 -> 05:30 UTC (today's bar is provisional!)
    nse_open_utc = datetime.datetime(2026, 12, 7, 5, 30, tzinfo=datetime.timezone.utc)
    # NSE closed at 16:30 IST on 2026-12-07 -> 11:00 UTC (today's bar is completed!)
    nse_closed_utc = datetime.datetime(2026, 12, 7, 11, 0, tzinfo=datetime.timezone.utc)

    with patch("backend.app.services.alert_service.data_service.get_history_df", new=AsyncMock(return_value=df)):
        md_open = await fetch_ticker_alert_data("DEMO.NS", now_utc=nse_open_utc)
        md_closed = await fetch_ticker_alert_data("DEMO.NS", now_utc=nse_closed_utc)

    # Price uses live intraday bar (145.0) in both cases
    assert md_open["price"] == 145.0
    assert md_open["is_provisional"] is True
    assert md_open["completed_bar_date"] == "2026-12-04"

    assert md_closed["price"] == 145.0
    assert md_closed["is_provisional"] is False
    assert md_closed["completed_bar_date"] == "2026-12-07"

    # Indicator scores must reflect completed bar (negative/low) during open, and jump once closed
    assert md_open["signal_score"] < 0
    assert md_closed["signal_score"] > 20
    assert md_open["rsi_14"] < 50
    assert md_closed["rsi_14"] > 60

    # Price-above alert triggers immediately on live price (145.0 >= 140)
    res_price = evaluate_alert(
        "DEMO.NS",
        "price_above",
        {"threshold": 140.0},
        md_open,
        prev_state={"last_value": 100.0, "condition_met": False},
        now_utc=nse_open_utc,
    )
    assert res_price.triggered is True

    # Signal Score cross up through +10 does NOT trigger on intraday bar
    res_sig_open = evaluate_alert(
        "DEMO.NS",
        "signal_score_cross",
        {"threshold": 10.0, "direction": "up"},
        md_open,
        prev_state={"last_value": -40.0},
        now_utc=nse_open_utc,
    )
    assert res_sig_open.triggered is False

    # Same Signal Score cross DOES trigger once the 2026-12-07 bar is completed
    res_sig_closed = evaluate_alert(
        "DEMO.NS",
        "signal_score_cross",
        {"threshold": 10.0, "direction": "up"},
        md_closed,
        prev_state=res_sig_open.new_state,
        now_utc=nse_closed_utc,
    )
    assert res_sig_closed.triggered is True
    assert res_sig_closed.trigger_values["bar_date"] == "2026-12-07"
    assert res_sig_closed.trigger_values["evaluation_basis"] == "completed_daily_bars"
    assert "based on the close of 2026-12-07" in res_sig_closed.message
