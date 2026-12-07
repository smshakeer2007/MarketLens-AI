"""
Phase 2 backend tests: peer selection, sector return calc, relative strength,
comparison table assembly — all with mocked yfinance / data, no real network calls.
"""
import pytest
import math
from unittest.mock import patch, MagicMock
import pandas as pd
from datetime import date


# ── 1. Peer service ───────────────────────────────────────────────────────────

class TestPeerService:
    """Tests for the curated peer lookup logic."""

    def test_exact_industry_match(self):
        from backend.app.services.peer_service import get_peers
        peers = get_peers("NRBBEARING.NS", "Consumer Cyclical", "Auto Parts")
        # Should return bearings / auto-parts group, not include the querying ticker
        assert isinstance(peers, list)
        assert "NRBBEARING.NS" not in [p.upper() for p in peers]
        # Should be non-empty for this well-known industry
        assert len(peers) > 0

    def test_sector_fallback_when_no_industry_match(self):
        from backend.app.services.peer_service import get_peers
        peers = get_peers("FAKE.NS", "Technology", "Some Unknown Sub-Industry")
        # Falls back to Technology sector list
        assert isinstance(peers, list)
        # Fallback should contain at least one known ticker
        assert len(peers) > 0

    def test_no_match_returns_empty(self):
        from backend.app.services.peer_service import get_peers
        peers = get_peers("XYZ.NS", None, None)
        assert peers == []

    def test_requesting_ticker_excluded(self):
        from backend.app.services.peer_service import get_peers
        # Even if the ticker appears in the map, it should be stripped
        peers = get_peers("HDFCBANK.NS", "Financial Services", "Banks—Regional")
        assert "HDFCBANK.NS" not in peers

    def test_max_peers_cap(self):
        from backend.app.services.peer_service import get_peers
        peers = get_peers("TCS.NS", "Technology", "Information Technology Services", max_peers=3)
        assert len(peers) <= 3

    def test_indian_ticker_uses_indian_key(self):
        from backend.app.services.peer_service import get_peers
        peers_indian = get_peers("TCS.NS", "Technology", "Information Technology Services")
        peers_us = get_peers("IBM", "Technology", "Information Technology Services")
        # Both should return results and Indian ticker gets Indian peers
        assert isinstance(peers_indian, list)
        assert isinstance(peers_us, list)
        assert all(p.endswith(".NS") for p in peers_indian)

    def test_aapl_gets_large_cap_us_tech_peers(self):
        from backend.app.services.peer_service import get_peers
        peers = get_peers("AAPL", "Technology", "Consumer Electronics")
        assert "MSFT" in peers
        assert "GOOGL" in peers
        assert "SSNLF" not in peers

    def test_all_peer_map_tickers_well_formed(self):
        """Every ticker in peer_map.json must be well-formed, deduplicated, and non-OTC."""
        import json
        import re
        from pathlib import Path
        p = Path(__file__).parent.parent / "app" / "data" / "peer_map.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        ticker_re = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,14}(\.(NS|BO))?$")

        def _check_list(group_name: str, tickers: list):
            assert len(tickers) > 0, f"Empty peer list in {group_name}"
            seen = set()
            for t in tickers:
                assert isinstance(t, str) and t == t.strip(), f"Whitespace in ticker {t!r} ({group_name})"
                assert " " not in t, f"Space in ticker {t!r} ({group_name})"
                assert ticker_re.match(t), f"Malformed ticker {t!r} in {group_name}"
                # Guard against 5-letter US OTC foreign ordinary tickers ending in F/Y (e.g. SSNLF)
                if "." not in t:
                    assert not (len(t) == 5 and t[-1] in ("F", "Y")), f"OTC ticker {t!r} in {group_name}"
                assert t not in seen, f"Duplicate ticker {t!r} in {group_name}"
                seen.add(t)

        for key, val in data.items():
            if key.startswith("_fallback"):
                for sec, lst in val.items():
                    _check_list(f"{key}.{sec}", lst)
            elif not key.startswith("_") and isinstance(val, dict):
                _check_list(key, val.get("peers", []))


# ── 2. Sector return calculation ──────────────────────────────────────────────

class TestSectorReturnCalc:
    """Tests the percentage-return formula without real network calls."""

    def test_pct_return_formula(self):
        """((last - first) / first) * 100 — basic sanity check."""
        first, last = 100.0, 112.5
        expected = (last - first) / first * 100
        assert abs(expected - 12.5) < 1e-9

    def test_zero_first_close_returns_none(self):
        from backend.app.services.sector_service import _safe_pct_return
        # Patch yf.download to return a df with first close = 0
        mock_df = pd.DataFrame({"Close": [0.0, 10.0, 12.0]})
        with patch("backend.app.services.sector_service.yf.download", return_value=mock_df):
            result = _safe_pct_return("FAKE", "1mo")
        assert result is None

    def test_too_few_bars_returns_none(self):
        from backend.app.services.sector_service import _safe_pct_return
        mock_df = pd.DataFrame({"Close": [100.0]})  # Only 1 bar
        with patch("backend.app.services.sector_service.yf.download", return_value=mock_df):
            result = _safe_pct_return("FAKE", "1mo")
        assert result is None

    def test_normal_return_computed_correctly(self):
        from backend.app.services.sector_service import _safe_pct_return
        mock_df = pd.DataFrame({"Close": [200.0, 210.0, 220.0, 230.0]})
        with patch("backend.app.services.sector_service.yf.download", return_value=mock_df):
            result = _safe_pct_return("XLK", "1mo")
        assert result is not None
        expected = (230.0 - 200.0) / 200.0 * 100
        assert abs(result - expected) < 0.01

    def test_fetch_error_returns_none(self):
        from backend.app.services.sector_service import _safe_pct_return
        with patch("backend.app.services.sector_service.yf.download", side_effect=Exception("network")):
            result = _safe_pct_return("XLK", "1mo")
        assert result is None

    def test_heatmap_row_structure(self):
        from backend.app.services.sector_service import _fetch_sector_row
        entry = {"ticker": "XLK", "label": "Technology (XLK)", "sector": "Technology"}
        with patch("backend.app.services.sector_service._safe_pct_return", return_value=5.2):
            row = _fetch_sector_row(entry)
        assert row["ticker"] == "XLK"
        assert row["label"] == "Technology (XLK)"
        assert row["returns"]["1M"] == 5.2
        assert row["returns"]["3M"] == 5.2
        assert row["has_data"] is True

    def test_heatmap_row_no_data(self):
        from backend.app.services.sector_service import _fetch_sector_row
        entry = {"ticker": "^FAKE", "label": "Fake", "sector": "X"}
        with patch("backend.app.services.sector_service._safe_pct_return", return_value=None):
            row = _fetch_sector_row(entry)
        assert row["has_data"] is False
        assert all(v is None for v in row["returns"].values())


# ── 3. Relative strength ──────────────────────────────────────────────────────

class TestRelativeStrength:
    """Tests the RS series construction and summary generation."""

    def _make_series(self, values, start="2024-01-01"):
        dates = pd.date_range(start=start, periods=len(values), freq="B")
        return pd.Series(values, index=dates)

    def test_rs_series_rebased_to_100_at_start(self):
        from backend.app.services.rs_service import _build_rs_series
        stock = self._make_series([100, 110, 120])
        bench = self._make_series([200, 210, 220])
        points, latest = _build_rs_series(stock, bench)
        # First point should be 100 (rebased)
        assert abs(points[0]["rs"] - 100.0) < 0.01

    def test_outperforming_stock_rs_above_100(self):
        from backend.app.services.rs_service import _build_rs_series
        stock = self._make_series([100, 115, 130])   # +30 %
        bench = self._make_series([100, 102, 105])   # +5 %
        points, latest = _build_rs_series(stock, bench)
        assert latest > 100.0

    def test_underperforming_stock_rs_below_100(self):
        from backend.app.services.rs_service import _build_rs_series
        stock = self._make_series([100, 95, 90])    # -10 %
        bench = self._make_series([100, 102, 105])  # +5 %
        points, latest = _build_rs_series(stock, bench)
        assert latest < 100.0

    def test_insufficient_data_returns_empty(self):
        from backend.app.services.rs_service import _build_rs_series
        stock = self._make_series([100])
        bench = self._make_series([200])
        points, latest = _build_rs_series(stock, bench)
        assert points == []
        assert latest == 100.0

    def test_zero_base_returns_empty(self):
        from backend.app.services.rs_service import _build_rs_series
        stock = self._make_series([0, 10, 20])
        bench = self._make_series([100, 102, 105])
        points, latest = _build_rs_series(stock, bench)
        assert points == []

    def test_grounded_summary_outperforming(self):
        from backend.app.services.rs_service import _grounded_summary
        pts = [{"date": "2024-01-01", "rs": 100.0}, {"date": "2024-04-01", "rs": 112.5}]
        summary = _grounded_summary(pts, "TCS.NS", "^NSEI")
        assert "outperforming" in summary
        assert "^NSEI" in summary
        assert "TCS.NS" in summary

    def test_grounded_summary_underperforming(self):
        from backend.app.services.rs_service import _grounded_summary
        pts = [{"date": "2024-01-01", "rs": 100.0}, {"date": "2024-04-01", "rs": 93.0}]
        summary = _grounded_summary(pts, "INFOSYS", "SPY")
        assert "underperforming" in summary

    def test_grounded_summary_in_line(self):
        from backend.app.services.rs_service import _grounded_summary
        pts = [{"date": "2024-01-01", "rs": 100.0}, {"date": "2024-04-01", "rs": 101.0}]
        summary = _grounded_summary(pts, "AAPL", "SPY")
        assert "in line with" in summary

    def test_grounded_summary_no_data(self):
        from backend.app.services.rs_service import _grounded_summary
        summary = _grounded_summary([], "X", "Y")
        assert "Insufficient" in summary

    def test_benchmark_selection_indian(self):
        from backend.app.services.rs_service import _get_benchmark
        assert _get_benchmark("NRBBEARING.NS") == "^NSEI"
        assert _get_benchmark("HDFCBANK.NS") == "^NSEI"
        assert _get_benchmark("RELIANCE.BO") == "^NSEI"

    def test_benchmark_selection_us(self):
        from backend.app.services.rs_service import _get_benchmark
        assert _get_benchmark("AAPL") == "SPY"
        assert _get_benchmark("NVDA") == "SPY"


# ── 4. Comparison table assembly ──────────────────────────────────────────────

class TestFundamentalsCompareAssembly:
    """Tests the comparison row builder with mocked data, no real network calls."""

    def _mock_raw(self, ticker: str, sector: str = "Technology", is_financial: bool = False, missing: bool = False):
        if missing:
            return {"info": {}, "financials": {}, "balance_sheet": {}, "cashflow": {}}
        return {
            "info": {
                "longName": f"{ticker} Corp",
                "sector": sector,
                "industry": "Banks—Regional" if is_financial else "Semiconductors",
                "trailingPE": None if is_financial else 25.3,
                "forwardPE": None if is_financial else 20.1,
                "priceToBook": 2.5,
                "enterpriseToEbitda": None if is_financial else 15.0,
                "returnOnEquity": 0.142,   # 14.2%
                "profitMargins": 0.182,
                "grossMargins": None if is_financial else 0.52,
                "revenueGrowth": 0.12,
                "earningsGrowth": 0.09,
                "debtToEquity": None if is_financial else 32.5,
                "currentRatio": 1.8,
            },
            "financials": {},
            "balance_sheet": {},
            "cashflow": {},
        }

    @pytest.mark.asyncio
    async def test_normal_ticker_row_built(self):
        from backend.app.services.compare_fundamentals_service import _fetch_one_row
        mock_raw = self._mock_raw("NVDA")
        with patch("backend.app.services.compare_fundamentals_service.data_service.get_financial_statements",
                   return_value=mock_raw):
            with patch("backend.app.services.fundamental_service.FundamentalService.calculate_piotroski_f_score") as mock_p:
                mock_p.return_value = MagicMock(score=7, is_applicable=True)
                row = await _fetch_one_row("NVDA")
        assert row.ticker == "NVDA"
        assert row.trailing_pe.value == pytest.approx(25.3, 0.01)
        assert row.roe.value == pytest.approx(14.2, 0.1)
        assert row.is_financial_sector is False

    @pytest.mark.asyncio
    async def test_financial_sector_marks_na(self):
        from backend.app.services.compare_fundamentals_service import _fetch_one_row
        mock_raw = self._mock_raw("HDFCBANK.NS", sector="Financial Services", is_financial=True)
        with patch("backend.app.services.compare_fundamentals_service.data_service.get_financial_statements",
                   return_value=mock_raw):
            with patch("backend.app.services.fundamental_service.FundamentalService.calculate_piotroski_f_score") as mock_p:
                mock_p.return_value = MagicMock(score=None, is_applicable=False)
                row = await _fetch_one_row("HDFCBANK.NS")
        assert row.is_financial_sector is True
        assert row.ev_ebitda.status == "not_applicable"
        assert row.de_ratio.status == "not_applicable"
        assert row.gross_margin.status == "not_applicable"
        assert row.piotroski_score.status == "not_applicable"

    @pytest.mark.asyncio
    async def test_missing_fields_shown_as_na(self):
        from backend.app.services.compare_fundamentals_service import _fetch_one_row
        mock_raw = self._mock_raw("FAKE", missing=True)
        with patch("backend.app.services.compare_fundamentals_service.data_service.get_financial_statements",
                   return_value=mock_raw):
            with patch("backend.app.services.fundamental_service.FundamentalService.calculate_piotroski_f_score",
                       side_effect=Exception("no data")):
                row = await _fetch_one_row("FAKE")
        assert row.trailing_pe.value is None
        assert row.trailing_pe.display == "N/A"
        assert row.piotroski_score.status == "unavailable"

    @pytest.mark.asyncio
    async def test_network_failure_returns_skeleton_row(self):
        from backend.app.services.compare_fundamentals_service import _fetch_one_row
        with patch("backend.app.services.compare_fundamentals_service.data_service.get_financial_statements",
                   side_effect=Exception("timeout")):
            row = await _fetch_one_row("BROKEN.NS")
        assert row.ticker == "BROKEN.NS"
        # All cells default to empty / N/A
        assert row.trailing_pe.value is None
