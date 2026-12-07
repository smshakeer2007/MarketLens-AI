"""
Part A (Access Key) & Phase 5 (Portfolio Tracker) backend tests — ZERO real network calls:
  - Access key enforcement on /alerts and /portfolio (set vs unset, wrong key 401, public endpoints unaffected)
  - FIFO lot accounting (partial sells across multiple lots, fees, oversell rejection)
  - XIRR solver against known values & all failure cases (<2 flows, no sign change, <30 days)
  - Multi-currency totals (no silent INR+USD mixing, optional FX conversion, FX unavailable fallback)
  - Portfolio risk engine with short-history exclusion, 95%/99% VaR, correlation heatmap
  - Allocation & descriptive concentration warnings
  - Broker CSV parser (Zerodha, Groww, Generic, bad rows, duplicate detection)
  - Educational SciPy optimizer on synthetic data with known answer
  - Export/Import JSON backup round-trip (replace & merge)
"""
from __future__ import annotations

import datetime
from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.app.db.database import Base, get_db
from backend.app.main import app
from backend.app.services.portfolio_math import (
    compute_allocation_and_concentration,
    compute_fifo_lots,
    compute_portfolio_risk,
    compute_xirr,
    convert_price_series_to_base,
    lookup_fx_on_date,
    optimize_portfolio_weights,
    parse_broker_csv,
)


# ── 1. Part A: Shared Access Key Behaviour ────────────────────────────────────

class TestAccessKeyGuard:
    @pytest.mark.asyncio
    async def test_access_key_required_when_set_and_ignored_when_unset(self, tmp_path):
        db_url = f"sqlite+aiosqlite:///{tmp_path / 'sec_test.db'}"
        engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sf = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

        async def override_db():
            async with sf() as s:
                yield s

        app.dependency_overrides[get_db] = override_db
        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 1. When APP_ACCESS_KEY is unset -> open
                with patch("backend.app.core.security.settings.APP_ACCESS_KEY", ""):
                    assert (await client.get("/api/v1/alerts")).status_code == 200
                    assert (await client.get("/api/v1/portfolio")).status_code == 200

                # 2. When APP_ACCESS_KEY is set -> missing or wrong header returns 401 on /alerts & /portfolio
                with patch("backend.app.core.security.settings.APP_ACCESS_KEY", "top-secret-key"):
                    assert (await client.get("/api/v1/alerts")).status_code == 401
                    assert (await client.get("/api/v1/portfolio")).status_code == 401
                    assert (await client.post("/api/v1/alerts", json={})).status_code == 401
                    assert (await client.post("/api/v1/portfolio/transactions", json={})).status_code == 401
                    assert (
                        await client.get("/api/v1/portfolio", headers={"X-Access-Key": "wrong-key"})
                    ).status_code == 401

                    # Correct key succeeds
                    assert (
                        await client.get("/api/v1/alerts", headers={"X-Access-Key": "top-secret-key"})
                    ).status_code == 200
                    assert (
                        await client.get("/api/v1/portfolio", headers={"X-Access-Key": "top-secret-key"})
                    ).status_code == 200

                    # Public endpoints remain completely unaffected without any header
                    assert (await client.get("/health")).status_code == 200
                    assert (await client.get("/api/v1/screener/presets")).status_code == 200
        finally:
            app.dependency_overrides.pop(get_db, None)
            await engine.dispose()


# ── 2. FIFO Lot Accounting ────────────────────────────────────────────────────

class TestFifoAccounting:
    def test_partial_sell_across_multiple_lots_with_fees(self):
        txs = [
            # Lot 1: 10 shares @ 100 + 10 fee => unit_cost = 101.0
            {"id": 1, "tx_type": "buy", "tx_date": "2025-01-10", "quantity": 10, "price": 100.0, "fees": 10.0},
            # Lot 2: 20 shares @ 150 + 20 fee => unit_cost = 151.0
            {"id": 2, "tx_type": "buy", "tx_date": "2025-03-10", "quantity": 20, "price": 150.0, "fees": 20.0},
            # Sell 15 shares @ 200 - 15 fee => net proceeds = 2985.0
            # Consumes 10 from Lot 1 (cost 1010.0) + 5 from Lot 2 (cost 755.0) => total cost 1765.0
            # Realized P&L = 2985.0 - 1765.0 = 1220.0
            # Remaining: 15 shares of Lot 2 @ 151.0 => invested = 2265.0
            {"id": 3, "tx_type": "sell", "tx_date": "2025-06-10", "quantity": 15, "price": 200.0, "fees": 15.0},
        ]
        res = compute_fifo_lots(txs)
        assert res.quantity == pytest.approx(15.0, 1e-6)
        assert res.average_cost == pytest.approx(151.0, 1e-4)
        assert res.invested_amount == pytest.approx(2265.0, 0.01)
        assert res.realized_pnl == pytest.approx(1220.0, 0.01)
        assert len(res.open_lots) == 1
        assert res.open_lots[0].remaining_quantity == pytest.approx(15.0, 1e-6)

    def test_selling_more_than_held_raises_clear_error(self):
        txs = [
            {"id": 1, "tx_type": "buy", "tx_date": "2025-01-10", "quantity": 5, "price": 100.0, "fees": 0.0},
            {"id": 2, "tx_type": "sell", "tx_date": "2025-02-10", "quantity": 8, "price": 120.0, "fees": 0.0},
        ]
        with pytest.raises(ValueError, match="only 5 shares held"):
            compute_fifo_lots(txs)


# ── 3. XIRR Solver ────────────────────────────────────────────────────────────

class TestXirrSolver:
    def test_known_exact_annual_return(self):
        # Invest 1000 on 2025-01-01, value 1100 exactly 365 days later => 10.00%
        xirr, note = compute_xirr([
            (datetime.date(2025, 1, 1), -1000.0),
            (datetime.date(2026, 1, 1), 1100.0),
        ])
        assert xirr == pytest.approx(10.0, abs=0.05)
        assert note == ""

    def test_known_multi_cashflow_xirr(self):
        # Two buys + final value with known 20% annual compounding
        d0 = datetime.date(2024, 1, 1)
        d1 = datetime.date(2025, 1, 1)  # +366 days
        d2 = datetime.date(2026, 1, 1)  # +731 days
        r = 0.20
        val = 1000.0 * ((1 + r) ** ((d2 - d0).days / 365.0)) + 500.0 * ((1 + r) ** ((d2 - d1).days / 365.0))
        xirr, note = compute_xirr([(d0, -1000.0), (d1, -500.0), (d2, val)])
        assert xirr == pytest.approx(20.0, abs=0.05)
        assert note == ""

    def test_xirr_failure_cases(self):
        # Fewer than 2 flows
        v, msg = compute_xirr([(datetime.date(2025, 1, 1), -1000.0)])
        assert v is None and "2" in msg
        # No sign change
        v, msg = compute_xirr([
            (datetime.date(2025, 1, 1), -1000.0),
            (datetime.date(2026, 1, 1), -500.0),
        ])
        assert v is None and "both" in msg.lower()
        # Holding period < 30 days
        v, msg = compute_xirr([
            (datetime.date(2026, 11, 25), -1000.0),
            (datetime.date(2026, 12, 5), 1050.0),
        ])
        assert v is None and "30" in msg


# ── 4. Risk Engine with Short-History Exclusion ───────────────────────────────

class TestPortfolioRisk:
    def test_risk_metrics_and_short_history_exclusion(self):
        rng = np.random.default_rng(42)
        dates_long = pd.date_range("2025-01-01", periods=150, freq="B")
        dates_short = pd.date_range("2025-07-01", periods=12, freq="B")

        s_a = pd.Series(100.0 * np.cumprod(1.0 + rng.normal(0.0005, 0.012, len(dates_long))), index=dates_long)
        s_b = pd.Series(200.0 * np.cumprod(1.0 + rng.normal(0.0003, 0.018, len(dates_long))), index=dates_long)
        s_short = pd.Series(np.linspace(50, 55, len(dates_short)), index=dates_short)
        s_bench = pd.Series(1000.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.01, len(dates_long))), index=dates_long)

        res = compute_portfolio_risk(
            price_series_map={"AAA.NS": s_a, "BBB.NS": s_b, "NEWIPO.NS": s_short},
            weights={"AAA.NS": 0.5, "BBB.NS": 0.4, "NEWIPO.NS": 0.1},
            benchmark_series=s_bench,
            risk_free_rate=0.0675,
            min_days=30,
        )
        assert set(res["included_tickers"]) == {"AAA.NS", "BBB.NS"}
        assert len(res["excluded_holdings"]) == 1
        assert res["excluded_holdings"][0]["ticker"] == "NEWIPO.NS"
        assert res["annualized_volatility_pct"] > 0
        assert res["max_drawdown_pct"] <= 0
        assert res["var_99_1d_pct"] >= res["var_95_1d_pct"] >= 0
        assert res["beta"] is not None
        assert res["correlation_matrix"]["AAA.NS"]["AAA.NS"] == pytest.approx(1.0, 0.01)


# ── 5. Allocation & Concentration Thresholds ──────────────────────────────────

class TestConcentration:
    def test_concentration_warnings_descriptive_and_threshold_aware(self):
        holdings = [
            {"ticker": "RELIANCE.NS", "sector": "Energy", "value": 50000.0},
            {"ticker": "TCS.NS", "sector": "Technology", "value": 30000.0},
            {"ticker": "INFY.NS", "sector": "Technology", "value": 20000.0},
        ]
        res = compute_allocation_and_concentration(holdings, stock_threshold_pct=25.0, sector_threshold_pct=40.0)
        warn_targets = {(w["kind"], w["target"]) for w in res["warnings"]}
        assert ("single_stock", "RELIANCE.NS") in warn_targets  # 50% > 25%
        assert ("single_stock", "TCS.NS") in warn_targets       # 30% > 25%
        assert ("sector", "Energy") in warn_targets             # 50% > 40%
        assert ("sector", "Technology") in warn_targets         # 50% > 40%
        for w in res["warnings"]:
            assert "buy" not in w["message"].lower() and "sell" not in w["message"].lower()


# ── 6. Broker CSV Parser (Zerodha, Groww, Generic, Bad Rows, Duplicates) ─────

class TestBrokerCsvParser:
    def test_zerodha_format_and_duplicate_detection(self):
        csv_text = (
            "Instrument,Qty.,Avg. cost,LTP\n"
            "NRBBEARING,100,320.50,470.00\n"
            "HDFCBANK,50,1500.00,1650.00\n"
            "NRBBEARING,100,320.50,470.00\n"  # duplicate within CSV
            "BADROW,-5,100.00,120.00\n"       # negative quantity -> invalid
        )
        parsed = parse_broker_csv(
            csv_text,
            default_exchange="NS",
            existing_signatures={("HDFCBANK.NS", 50.0, 1500.0)},
        )
        assert parsed["detected_format"] == "zerodha"
        assert parsed["total_rows"] == 4
        assert parsed["valid_rows"] == 3
        assert parsed["invalid_rows"] == 1
        assert parsed["duplicate_rows"] == 2  # HDFCBANK (existing DB) + 2nd NRBBEARING (intra-CSV)
        assert parsed["rows"][0]["ticker"] == "NRBBEARING.NS"
        assert parsed["rows"][1]["is_duplicate"] is True
        assert parsed["rows"][3]["is_valid"] is False

    def test_groww_and_generic_formats(self):
        groww_csv = "Stock Name,Symbol,Quantity,Average Buy Price\nInfosys,INFY,25,1400\n"
        p_g = parse_broker_csv(groww_csv, default_exchange="BO")
        assert p_g["detected_format"] == "groww"
        assert p_g["rows"][0]["ticker"] == "INFY.BO"
        assert p_g["rows"][0]["currency"] == "INR"

        us_csv = "ticker,quantity,avg_cost,currency\nAAPL,10,185.5,USD\n"
        p_u = parse_broker_csv(us_csv, default_exchange="NONE")
        assert p_u["detected_format"] == "generic"
        assert p_u["rows"][0]["ticker"] == "AAPL"
        assert p_u["rows"][0]["currency"] == "USD"


# ── 7. Educational Optimizer on Synthetic Data with Known Answer ──────────────

class TestPortfolioOptimizer:
    def test_min_variance_prefers_low_vol_asset_and_respects_cap(self):
        rng = np.random.default_rng(7)
        n = 180
        dates = pd.date_range("2025-01-01", periods=n, freq="B")
        # SAFE has tiny volatility (0.2% daily), RISKY1 & RISKY2 have high volatility (2.5% daily)
        # STAR has strong positive drift & moderate vol
        r_safe = rng.normal(0.0002, 0.002, n)
        r_star = rng.normal(0.0020, 0.008, n)
        r_risky = rng.normal(0.0001, 0.025, n)
        df = pd.DataFrame({
            "SAFE": 100 * np.cumprod(1 + r_safe),
            "STAR": 100 * np.cumprod(1 + r_star),
            "RISKY": 100 * np.cumprod(1 + r_risky),
        }, index=dates)

        opt = optimize_portfolio_weights(
            price_df=df,
            current_weights={"SAFE": 0.1, "STAR": 0.1, "RISKY": 0.8},
            risk_free_rate=0.04,
            max_weight=0.50,
            min_days=60,
        )
        # Min-variance must put maximum allowed weight (50%) in SAFE and beat current vol
        assert opt["min_variance"]["weights"]["SAFE"] >= 49.0
        assert opt["min_variance"]["volatility_pct"] < opt["current_portfolio"]["volatility_pct"]
        # Max-Sharpe must put maximum allowed weight in STAR and beat current Sharpe
        assert opt["max_sharpe"]["weights"]["STAR"] >= 45.0
        assert opt["max_sharpe"]["sharpe_ratio"] > opt["current_portfolio"]["sharpe_ratio"]
        assert len(opt["efficient_frontier"]) >= 5

    def test_optimizer_rejects_fewer_than_3_holdings(self):
        dates = pd.date_range("2025-01-01", periods=100, freq="B")
        df = pd.DataFrame({"A": np.linspace(100, 110, 100), "B": np.linspace(50, 60, 100)}, index=dates)
        with pytest.raises(ValueError, match="at least 3 holdings"):
            optimize_portfolio_weights(df, {"A": 0.5, "B": 0.5})


# ── 8. End-to-End Multi-Currency Summary + Export/Import Round Trip ──────────

class TestPortfolioApiRoundTrip:
    @pytest.mark.asyncio
    async def test_multi_currency_and_export_import_round_trip(self, tmp_path):
        db_url = f"sqlite+aiosqlite:///{tmp_path / 'port_rt.db'}"
        engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sf = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

        async def override_db():
            async with sf() as s:
                yield s

        app.dependency_overrides[get_db] = override_db
        try:
            transport = ASGITransport(app=app)
            with patch("backend.app.core.security.settings.APP_ACCESS_KEY", ""), \
                 patch(
                     "backend.app.services.portfolio_tracker_service.portfolio_tracker_service.get_live_quotes",
                     new=AsyncMock(return_value={"NRBBEARING.NS": (470.0, 460.0), "AAPL": (345.0, 340.0)}),
                 ), \
                 patch(
                     "backend.app.services.portfolio_tracker_service.portfolio_tracker_service.get_usd_inr_rate",
                     new=AsyncMock(return_value=None),  # Test FX unavailable fallback!
                 ):
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    # Add INR & USD transactions
                    r1 = await client.post("/api/v1/portfolio/transactions", json={
                        "ticker": "NRBBEARING.NS", "tx_type": "buy", "tx_date": "2025-06-01",
                        "quantity": 100, "price": 300.0, "fees": 50.0,
                    })
                    assert r1.status_code == 201
                    r2 = await client.post("/api/v1/portfolio/transactions", json={
                        "ticker": "AAPL", "tx_type": "buy", "tx_date": "2025-06-01",
                        "quantity": 10, "price": 250.0, "fees": 5.0,
                    })
                    assert r2.status_code == 201

                    # Summary separates INR & USD; combined=None when FX unavailable
                    r_sum = await client.get("/api/v1/portfolio?base_currency=INR")
                    assert r_sum.status_code == 200
                    body = r_sum.json()
                    currencies = {c["currency"] for c in body["totals_by_currency"]}
                    assert currencies == {"INR", "USD"}
                    assert body["combined"] is None
                    assert "unavailable" in body["fx_note"].lower()

                    # Export backup
                    r_exp = await client.get("/api/v1/portfolio/export")
                    assert r_exp.status_code == 200
                    backup = r_exp.json()
                    assert len(backup["holdings"]) == 2

                    # Merge re-import skips duplicates (no doubling!)
                    r_merge = await client.post("/api/v1/portfolio/import", json={
                        "mode": "merge",
                        "holdings": backup["holdings"],
                    })
                    assert r_merge.status_code == 200
                    assert r_merge.json()["transactions_imported"] == 0
                    assert r_merge.json()["duplicates_skipped"] == 2

                    # Replace re-import WITHOUT confirm_replace must be rejected (HTTP 400)
                    r_rep_denied = await client.post("/api/v1/portfolio/import", json={
                        "mode": "replace",
                        "holdings": backup["holdings"],
                    })
                    assert r_rep_denied.status_code == 400
                    assert "confirm_replace" in r_rep_denied.json()["detail"].lower()

                    # Replace re-import WITH confirm_replace=True restores exact count
                    r_rep = await client.post("/api/v1/portfolio/import", json={
                        "mode": "replace",
                        "confirm_replace": True,
                        "holdings": backup["holdings"],
                    })
                    assert r_rep.status_code == 200
                    assert r_rep.json()["transactions_imported"] == 2
        finally:
            app.dependency_overrides.pop(get_db, None)
            await engine.dispose()


# ── 9. Part A Fixes: Mixed-Currency FX Risk, Historical-FX Combined XIRR, Optimizer Sensitivity

class TestMixedCurrencyFxAndSensitivity:
    def test_convert_price_series_known_answer_and_fx_move_impact(self):
        """
        Two-currency portfolio: 50% INR stock (flat 0% daily return) + 50% USD stock (flat 0% USD return).
        - Case 1 (flat FX = 80.0): converted INR portfolio has 0% return and 0% volatility.
        - Case 2 (USD appreciates +0.1% per day vs INR, with a missing holiday date in FX):
          USD holding in INR grows +0.1%/day -> 50% weight portfolio grows +0.05%/day (~12.6% annualized!).
          Proves currency moves directly change the computed portfolio risk.
        """
        dates = pd.bdate_range("2025-01-01", periods=100)
        inr_stock = pd.Series(np.full(100, 1000.0), index=dates)
        usd_stock = pd.Series(np.full(100, 100.0), index=dates)

        # Case 1: Constant USD/INR = 80
        fx_flat = pd.Series(np.full(100, 80.0), index=dates)
        conv_flat, applied_flat, _ = convert_price_series_to_base(
            {"INR.NS": inr_stock, "USD": usd_stock},
            {"INR.NS": "INR", "USD": "USD"},
            fx_flat,
            base_currency="INR",
        )
        assert applied_flat is True
        risk_flat = compute_portfolio_risk(
            conv_flat, {"INR.NS": 0.5, "USD": 0.5}, benchmark_series=None, risk_free_rate=0.065
        )
        assert risk_flat["annualized_return_pct"] == pytest.approx(0.0, abs=0.01)
        assert risk_flat["annualized_volatility_pct"] == pytest.approx(0.0, abs=0.01)

        # Case 2: USD appreciates +0.1%/day against INR (drop 2 dates from FX to verify holiday ffill)
        fx_rising_full = pd.Series(80.0 * (1.001 ** np.arange(100)), index=dates)
        fx_rising_with_holidays = fx_rising_full.drop(index=[dates[10], dates[50]])
        conv_rising, applied_rising, note_rising = convert_price_series_to_base(
            {"INR.NS": inr_stock, "USD": usd_stock},
            {"INR.NS": "INR", "USD": "USD"},
            fx_rising_with_holidays,
            base_currency="INR",
        )
        assert applied_rising is True
        assert "INR=X" in note_rising
        # Holiday date 10 was forward-filled from date 9
        assert conv_rising["USD"].iloc[10] == pytest.approx(conv_rising["USD"].iloc[9], rel=1e-6)

        risk_rising = compute_portfolio_risk(
            conv_rising, {"INR.NS": 0.5, "USD": 0.5}, benchmark_series=None, risk_free_rate=0.065
        )
        # Expected annualized return: ~0.5 * 0.001 * 252 = 12.6%
        assert risk_rising["annualized_return_pct"] == pytest.approx(12.6, abs=0.35)
        assert risk_rising["annualized_return_pct"] > risk_flat["annualized_return_pct"] + 10.0

    @pytest.mark.asyncio
    async def test_combined_xirr_historical_fx_and_fallback_approximate_label(self, tmp_path):
        """
        Buy 10 shares of AAPL at $100 exactly 365 days ago when USD/INR was 80.0 (cost = ₹80,000).
        Today AAPL is STILL $100 (0% USD return), while live USD/INR is 88.0 (value = ₹88,000).
        - With historical FX series -> combined INR XIRR MUST be ~+10.0% and xirr_is_approximate=False.
        - Without historical FX series -> falls back to today's FX (0% XIRR) and sets
          xirr_is_approximate=True with 'approximate' note.
        """
        db_url = f"sqlite+aiosqlite:///{tmp_path / 'fx_xirr.db'}"
        engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sf = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

        async def override_db():
            async with sf() as s:
                yield s

        buy_date = datetime.date.today() - datetime.timedelta(days=365)
        hist_fx_series = pd.Series(
            [80.0, 84.0, 88.0],
            index=pd.to_datetime([buy_date, buy_date + datetime.timedelta(days=180), datetime.date.today()]),
        )

        app.dependency_overrides[get_db] = override_db
        try:
            transport = ASGITransport(app=app)
            with patch("backend.app.core.security.settings.APP_ACCESS_KEY", ""), \
                 patch(
                     "backend.app.services.portfolio_tracker_service.portfolio_tracker_service.get_live_quotes",
                     new=AsyncMock(return_value={"AAPL": (100.0, 100.0)}),
                 ), \
                 patch(
                     "backend.app.services.portfolio_tracker_service.portfolio_tracker_service.get_usd_inr_rate",
                     new=AsyncMock(return_value=(88.0, "2026-12-07T00:00:00Z")),
                 ):
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    r = await client.post("/api/v1/portfolio/transactions", json={
                        "ticker": "AAPL", "tx_type": "buy", "tx_date": buy_date.isoformat(),
                        "quantity": 10, "price": 100.0, "fees": 0.0,
                    })
                    assert r.status_code == 201

                    # 1. With historical FX series available
                    with patch(
                        "backend.app.services.portfolio_tracker_service.portfolio_tracker_service.get_historical_usd_inr",
                        new=AsyncMock(return_value=hist_fx_series),
                    ):
                        r_hist = await client.get("/api/v1/portfolio?base_currency=INR")
                        assert r_hist.status_code == 200
                        comb = r_hist.json()["combined"]
                        assert comb is not None
                        assert comb["xirr_is_approximate"] is False
                        assert comb["xirr_pct"] == pytest.approx(10.0, abs=0.25)

                    # 2. Fallback when historical FX series unavailable
                    with patch(
                        "backend.app.services.portfolio_tracker_service.portfolio_tracker_service.get_historical_usd_inr",
                        new=AsyncMock(return_value=None),
                    ):
                        r_fb = await client.get("/api/v1/portfolio?base_currency=INR")
                        assert r_fb.status_code == 200
                        comb_fb = r_fb.json()["combined"]
                        assert comb_fb is not None
                        assert comb_fb["xirr_is_approximate"] is True
                        assert "approximate" in comb_fb["xirr_note"].lower()
                        assert comb_fb["xirr_pct"] == pytest.approx(0.0, abs=0.25)
        finally:
            app.dependency_overrides.pop(get_db, None)
            await engine.dispose()

    @pytest.mark.asyncio
    async def test_risk_and_optimizer_base_currency_and_lookback_sensitivity(self, tmp_path):
        db_url = f"sqlite+aiosqlite:///{tmp_path / 'opt_sens.db'}"
        engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sf = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

        async def override_db():
            async with sf() as s:
                yield s

        rng = np.random.default_rng(7)
        dates = pd.bdate_range(end=datetime.date.today(), periods=760)
        # 3 holdings: 2 INR + 1 USD + INR=X + benchmarks
        mock_hist = {
            "TCS.NS": pd.Series(3000 * np.cumprod(1 + rng.normal(0.0004, 0.012, len(dates))), index=dates),
            "INFY.NS": pd.Series(1500 * np.cumprod(1 + rng.normal(0.0003, 0.014, len(dates))), index=dates),
            "AAPL": pd.Series(200 * np.cumprod(1 + rng.normal(0.0006, 0.015, len(dates))), index=dates),
            "INR=X": pd.Series(82.0 * (1.0001 ** np.arange(len(dates))), index=dates),
            "^NSEI": pd.Series(22000 * np.cumprod(1 + rng.normal(0.0004, 0.01, len(dates))), index=dates),
            "SPY": pd.Series(500 * np.cumprod(1 + rng.normal(0.0005, 0.01, len(dates))), index=dates),
        }

        app.dependency_overrides[get_db] = override_db
        try:
            transport = ASGITransport(app=app)
            with patch("backend.app.core.security.settings.APP_ACCESS_KEY", ""), \
                 patch(
                     "backend.app.services.portfolio_tracker_service.portfolio_tracker_service.get_live_quotes",
                     new=AsyncMock(return_value={
                         "TCS.NS": (3500.0, 3480.0),
                         "INFY.NS": (1600.0, 1590.0),
                         "AAPL": (220.0, 218.0),
                     }),
                 ), \
                 patch(
                     "backend.app.services.portfolio_tracker_service.portfolio_tracker_service.get_usd_inr_rate",
                     new=AsyncMock(return_value=(85.0, "2026-12-07T00:00:00Z")),
                 ), \
                 patch(
                     "backend.app.services.portfolio_tracker_service.portfolio_tracker_service.get_sectors",
                     new=AsyncMock(return_value={"TCS.NS": "Technology", "INFY.NS": "Technology", "AAPL": "Technology"}),
                 ), \
                 patch(
                     "backend.app.services.portfolio_tracker_service._batch_fetch_history_sync",
                     side_effect=lambda tickers, period: {t: mock_hist[t] for t in tickers if t in mock_hist},
                 ):
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    for ticker, qty, price in [("TCS.NS", 10, 3000.0), ("INFY.NS", 10, 1500.0), ("AAPL", 5, 200.0)]:
                        r = await client.post("/api/v1/portfolio/transactions", json={
                            "ticker": ticker, "tx_type": "buy", "tx_date": "2025-01-10",
                            "quantity": qty, "price": price, "fees": 0.0,
                        })
                        assert r.status_code == 201

                    # Risk in USD picks SPY benchmark and converts INR holdings via INR=X
                    r_risk = await client.get("/api/v1/portfolio/risk?lookback=1y&base_currency=USD")
                    assert r_risk.status_code == 200
                    rk = r_risk.json()
                    assert rk["base_currency"] == "USD"
                    assert rk["benchmark"] == "SPY"
                    assert rk["fx_applied"] is True
                    assert len(rk["included_tickers"]) == 3

                    # Optimizer returns base_currency, fx_applied, and 6M / 1Y / 3Y sensitivity
                    r_opt = await client.get("/api/v1/portfolio/optimize?lookback=1y&max_weight=0.5&base_currency=INR")
                    assert r_opt.status_code == 200, r_opt.text
                    op = r_opt.json()
                    assert op["base_currency"] == "INR"
                    assert op["fx_applied"] is True
                    assert "in-sample" in op["warning"].lower()
                    assert [s["lookback"] for s in op["lookback_sensitivity"]] == ["6mo", "1y", "3y"]
                    for s in op["lookback_sensitivity"]:
                        assert s["data_points"] >= 60
                        assert set(s["max_sharpe_weights"].keys()) == {"TCS.NS", "INFY.NS", "AAPL"}
        finally:
            app.dependency_overrides.pop(get_db, None)
            await engine.dispose()
