"""
Phase 7 Backtester Upgrade Tests — ZERO real network calls.

All new mechanics verified against exact known-answer synthetic series:
  - Exact legacy reproducibility (fill_rule='same_close', new options off)
  - Next-open fill rule & zero look-ahead proof (mutating future bars cannot change past decisions)
  - Stop-loss gap fill at bar Open (worse than stop price, gap_filled=True)
  - Same-bar conservative stop-first rule (both stop & target touched -> stop wins)
  - Trailing stop monotonic upward ratcheting (never moves down, locks gains)
  - ATR volatility-targeted sizing, whole-share rounding, min 1 share, strict no-leverage cap (<=100% cash)
  - India realistic delivery costs applied on stop-loss exits + gross-vs-net cost impact
  - Chronological IS/OOS split boundaries with zero test-window leakage
  - Rolling walk-forward window stepping
  - Parameter sweep hard cap (150 combinations), <10 trade flag, neighbourhood stability & caching
  - Monte Carlo fixed-seed reproducibility & minimum-trades (<20) guard
  - Monthly returns Year x Month aggregation, exposure %, and <10 trade statistical warning
  - Multi-ticker basket failure isolation, equal-weight dispersion, 50-ticker cap, survivorship bias warning
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd
import pytest
from httpx import ASGITransport, AsyncClient

from backend.app.main import app
from backend.app.services.backtest_engine import (
    INDIA_DP_CHARGES_SELL_FLAT,
    BacktestConfig,
    compute_monthly_returns,
    prepare_enriched_df,
    run_monte_carlo_sim,
    run_parameter_sweep_df,
    run_walk_forward_df,
    simulate_backtest_df,
)
from backend.app.services.backtester_service import backtester_service


def _make_manual_enriched(rows: list[tuple[str, float, float, float, float, float, float]]) -> pd.DataFrame:
    """
    Creates a pre-enriched DataFrame with explicit Open/High/Low/Close/Signal_Score/ATR_14
    so every execution rule can be tested against exact hand-computed outcomes.
    """
    df = pd.DataFrame(rows, columns=["Date", "Open", "High", "Low", "Close", "Signal_Score", "ATR_14"])
    df["Date"] = pd.to_datetime(df["Date"])
    df["Volume"] = 100_000.0
    df["SMA_20"] = df["Close"]
    df["SMA_50"] = df["Close"]
    return df


def _make_oscillating_ohlcv(n: int = 400, seed: int = 7) -> pd.DataFrame:
    """Generates a deterministic oscillating OHLCV series that triggers many trades."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2022-01-03", periods=n)
    t = np.arange(n, dtype=float)
    base = 100.0 + 25.0 * np.sin(t / 12.0) + 0.08 * t + rng.normal(0, 0.8, n)
    base = np.maximum(20.0, base)
    opens = base * (1.0 + rng.normal(0, 0.003, n))
    highs = np.maximum(opens, base) * 1.012
    lows = np.minimum(opens, base) * 0.988
    return pd.DataFrame({
        "Date": dates,
        "Open": opens,
        "High": highs,
        "Low": lows,
        "Close": base,
        "Volume": rng.integers(100_000, 500_000, n).astype(float),
    })


class TestExecutionRealismAndReproducibility:
    def test_legacy_same_close_reproduces_old_backtester_exact(self):
        """
        With fill_rule='same_close' and all new options off, the upgraded engine MUST
        match the exact pre-Phase-7 buy-at-close / sell-at-close math bit-for-bit.
        """
        df = _make_manual_enriched([
            ("2025-01-01", 100, 102, 99, 100.0, 25.0, 2.0),   # Buy at Close 100
            ("2025-01-02", 105, 112, 104, 110.0, 15.0, 2.0),  # Hold
            ("2025-01-03", 111, 115, 109, 110.0, -15.0, 2.0), # Sell at Close 110
            ("2025-01-06", 109, 110, 108, 109.0, 0.0, 2.0),   # Flat
        ])
        cfg = BacktestConfig(
            initial_capital=10000.0,
            buy_threshold=20.0,
            sell_threshold=-10.0,
            commission_pct=0.001,
            cost_model="standard",
            fill_rule="same_close",
        )
        res = simulate_backtest_df(df, cfg, apply_warmup=False, compute_cost_impact=False)
        assert len(res["trades"]) == 1
        tr = res["trades"][0]
        assert tr["entry_date"] == "2025-01-01"
        assert tr["entry_price"] == 100.0
        assert tr["exit_date"] == "2025-01-03"
        assert tr["exit_price"] == 110.0
        # Exact pre-Phase-7 math: shares = 10000*(1-0.001)/100 = 99.9; proceeds = 99.9*110*(1-0.001) = 10978.011
        assert res["summary"]["final_strategy_value"] == pytest.approx(10978.01, abs=0.02)

    def test_next_open_fill_rule_and_zero_lookahead(self):
        """
        1. Signal on day T close MUST execute on day T+1 Open (never day T close).
        2. Appending an extreme crash after bar K must NOT change a single trade or equity point <= bar K.
        """
        # Part 1: exact next-open fill check
        df = _make_manual_enriched([
            ("2025-01-01", 100, 102, 99, 100.0, 30.0, 2.0),   # Signal BUY at close 2025-01-01
            ("2025-01-02", 105, 112, 104, 110.0, 10.0, 2.0),  # Filled at OPEN 105.0!
            ("2025-01-03", 111, 115, 109, 112.0, -20.0, 2.0), # Signal SELL at close 2025-01-03
            ("2025-01-06", 116, 118, 114, 115.0, 0.0, 2.0),   # Exited at OPEN 116.0!
        ])
        cfg = BacktestConfig(initial_capital=10000.0, commission_pct=0.0, fill_rule="next_open")
        res = simulate_backtest_df(df, cfg, apply_warmup=False, compute_cost_impact=False)
        assert len(res["trades"]) == 1
        tr = res["trades"][0]
        assert tr["signal_date"] == "2025-01-01"
        assert tr["entry_date"] == "2025-01-02"
        assert tr["entry_price"] == 105.0
        assert tr["exit_date"] == "2025-01-06"
        assert tr["exit_price"] == 116.0
        assert tr["exit_reason"] == "Signal Exit"

        # Part 2: zero look-ahead proof on full indicator + rolling score pipeline
        full_raw = _make_oscillating_ohlcv(n=220, seed=11)
        cut = 160
        trunc_raw = full_raw.iloc[:cut].copy().reset_index(drop=True)
        # Crash bars after `cut` by -60%
        mutated_raw = full_raw.copy()
        mutated_raw.loc[cut:, ["Open", "High", "Low", "Close"]] *= 0.40

        enr_trunc = prepare_enriched_df(trunc_raw)
        enr_mut = prepare_enriched_df(mutated_raw)

        # Warmup must be matched so bar alignment is identical
        cfg2 = BacktestConfig(initial_capital=10000.0, fill_rule="next_open")
        r_trunc = simulate_backtest_df(enr_trunc.iloc[35:].reset_index(drop=True), cfg2, apply_warmup=False, compute_cost_impact=False)
        r_mut = simulate_backtest_df(enr_mut.iloc[35:].reset_index(drop=True), cfg2, apply_warmup=False, compute_cost_impact=False)

        # Every bar BEFORE the last bar of truncated (last bar liquidates at End of Data) must match identically!
        check_len = len(r_trunc["equity_curve"]) - 1
        for k in range(check_len):
            assert r_trunc["equity_curve"][k]["signal_score"] == r_mut["equity_curve"][k]["signal_score"]
            assert r_trunc["equity_curve"][k]["in_position"] == r_mut["equity_curve"][k]["in_position"]
            assert r_trunc["equity_curve"][k]["strategy_equity"] == r_mut["equity_curve"][k]["strategy_equity"]


class TestRiskExitsAndGaps:
    def test_stop_loss_gap_fills_at_open_worse_than_stop(self):
        """Buy at Open=100, 5% stop=95. Next bar gaps open at 88 -> MUST fill at 88 (gap_filled=True), NOT 95."""
        df = _make_manual_enriched([
            ("2025-01-01", 99, 101, 98, 100, 30.0, 2.0),   # Buy signal
            ("2025-01-02", 100, 103, 99, 102, 10.0, 2.0),  # Enter at Open=100, stop=95
            ("2025-01-03", 88, 94, 86, 90, 10.0, 2.0),     # Gap down open=88 < 95!
            ("2025-01-06", 91, 93, 90, 92, 0.0, 2.0),
        ])
        cfg = BacktestConfig(
            initial_capital=10000.0, commission_pct=0.0, fill_rule="next_open",
            stop_loss_type="pct", stop_loss_value=5.0,
        )
        res = simulate_backtest_df(df, cfg, apply_warmup=False, compute_cost_impact=False)
        assert len(res["trades"]) == 1
        tr = res["trades"][0]
        assert tr["exit_reason"] == "Stop-Loss"
        assert tr["exit_price"] == 88.0
        assert tr["gap_filled"] is True
        assert tr["return_pct"] == pytest.approx(-12.0, abs=0.01)

    def test_same_bar_stop_and_target_both_touched_stop_wins_first(self):
        """When BOTH stop (95) and target (105) touch inside one bar, conservative stop-first rule exits at 95."""
        df = _make_manual_enriched([
            ("2025-01-01", 99, 101, 98, 100, 30.0, 2.0),
            ("2025-01-02", 100, 102, 99, 101, 10.0, 2.0),  # Enter Open=100 -> stop=95, target=105
            ("2025-01-03", 100, 108, 92, 106, 10.0, 2.0),  # Touches BOTH 95 and 105!
            ("2025-01-06", 106, 107, 105, 106, 0.0, 2.0),
        ])
        cfg = BacktestConfig(
            initial_capital=10000.0, commission_pct=0.0, fill_rule="next_open",
            stop_loss_type="pct", stop_loss_value=5.0,
            take_profit_type="pct", take_profit_value=5.0,
        )
        res = simulate_backtest_df(df, cfg, apply_warmup=False, compute_cost_impact=False)
        assert len(res["trades"]) == 1
        tr = res["trades"][0]
        assert tr["exit_reason"] == "Stop-Loss"
        assert tr["exit_price"] == 95.0
        assert tr["gap_filled"] is False

    def test_trailing_stop_ratchets_upward_never_downward(self):
        """Buy at 100 w/ 10% trailing stop (initial 90). Bar rallies to High=120 -> ratchets to 108. Drop to 106 exits @ 108."""
        df = _make_manual_enriched([
            ("2025-01-01", 99, 101, 98, 100, 30.0, 2.0),
            ("2025-01-02", 100, 105, 99, 104, 15.0, 2.0),   # Enter 100 -> trail=90; EOD high=105 -> trail=94.5
            ("2025-01-03", 105, 120, 104, 118, 15.0, 2.0),  # EOD high=120 -> trail ratchets to 108.0!
            ("2025-01-06", 116, 117, 110, 112, 15.0, 2.0),  # Low=110 > 108 -> stays in; trail stays 108.0 (never drops)
            ("2025-01-07", 112, 113, 106, 107, 15.0, 2.0),  # Low=106 <= 108 -> exits @ 108.0!
            ("2025-01-08", 107, 108, 106, 107, 0.0, 2.0),
        ])
        cfg = BacktestConfig(
            initial_capital=10000.0, commission_pct=0.0, fill_rule="next_open",
            trailing_stop_type="pct", trailing_stop_value=10.0,
        )
        res = simulate_backtest_df(df, cfg, apply_warmup=False, compute_cost_impact=False)
        assert len(res["trades"]) == 1
        tr = res["trades"][0]
        assert tr["exit_reason"] == "Trailing Stop"
        assert tr["exit_price"] == pytest.approx(108.0, abs=0.01)
        assert tr["return_pct"] == pytest.approx(8.0, abs=0.01)


class TestPositionSizingAndCosts:
    def test_atr_sizing_whole_shares_and_no_leverage_cap(self):
        """
        1. Hand-computed ATR sizing: cash=10000, risk=1% ($100), entry=50, ATR=2.0, stop=2xATR ($4/sh) -> 25 shares.
        2. Huge risk budget (20% = $2000 / $4 = 500 shares = $25,000 > $10,000 cash) -> capped <= 100% cash (no leverage!).
        3. Price > cash -> < 1 share -> cleanly skipped (0 trades).
        """
        df = _make_manual_enriched([
            ("2025-01-01", 49, 51, 48, 50, 30.0, 2.0),   # Buy signal; ATR=2.0
            ("2025-01-02", 50, 53, 49, 52, 10.0, 2.0),   # Enter Open=50
            ("2025-01-03", 52, 55, 51, 54, -20.0, 2.0),  # Sell signal
            ("2025-01-06", 54, 55, 53, 54, 0.0, 2.0),    # Exit Open=54
        ])
        # Case 1: exact 25 whole shares
        cfg1 = BacktestConfig(
            initial_capital=10000.0, commission_pct=0.0, fill_rule="next_open",
            stop_loss_type="atr", stop_loss_value=2.0,
            sizing_mode="atr_risk", risk_per_trade_pct=1.0,
        )
        r1 = simulate_backtest_df(df, cfg1, apply_warmup=False, compute_cost_impact=False)
        assert r1["trades"][0]["shares"] == 25.0

        # Case 2: risk wants 500 shares ($25k), but cash is $10k with 0.1% comm -> max affordable whole shares = 199 (NO leverage!)
        cfg2 = BacktestConfig(
            initial_capital=10000.0, commission_pct=0.001, fill_rule="next_open",
            stop_loss_type="atr", stop_loss_value=2.0,
            sizing_mode="atr_risk", risk_per_trade_pct=20.0,
        )
        r2 = simulate_backtest_df(df, cfg2, apply_warmup=False, compute_cost_impact=False)
        assert r2["trades"][0]["shares"] == 199.0
        assert r2["trades"][0]["shares"] * 50.0 + r2["trades"][0]["commission_paid"] <= 10050.0

        # Case 3: stock price 20,000 > cash 10,000 -> min 1 share cannot be bought -> 0 trades
        df_exp = _make_manual_enriched([
            ("2025-01-01", 19900, 20100, 19800, 20000, 30.0, 200.0),
            ("2025-01-02", 20000, 20200, 19900, 20100, -20.0, 200.0),
            ("2025-01-03", 20100, 20200, 20000, 20100, 0.0, 200.0),
        ])
        cfg3 = BacktestConfig(
            initial_capital=10000.0, fill_rule="next_open",
            sizing_mode="fixed_fraction", fixed_fraction_pct=100.0,
        )
        r3 = simulate_backtest_df(df_exp, cfg3, apply_warmup=False, compute_cost_impact=False)
        assert len(r3["trades"]) == 0
        assert r3["summary"]["final_strategy_value"] == 10000.0

    def test_india_realistic_costs_applied_on_stop_exit_and_cost_impact(self):
        """India delivery costs (STT + Stamp + NSE/SEBI + GST + Rs 15.34 DP) apply on stop-loss exits too."""
        df = _make_manual_enriched([
            ("2025-01-01", 99, 101, 98, 100, 30.0, 2.0),
            ("2025-01-02", 100, 102, 99, 101, 10.0, 2.0),  # Buy ~100 shares @ 100
            ("2025-01-03", 99, 100, 94, 96, 10.0, 2.0),    # Stop hit @ 95
            ("2025-01-06", 96, 97, 95, 96, 0.0, 2.0),
        ])
        cfg = BacktestConfig(
            initial_capital=10000.0, cost_model="india_realistic", fill_rule="next_open",
            stop_loss_type="pct", stop_loss_value=5.0, whole_shares=True,
        )
        res = simulate_backtest_df(df, cfg, apply_warmup=False, compute_cost_impact=True)
        tr = res["trades"][0]
        assert tr["exit_reason"] == "Stop-Loss"
        # Buy turnover ~9900 -> ~11.75 buy levies; Sell turnover ~9405 -> ~9.74 STT/exch + 15.34 DP = ~25.08; total > 35
        assert tr["commission_paid"] > INDIA_DP_CHARGES_SELL_FLAT + 18.0
        assert res["summary"]["total_commissions_paid"] == pytest.approx(tr["commission_paid"], abs=0.05)
        assert res["summary"]["cost_impact_pct"] < 0.0


class TestWalkForwardSweepMonteCarloReporting:
    def test_is_oos_split_boundaries_and_zero_test_leakage(self):
        """Mutating ONLY the test-window prices must NOT alter the parameters selected on the IS window."""
        raw = _make_oscillating_ohlcv(n=260, seed=21)
        enr1 = prepare_enriched_df(raw)

        # Create a second enriched frame identical in the IS portion, catastrophically altered in OOS portion
        enr2 = enr1.copy()
        warmup = min(35, len(enr1) // 4)
        split_abs = warmup + int(round((len(enr1) - warmup) * 0.70))
        enr2.loc[split_abs:, ["Open", "High", "Low", "Close"]] *= 0.25
        enr2.loc[split_abs:, "Signal_Score"] = -95.0

        cfg = BacktestConfig(initial_capital=10000.0, fill_rule="next_open")
        wf1 = run_walk_forward_df(enr1, cfg, mode="split", in_sample_pct=70.0, ticker="TEST")
        wf2 = run_walk_forward_df(enr2, cfg, mode="split", in_sample_pct=70.0, ticker="TEST")

        # Strict chronological boundary: IS end strictly before OOS start
        assert wf1["in_sample"]["end_date"] < wf1["out_of_sample"]["start_date"]
        # ZERO leakage: chosen thresholds & IS metrics are 100% identical despite mutated test window!
        assert wf1["selected_buy_threshold"] == wf2["selected_buy_threshold"]
        assert wf1["selected_sell_threshold"] == wf2["selected_sell_threshold"]
        assert wf1["in_sample"] == wf2["in_sample"]

    def test_rolling_walk_forward_window_stepping(self):
        raw = _make_oscillating_ohlcv(n=520, seed=33)
        enr = prepare_enriched_df(raw)
        cfg = BacktestConfig(initial_capital=10000.0, fill_rule="next_open")
        wf = run_walk_forward_df(
            enr, cfg, mode="rolling", train_bars=200, test_bars=80,
            buy_grid=[10.0, 25.0], sell_grid=[-20.0, -5.0], ticker="ROLL",
        )
        assert wf["mode"] == "rolling"
        assert len(wf["folds"]) >= 3
        for idx in range(len(wf["folds"]) - 1):
            assert wf["folds"][idx]["test_end"] < wf["folds"][idx + 1]["test_start"]
            assert wf["folds"][idx]["train_end"] < wf["folds"][idx]["test_start"]
        assert len(wf["equity_curve"]) == wf["out_of_sample"]["bars"]

    @pytest.mark.asyncio
    async def test_sweep_grid_cap_and_caching(self):
        raw = _make_oscillating_ohlcv(n=260, seed=44)
        transport = ASGITransport(app=app)
        backtester_service._sweep_cache.clear()

        with patch("backend.app.services.backtester_service.data_service.get_history_df", new=AsyncMock(return_value=raw)):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 1. Exceeding 150 combinations (20 * 10 = 200 valid combos) -> HTTP 400
                r_bad = await client.post("/api/v1/backtest/sweep", json={
                    "ticker": "TEST",
                    "buy_thresholds": [float(x) for x in range(10, 30)],
                    "sell_thresholds": [float(x) for x in range(-20, -10)],
                })
                assert r_bad.status_code == 400
                assert "150" in r_bad.json()["detail"]

                # 2. Valid sweep -> computes cells, stability, IS-vs-OOS warning, and caches
                payload = {
                    "ticker": "TEST",
                    "range": "2y",
                    "buy_thresholds": [10.0, 20.0, 30.0],
                    "sell_thresholds": [-20.0, -10.0, 0.0],
                    "metric": "sharpe",
                }
                r1 = await client.post("/api/v1/backtest/sweep", json=payload)
                assert r1.status_code == 200, r1.text
                b1 = r1.json()
                assert b1["combinations_tested"] == 9
                assert b1["cached"] is False
                assert b1["best_cell"] is not None
                assert b1["neighbour_avg_metric"] is not None
                assert "9 parameter combinations" in b1["overfitting_warning"]

                # 3. Second identical call hits cache
                r2 = await client.post("/api/v1/backtest/sweep", json=payload)
                assert r2.status_code == 200
                assert r2.json()["cached"] is True

    def test_monte_carlo_reproducibility_and_min_trades_guard(self):
        # Fewer than 20 trades -> unavailable with honest message
        mc_low = run_monte_carlo_sim([2.0, -1.0, 3.5] * 4, initial_capital=10000.0, n_runs=500, seed=7, min_trades=20)
        assert mc_low["available"] is False
        assert "not enough trades" in mc_low["message"].lower()
        assert mc_low["final_equity_p50"] is None

        # >= 20 trades with fixed seed -> bit-for-bit reproducible
        sample_rets = [4.0, -2.5, 6.0, -1.5, 3.0, -3.0, 5.5, -2.0, 2.5, -1.0] * 3
        mc1 = run_monte_carlo_sim(sample_rets, initial_capital=10000.0, n_runs=1000, seed=42, min_trades=20)
        mc2 = run_monte_carlo_sim(sample_rets, initial_capital=10000.0, n_runs=1000, seed=42, min_trades=20)
        assert mc1["available"] is True
        assert mc1 == mc2
        assert mc1["final_equity_p5"] <= mc1["final_equity_p50"] <= mc1["final_equity_p95"]
        assert mc1["max_drawdown_p5_pct"] <= mc1["max_drawdown_p50_pct"] <= mc1["max_drawdown_p95_pct"] <= 0.0
        assert "does not predict" in mc1["methodology_note"].lower()

    def test_monthly_returns_aggregation_and_exposure_and_min_trades_warning(self):
        # Known 3-month equity curve: start 100 -> Jan end 110 (+10%), Feb end 104.5 (-5%), Mar end 125.4 (+20%)
        curve = [
            {"date": "2025-01-02", "strategy_equity": 100.0},
            {"date": "2025-01-31", "strategy_equity": 110.0},
            {"date": "2025-02-28", "strategy_equity": 104.5},
            {"date": "2025-03-31", "strategy_equity": 125.4},
        ]
        m_rows = compute_monthly_returns(curve)
        assert len(m_rows) == 1
        assert m_rows[0]["year"] == 2025
        assert m_rows[0]["months"]["Jan"] == pytest.approx(10.0, abs=0.01)
        assert m_rows[0]["months"]["Feb"] == pytest.approx(-5.0, abs=0.01)
        assert m_rows[0]["months"]["Mar"] == pytest.approx(20.0, abs=0.01)
        assert m_rows[0]["ytd_pct"] == pytest.approx(25.4, abs=0.01)

        # Exposure & <10 trades warning check: 4 bars, in position on 2 bars -> 50.0% exposure, 1 trade -> warning set
        df = _make_manual_enriched([
            ("2025-01-01", 100, 101, 99, 100, 30.0, 2.0),  # flat (buy signal)
            ("2025-01-02", 100, 102, 99, 101, 10.0, 2.0),  # in_position = True (1)
            ("2025-01-03", 101, 103, 100, 102, -20.0, 2.0),# in_position = True (2), sell signal
            ("2025-01-06", 102, 103, 101, 102, 0.0, 2.0),  # exited at Open -> in_position = False
        ])
        res = simulate_backtest_df(df, BacktestConfig(fill_rule="next_open"), apply_warmup=False, compute_cost_impact=False)
        assert res["summary"]["exposure_pct"] == pytest.approx(50.0, abs=0.01)
        assert "statistically weak" in res["summary"]["min_trades_warning"].lower()


class TestBasketBacktest:
    @pytest.mark.asyncio
    async def test_basket_backtest_failure_isolation_and_survivorship_warning(self):
        df_a = _make_oscillating_ohlcv(n=180, seed=1)
        df_b = _make_oscillating_ohlcv(n=180, seed=2)
        df_short = _make_oscillating_ohlcv(n=20, seed=3)  # Too short -> skipped
        df_bench = _make_oscillating_ohlcv(n=180, seed=4)

        mock_batch = {"AAA.NS": df_a, "BBB.NS": df_b, "SHORT.NS": df_short, "^NSEI": df_bench}
        transport = ASGITransport(app=app)

        with patch("backend.app.services.backtester_service._batch_download_ohlcv_sync", return_value=mock_batch):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # Custom basket with 4 tickers (2 valid, 1 missing, 1 short)
                r = await client.post("/api/v1/backtest/basket", json={
                    "source": "custom",
                    "tickers": ["AAA.NS", "BBB.NS", "MISSING.NS", "SHORT.NS"],
                    "range": "1y",
                    "initial_capital": 100000.0,
                })
                assert r.status_code == 200, r.text
                body = r.json()
                assert body["status"] == "completed"
                assert body["included_count"] == 2
                assert body["skipped_count"] == 2
                skipped_map = {s["ticker"]: s["reason"] for s in body["skipped_tickers"]}
                assert "MISSING.NS" in skipped_map
                assert "SHORT.NS" in skipped_map
                assert body["dispersion"]["best_ticker"] in ("AAA.NS", "BBB.NS")
                assert len(body["equity_curve"]) > 100

                # > 50 custom tickers rejected (HTTP 400)
                r_cap = await client.post("/api/v1/backtest/basket", json={
                    "source": "custom",
                    "tickers": [f"T{i}.NS" for i in range(55)],
                })
                assert r_cap.status_code == 400
                assert "50" in r_cap.json()["detail"]

                # Universe source emits survivorship bias warning
                with patch(
                    "backend.app.services.backtester_service._load_universe_tickers",
                    return_value=["AAA.NS", "BBB.NS"],
                ):
                    r_u = await client.post("/api/v1/backtest/basket", json={
                        "source": "universe",
                        "universe_id": "nifty50",
                        "range": "1y",
                        "initial_capital": 100000.0,
                    })
                    assert r_u.status_code == 200, r_u.text
                    assert "survivorship bias" in r_u.json()["survivorship_bias_warning"].lower()
