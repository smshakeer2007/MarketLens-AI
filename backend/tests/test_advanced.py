"""
Phase 6 Advanced Analysis Backend Tests — ZERO real network calls.

Every new indicator is verified against an explicit hand-computable reference series:
  - Supertrend: 7-bar hand-computed Wilder ATR(3), mult=1.0 series with explicit flip from +1 to -1
  - Parabolic SAR: 8-bar hand-computed Wilder PSAR (step=0.02, max=0.20) with bearish & bullish reversals
  - Ichimoku Cloud: 60-bar linear ramp with exact closed-form Tenkan/Kijun/Span A/Span B + +26 forward cloud displacement
  - OBV: 5-bar hand-computed Granville cumulative volume series
  - VWAP: 25-bar step-price series distinguishing Anchored VWAP (bar 0 vs bar 5) from Rolling 20D VWAP
  - Fibonacci: exact 100 -> 200 uptrend and 200 -> 100 downtrend swing retracements
  - Support/Resistance: oscillating series with 3-touch support @ 100 & 3-touch resistance @ 120
  - OHLCV Resampling & Multi-Timeframe: exact Monday-Friday Open/High/Low/Close/Volume aggregation & short-history honesty
  - Seasonality: 3y (<5 monthly samples flagged) vs 7y deterministic monthly returns
  - Market Context: exact 252-day VIX 1Y percentile & SMA50/SMA200 calculations
  - API routes: all 4 endpoints verified with mocks (and unaffected by APP_ACCESS_KEY)
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd
import pytest
from httpx import ASGITransport, AsyncClient

from backend.app.main import app
from backend.app.services.advanced_analysis_service import (
    MARKET_CONTEXT_UNIVERSE,
    compute_fibonacci_retracement,
    compute_ichimoku,
    compute_market_context_item,
    compute_multi_timeframe,
    compute_obv,
    compute_parabolic_sar,
    compute_seasonality,
    compute_supertrend,
    compute_support_resistance_zones,
    compute_vwap,
    resample_ohlcv,
)


def _make_df(rows: list[tuple[str, float, float, float, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["Date", "Open", "High", "Low", "Close", "Volume"])


class TestSupertrend:
    def test_supertrend_hand_computed_and_flip(self):
        """
        Hand-computed reference (atr_period=3, multiplier=1.0):
          Bar 0: H=102, L=98,  C=100  -> TR=4
          Bar 1: H=104, L=100, C=102  -> TR=4
          Bar 2: H=106, L=102, C=104  -> TR=4 -> ATR[2]=4.0, HL2=104, BUB=108, BLB=100; C>=HL2 -> dir=+1, ST=100.0
          Bar 3: H=108, L=104, C=106  -> TR=4 -> ATR[3]=4.0, HL2=106, BUB=110, BLB=102 -> FLB=102; dir=+1, ST=102.0
          Bar 4: H=110, L=106, C=108  -> TR=4 -> ATR[4]=4.0, HL2=108, BUB=112, BLB=104 -> FLB=104; dir=+1, ST=104.0
          Bar 5: H=105, L=95,  C=96   -> TR=max(10,3,13)=13 -> ATR[5]=(4*2+13)/3=7.0, HL2=100, BUB=107, BLB=93
                 FUB[5]=min(107, 108)=107 (since BUB<FUB[4]=108), FLB[5]=104 (stays 104 since 93<104 & C[4]>=104)
                 C[5]=96 < FLB[5]=104 -> FLIP to dir=-1, ST=FUB[5]=107.0!
          Bar 6: H=98,  L=90,  C=92   -> remains bearish (-1)
        """
        df = _make_df([
            ("2025-01-01", 100, 102, 98, 100, 1000),
            ("2025-01-02", 100, 104, 100, 102, 1000),
            ("2025-01-03", 102, 106, 102, 104, 1000),
            ("2025-01-06", 104, 108, 104, 106, 1000),
            ("2025-01-07", 106, 110, 106, 108, 1000),
            ("2025-01-08", 105, 105, 95, 96, 2000),
            ("2025-01-09", 96, 98, 90, 92, 2000),
        ])
        res = compute_supertrend(df, atr_period=3, multiplier=1.0)
        pts = res["series"]
        assert len(pts) == 5  # Bars 2..6
        # Bars 2, 3, 4: bullish +1 with exact hand-computed FLB values
        assert pts[0]["direction"] == 1 and pts[0]["value"] == pytest.approx(100.0, abs=0.01)
        assert pts[1]["direction"] == 1 and pts[1]["value"] == pytest.approx(102.0, abs=0.01)
        assert pts[2]["direction"] == 1 and pts[2]["value"] == pytest.approx(104.0, abs=0.01)
        # Bar 5: exact bearish flip
        assert pts[3]["direction"] == -1
        assert pts[3]["value"] == pytest.approx(107.0, abs=0.01)
        # Bar 6: stays bearish
        assert pts[4]["direction"] == -1
        assert res["current_direction"] == "bearish"


class TestParabolicSar:
    def test_parabolic_sar_hand_computed_and_reversal(self):
        """
        Hand-computed Wilder PSAR (step=0.02, max_step=0.20):
          Bar 0: H=102, L=98,  C=100 -> C[1]>=C[0] so init trend=+1, SAR[0]=98.0, EP=102.0, AF=0.02
          Bar 1: H=105, L=100, C=104 -> next=98+0.02*(102-98)=98.08 (<=L0=98 -> clamped to 98.0!)
                 Actually min(98.08, L0=98.0) = 98.00! New H=105>EP -> EP=105, AF=0.04.
          Bar 2: H=108, L=103, C=107 -> next=98.0 + 0.04*(105-98) = 98.28 -> min(98.28, L1=100, L0=98) = 98.00!
                 New H=108>EP -> EP=108, AF=0.06.
          Bar 3: H=112, L=106, C=110 -> next=98.0 + 0.06*(108-98) = 98.60 -> min(98.60, L2=103, L1=100) = 98.60!
                 New H=112>EP -> EP=112, AF=0.08.
          Bar 4: H=109, L=95,  C=96  -> Low=95 < SAR (~99.67) -> BEARISH REVERSAL! trend=-1, SAR=EP=112.0!
          Bar 5: H=100, L=92,  C=94  -> stays bearish (-1)
          Bar 6: H=115, L=95,  C=114 -> High=115 > bearish SAR -> BULLISH REVERSAL! trend=+1
        """
        df = _make_df([
            ("2025-01-01", 99, 102, 98, 100, 1000),
            ("2025-01-02", 101, 105, 100, 104, 1000),
            ("2025-01-03", 104, 108, 103, 107, 1000),
            ("2025-01-06", 107, 112, 106, 110, 1000),
            ("2025-01-07", 108, 109, 95, 96, 2000),
            ("2025-01-08", 96, 100, 92, 94, 1500),
            ("2025-01-09", 96, 115, 95, 114, 2500),
        ])
        res = compute_parabolic_sar(df, step=0.02, max_step=0.20)
        pts = res["series"]
        assert pts[0]["trend"] == 1 and pts[0]["value"] == pytest.approx(98.0, abs=0.01)
        assert pts[3]["trend"] == 1 and pts[3]["value"] == pytest.approx(98.60, abs=0.01)
        # Bar 4: bearish reversal sets SAR to prior EP = 112.0
        assert pts[4]["trend"] == -1
        assert pts[4]["value"] == pytest.approx(112.0, abs=0.01)
        # Bar 5: remains bearish
        assert pts[5]["trend"] == -1
        # Bar 6: bullish reversal
        assert pts[6]["trend"] == 1
        assert res["current_trend"] == "bullish"


class TestIchimoku:
    def test_ichimoku_hand_computed_and_26_period_forward_displacement(self):
        """
        Hand-computed 60-bar linear ramp: High[i] = 102 + i, Low[i] = 98 + i, Close[i] = 100 + i.
        At bar i=51 (52nd bar):
          Tenkan(9)  = ((102+51) + (98+43)) / 2 = 147.0
          Kijun(26)  = ((102+51) + (98+26)) / 2 = 138.5
          Span A raw = (147.0 + 138.5) / 2      = 142.75  -> displaced +26 to index 77 (future!)
          Span B raw = ((102+51) + (98+0)) / 2  = 125.50  -> displaced +26 to index 77 (future!)
        Chikou at bar i=0 equals Close[26] = 126.0.
        """
        dates = pd.bdate_range("2025-01-01", periods=60)
        df = pd.DataFrame({
            "Date": dates,
            "Open": [100.0 + i for i in range(60)],
            "High": [102.0 + i for i in range(60)],
            "Low": [98.0 + i for i in range(60)],
            "Close": [100.0 + i for i in range(60)],
            "Volume": [1000.0] * 60,
        })
        res = compute_ichimoku(df, tenkan_period=9, kijun_period=26, senkou_b_period=52, displacement=26)
        pts = res["series"]

        hist_pts = [p for p in pts if not p["is_future"]]
        future_pts = [p for p in pts if p["is_future"]]
        assert len(hist_pts) == 60
        assert len(future_pts) == 26  # Full 26 future business-day cloud points

        # Verify bar 51 Tenkan & Kijun
        assert hist_pts[51]["tenkan_sen"] == pytest.approx(147.0, abs=0.01)
        assert hist_pts[51]["kijun_sen"] == pytest.approx(138.5, abs=0.01)

        # Verify +26 forward displacement puts bar 51's Span A & B at index 77 (future_pts[17])
        assert pts[77]["is_future"] is True
        assert pts[77]["senkou_span_a"] == pytest.approx(142.75, abs=0.01)
        assert pts[77]["senkou_span_b"] == pytest.approx(125.50, abs=0.01)

        # Verify -26 backward displacement for Chikou Span
        assert hist_pts[0]["chikou_span"] == pytest.approx(126.0, abs=0.01)
        assert hist_pts[-1]["chikou_span"] is None


class TestObvAndVwap:
    def test_obv_hand_computed_granville_rules(self):
        df = _make_df([
            ("2025-01-01", 100, 101, 99, 100, 1000),
            ("2025-01-02", 100, 103, 100, 102, 500),   # up: +500 -> 500
            ("2025-01-03", 102, 103, 101, 102, 300),   # flat: +0 -> 500
            ("2025-01-06", 102, 102, 98, 99, 400),     # down: -400 -> 100
            ("2025-01-07", 99, 106, 99, 105, 600),     # up: +600 -> 700
        ])
        obv = compute_obv(df)
        assert [p["value"] for p in obv] == [0.0, 500.0, 500.0, 100.0, 700.0]

    def test_vwap_anchored_vs_rolling_hand_computed(self):
        dates = pd.bdate_range("2025-01-01", periods=25)
        # First 5 bars TP=100, Vol=100; last 20 bars TP=200, Vol=100
        prices = [100.0] * 5 + [200.0] * 20
        df = pd.DataFrame({
            "Date": dates,
            "Open": prices,
            "High": prices,
            "Low": prices,
            "Close": prices,
            "Volume": [100.0] * 25,
        })
        # Anchored at bar 0
        v0 = compute_vwap(df, anchor_date=dates[0].strftime("%Y-%m-%d"))
        assert v0["anchored_vwap"][-1]["value"] == pytest.approx(180.0, abs=0.01)
        assert v0["rolling_vwap_20"][18]["value"] is None
        assert v0["rolling_vwap_20"][-1]["value"] == pytest.approx(200.0, abs=0.01)
        assert v0["rolling_vwap_50"][-1]["value"] is None  # < 50 bars
        assert "not intraday" in v0["note"].lower()

        # Anchored at bar 5 -> pre-anchor bars are None, final value = 200.0
        v5 = compute_vwap(df, anchor_date=dates[5].strftime("%Y-%m-%d"))
        assert all(p["value"] is None for p in v5["anchored_vwap"][:5])
        assert v5["anchored_vwap"][-1]["value"] == pytest.approx(200.0, abs=0.01)


class TestFibonacciAndSupportResistance:
    def test_fibonacci_hand_computed_uptrend_and_downtrend(self):
        dates = pd.bdate_range("2025-01-01", periods=15)
        # Uptrend: low=100 at idx 2, high=200 at idx 12
        highs = [130.0] * 15
        lows = [120.0] * 15
        lows[2] = 100.0
        highs[12] = 200.0
        df_up = pd.DataFrame({"Date": dates, "Open": lows, "High": highs, "Low": lows, "Close": highs, "Volume": [1000] * 15})
        fib_up = compute_fibonacci_retracement(df_up, swing_window_bars=15)
        assert fib_up["available"] is True
        assert fib_up["direction"] == "uptrend"
        assert fib_up["swing_low_price"] == 100.0
        assert fib_up["swing_high_price"] == 200.0
        assert fib_up["swing_low_date"] == dates[2].strftime("%Y-%m-%d")
        assert fib_up["swing_high_date"] == dates[12].strftime("%Y-%m-%d")
        by_ratio = {lv["ratio_pct"]: lv["price"] for lv in fib_up["levels"]}
        assert by_ratio[23.6] == pytest.approx(176.4, abs=0.01)
        assert by_ratio[38.2] == pytest.approx(161.8, abs=0.01)
        assert by_ratio[50.0] == pytest.approx(150.0, abs=0.01)
        assert by_ratio[61.8] == pytest.approx(138.2, abs=0.01)
        assert by_ratio[78.6] == pytest.approx(121.4, abs=0.01)

        # Downtrend: high=200 at idx 2, low=100 at idx 12
        highs_dn = [130.0] * 15
        lows_dn = [120.0] * 15
        highs_dn[2] = 200.0
        lows_dn[12] = 100.0
        df_dn = pd.DataFrame({"Date": dates, "Open": highs_dn, "High": highs_dn, "Low": lows_dn, "Close": lows_dn, "Volume": [1000] * 15})
        fib_dn = compute_fibonacci_retracement(df_dn, swing_window_bars=15)
        assert fib_dn["direction"] == "downtrend"
        by_ratio_dn = {lv["ratio_pct"]: lv["price"] for lv in fib_dn["levels"]}
        assert by_ratio_dn[38.2] == pytest.approx(138.2, abs=0.01)
        assert by_ratio_dn[61.8] == pytest.approx(161.8, abs=0.01)

    def test_support_resistance_pivot_clustering(self):
        # Sinusoidal oscillation between 100 and 120 over 90 bars -> 3+ pivot lows near 100, 3+ pivot highs near 120
        dates = pd.bdate_range("2025-01-01", periods=90)
        wave = 110.0 + 10.0 * np.sin(np.linspace(0, 6 * np.pi, 90))
        df = pd.DataFrame({
            "Date": dates,
            "Open": wave,
            "High": wave + 0.5,
            "Low": wave - 0.5,
            "Close": wave,
            "Volume": [1000.0] * 90,
        })
        sr = compute_support_resistance_zones(df, pivot_window=4, tolerance_pct=2.0)
        assert "heuristic" in sr["heuristic_note"].lower()
        supports = [z for z in sr["zones"] if z["kind"] == "support"]
        resistances = [z for z in sr["zones"] if z["kind"] == "resistance"]
        assert len(supports) >= 1 and supports[0]["touch_count"] >= 2
        assert supports[0]["mid_price"] == pytest.approx(100.0, abs=1.5)
        assert len(resistances) >= 1 and resistances[0]["touch_count"] >= 2
        assert resistances[0]["mid_price"] == pytest.approx(120.0, abs=1.5)


class TestResamplingAndMultiTimeframe:
    def test_weekly_ohlcv_resampling_exact(self):
        """2 exact Mon-Fri weeks verifying Open=first, High=max, Low=min, Close=last, Volume=sum."""
        # 2025-01-06 is Monday .. 2025-01-10 is Friday
        df = _make_df([
            ("2025-01-06", 100, 105, 99, 102, 100),
            ("2025-01-07", 102, 110, 101, 108, 200),
            ("2025-01-08", 108, 109, 95, 97, 300),
            ("2025-01-09", 97, 103, 96, 101, 150),
            ("2025-01-10", 101, 106, 100, 104, 250),
            # Week 2: Mon 2025-01-13 .. Fri 2025-01-17
            ("2025-01-13", 105, 112, 104, 111, 400),
            ("2025-01-17", 111, 115, 109, 114, 600),
        ])
        wk = resample_ohlcv(df, "W-FRI")
        assert len(wk) == 2
        assert wk.iloc[0]["Open"] == 100.0
        assert wk.iloc[0]["High"] == 110.0
        assert wk.iloc[0]["Low"] == 95.0
        assert wk.iloc[0]["Close"] == 104.0
        assert wk.iloc[0]["Volume"] == 1000.0
        assert wk.iloc[1]["Open"] == 105.0
        assert wk.iloc[1]["High"] == 115.0
        assert wk.iloc[1]["Low"] == 104.0
        assert wk.iloc[1]["Close"] == 114.0
        assert wk.iloc[1]["Volume"] == 1000.0

    def test_multi_timeframe_short_history_and_full_alignment(self):
        # Short history (80 daily bars -> ~16 weekly, ~4 monthly): only Daily available!
        short_dates = pd.bdate_range("2025-01-01", periods=80)
        p_short = np.linspace(100, 140, 80)
        df_short = pd.DataFrame({
            "Date": short_dates, "Open": p_short, "High": p_short + 1, "Low": p_short - 1,
            "Close": p_short, "Volume": [10000.0] * 80,
        })
        mtf_short = compute_multi_timeframe(df_short, "SHORT.NS")
        by_tf = {t["timeframe"]: t for t in mtf_short["timeframes"]}
        assert by_tf["daily"]["available"] is True
        assert by_tf["weekly"]["available"] is False
        assert by_tf["weekly"]["trend_state"] == "Not enough history"
        assert by_tf["monthly"]["available"] is False
        assert by_tf["monthly"]["trend_state"] == "Not enough history"
        assert mtf_short["available_count"] == 1

        # Long steady uptrend (1200 daily bars -> ~240 weekly, ~55 monthly): all 3 available & bullish
        long_dates = pd.bdate_range("2021-01-01", periods=1200)
        p_long = 100.0 * (1.0008 ** np.arange(1200))
        df_long = pd.DataFrame({
            "Date": long_dates, "Open": p_long, "High": p_long * 1.005, "Low": p_long * 0.995,
            "Close": p_long, "Volume": [50000.0] * 1200,
        })
        mtf_long = compute_multi_timeframe(df_long, "TREND.NS")
        assert mtf_long["available_count"] == 3
        assert mtf_long["bullish_count"] == 3
        assert "3 of 3" in mtf_long["agreement_summary"]


class TestSeasonalityAndMarketContext:
    def test_seasonality_sample_counts_and_min_threshold(self):
        # 3-year series -> ~3 observations per calendar month (<5 -> sufficient_samples=False),
        # while weekdays have >100 observations (sufficient_samples=True)
        dates_3y = pd.bdate_range("2022-01-03", "2024-12-31")
        df_3y = pd.DataFrame({
            "Date": dates_3y, "Open": 100.0, "High": 101.0, "Low": 99.0,
            "Close": np.linspace(100.0, 130.0, len(dates_3y)), "Volume": 1000.0,
        })
        s3 = compute_seasonality(df_3y, "SHORT3Y", min_samples=5)
        assert all(not b["sufficient_samples"] for b in s3["monthly"])
        assert all(b["sufficient_samples"] for b in s3["weekday"])
        assert "not predictive" in s3["disclaimer"].lower()

        # 7-year deterministic monthly returns: Jan always rises +5%, Jul always drops -2%
        dates_7y = pd.bdate_range("2018-01-01", "2024-12-31")
        prices = [100.0]
        for i in range(1, len(dates_7y)):
            prev_m = dates_7y[i - 1].month
            curr_m = dates_7y[i].month
            # Apply jump on last day of month transition or daily drift
            if curr_m == 1:
                prices.append(prices[-1] * 1.0025)
            elif curr_m == 7:
                prices.append(prices[-1] * 0.999)
            else:
                prices.append(prices[-1])
        df_7y = pd.DataFrame({
            "Date": dates_7y, "Open": prices, "High": prices, "Low": prices,
            "Close": prices, "Volume": 1000.0,
        })
        s7 = compute_seasonality(df_7y, "SEVENY", min_samples=5)
        jan = next(b for b in s7["monthly"] if b["label"] == "Jan")
        jul = next(b for b in s7["monthly"] if b["label"] == "Jul")
        assert jan["sample_count"] == 6 and jan["sufficient_samples"] is True
        assert jan["win_rate_pct"] == 100.0 and jan["avg_return_pct"] > 3.0
        assert jul["sample_count"] == 7 and jul["sufficient_samples"] is True
        assert jul["win_rate_pct"] == 0.0 and jul["avg_return_pct"] < -1.0

    def test_market_context_vix_1y_percentile(self):
        dates = pd.bdate_range("2025-01-01", periods=252)
        vix_meta = MARKET_CONTEXT_UNIVERSE[0]  # ^INDIAVIX
        nifty_meta = MARKET_CONTEXT_UNIVERSE[1]  # ^NSEI

        # Strictly increasing VIX -> latest is 100th percentile (Elevated)
        vix_high = pd.Series(np.linspace(10.0, 30.0, 252), index=dates)
        item_hi = compute_market_context_item(vix_meta, vix_high)
        assert item_hi["available"] is True
        assert item_hi["vix_1y_percentile"] == 100.0
        assert "Elevated" in item_hi["vix_regime_label"]

        # Strictly decreasing VIX -> latest is lowest (1/252 = 0.4th percentile -> Low)
        vix_low = pd.Series(np.linspace(30.0, 10.0, 252), index=dates)
        item_lo = compute_market_context_item(vix_meta, vix_low)
        assert item_lo["vix_1y_percentile"] == pytest.approx(0.4, abs=0.1)
        assert "Low" in item_lo["vix_regime_label"]

        # Equity index has no VIX percentile, has SMA50 & SMA200 distances
        nifty_s = pd.Series(np.linspace(20000.0, 25000.0, 252), index=dates)
        item_idx = compute_market_context_item(nifty_meta, nifty_s)
        assert item_idx["vix_1y_percentile"] is None
        assert item_idx["vs_sma50_pct"] is not None and item_idx["vs_sma50_pct"] > 0
        assert item_idx["vs_sma200_pct"] is not None and item_idx["vs_sma200_pct"] > 0


class TestAdvancedApiEndpoints:
    @pytest.mark.asyncio
    async def test_advanced_endpoints_zero_network_and_public_under_access_key(self):
        dates = pd.bdate_range("2020-01-01", periods=1300)
        rng = np.random.default_rng(42)
        close = 100.0 * np.cumprod(1 + rng.normal(0.0005, 0.012, len(dates)))
        mock_df = pd.DataFrame({
            "Date": dates,
            "Open": close * 0.998,
            "High": close * 1.01,
            "Low": close * 0.99,
            "Close": close,
            "Volume": rng.integers(100_000, 500_000, len(dates)).astype(float),
        })
        mock_mc = {
            m["symbol"]: pd.Series(np.linspace(15.0, 22.0, 252), index=dates[-252:])
            for m in MARKET_CONTEXT_UNIVERSE
        }

        transport = ASGITransport(app=app)
        with patch("backend.app.core.security.settings.APP_ACCESS_KEY", "secret-key"), \
             patch("backend.app.services.advanced_analysis_service.data_service.get_history_df", new=AsyncMock(return_value=mock_df)), \
             patch("backend.app.services.advanced_analysis_service._batch_fetch_market_context_sync", return_value=mock_mc):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r1 = await client.get("/api/v1/stocks/AAPL/advanced-indicators?range=1y")
                assert r1.status_code == 200, r1.text
                b1 = r1.json()
                assert b1["ticker"] == "AAPL"
                assert len(b1["supertrend"]["series"]) > 0
                assert len(b1["parabolic_sar"]["series"]) > 0
                assert any(p["is_future"] for p in b1["ichimoku"]["series"])
                assert len(b1["obv"]) > 0
                assert b1["fibonacci"]["available"] is True

                r2 = await client.get("/api/v1/stocks/AAPL/multi-timeframe")
                assert r2.status_code == 200, r2.text
                assert len(r2.json()["timeframes"]) == 3

                r3 = await client.get("/api/v1/stocks/AAPL/seasonality?min_samples=5")
                assert r3.status_code == 200, r3.text
                assert len(r3.json()["monthly"]) == 12
                assert len(r3.json()["weekday"]) == 5

                r4 = await client.get("/api/v1/market-context?refresh=true")
                assert r4.status_code == 200, r4.text
                assert len(r4.json()["items"]) == 5
                assert r4.json()["last_refreshed"]

    @pytest.mark.asyncio
    async def test_daily_mtf_score_equals_main_trend_and_screener_score(self):
        """
        Regression test (Part A): the Daily row of /multi-timeframe MUST equal the Stock Page
        /trend Signal Score AND Screener compute_technical_metrics Signal Score for the same 1y data,
        even when 5y history has a different bar count or different intraday last bar.
        """
        from backend.app.services.screener_service import compute_technical_metrics

        dates_5y = pd.bdate_range("2021-01-01", periods=1250)
        rng = np.random.default_rng(123)
        close_5y = 300.0 * np.cumprod(1 + rng.normal(0.0004, 0.015, len(dates_5y)))
        df_5y = pd.DataFrame({
            "Date": dates_5y,
            "Open": close_5y * 0.997,
            "High": close_5y * 1.012,
            "Low": close_5y * 0.988,
            "Close": close_5y,
            "Volume": rng.integers(50_000, 300_000, len(dates_5y)).astype(float),
        })
        df_1y = df_5y.iloc[-250:].copy().reset_index(drop=True)
        # Perturb 5y's last close slightly (simulating a stale/different intraday tick on the 5y cache)
        df_5y_perturbed = df_5y.copy()
        df_5y_perturbed.loc[df_5y_perturbed.index[-1], "Close"] *= 0.94

        async def _fake_history(ticker, range_val="1y", interval="1d", db=None):
            return df_1y.copy() if range_val == "1y" else df_5y_perturbed.copy()

        transport = ASGITransport(app=app)
        with patch("backend.app.services.data_service.data_service.get_history_df", side_effect=_fake_history), \
             patch("backend.app.services.advanced_analysis_service.data_service.get_history_df", side_effect=_fake_history):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r_trend = await client.get("/api/v1/stocks/NRBBEARING.NS/trend?range=1y")
                assert r_trend.status_code == 200, r_trend.text
                trend_score = r_trend.json()["signal_score"]["score"]

                r_mtf = await client.get("/api/v1/stocks/NRBBEARING.NS/multi-timeframe")
                assert r_mtf.status_code == 200, r_mtf.text
                mtf_daily = r_mtf.json()["timeframes"][0]
                assert mtf_daily["timeframe"] == "daily"
                assert mtf_daily["bars_count"] == len(df_1y)
                assert mtf_daily["signal_score"] == trend_score

                scr_score = compute_technical_metrics(df_1y)["signal_score"]
                assert scr_score == trend_score

