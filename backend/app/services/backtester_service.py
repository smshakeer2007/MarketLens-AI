"""
Phase 7 Backtester Service Orchestrator.

Delegates all simulation, walk-forward, sweep, Monte Carlo, and basket aggregation math
to pure zero-network functions in `backtest_engine.py`. Manages:
  - Cached price/benchmark retrieval via `data_service`
  - 15-minute in-memory cache for parameter sweep results
  - Single batched `yf.download` for multi-ticker baskets (hard cap: 50 tickers)
  - In-memory background job registry for async basket progress polling
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import pandas as pd
import yfinance as yf
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.db.models import WatchlistItem
from backend.app.schemas.backtest_v2 import (
    BasketBacktestRequest,
    BasketBacktestResponse,
    BasketDispersion,
    BasketEquityPoint,
    BasketSkippedItem,
    BasketTickerResult,
    MonteCarloRequest,
    SweepRequest,
    WalkForwardRequest,
)
from backend.app.services.backtest_engine import (
    BACKTEST_DISCLAIMER,
    INDIA_BROKERAGE_DELIVERY_RATE,
    INDIA_COSTS_AS_OF,
    INDIA_DP_CHARGES_SELL_FLAT,
    INDIA_GST_RATE,
    INDIA_NSE_EXCHANGE_FEE,
    INDIA_SEBI_TURNOVER_FEE,
    INDIA_STAMP_DUTY_BUY_RATE,
    INDIA_STT_BUY_RATE,
    INDIA_STT_SELL_RATE,
    MAX_BASKET_TICKERS,
    MAX_SWEEP_COMBINATIONS,
    BacktestConfig,
    aggregate_basket_results,
    calculate_rolling_scores,
    prepare_enriched_df,
    run_monte_carlo_sim,
    run_parameter_sweep_df,
    run_walk_forward_df,
    simulate_backtest_df,
)
from backend.app.services.data_service import data_service

logger = logging.getLogger(__name__)

_SWEEP_CACHE_TTL = 900.0  # 15 minutes
_UNIVERSES_DIR = Path(__file__).parent.parent / "data" / "universes"

_RANGE_TO_YF_PERIOD = {
    "6m": "6mo",
    "6mo": "6mo",
    "1y": "1y",
    "2y": "2y",
    "3y": "3y",
    "5y": "5y",
    "max": "max",
}

SURVIVORSHIP_BIAS_WARNING = (
    "SURVIVORSHIP BIAS WARNING: This basket uses TODAY'S index constituents. Companies that were "
    "removed, delisted, or underperformed in prior years are excluded from today's list, which "
    "systematically overstates historical basket returns."
)


def _batch_download_ohlcv_sync(tickers: List[str], period: str) -> Dict[str, pd.DataFrame]:
    """
    Downloads daily split- & dividend-adjusted OHLCV DataFrames for all tickers in ONE
    batched yfinance call (`auto_adjust=True`, `multi_level_index=True`).
    Isolates missing/broken tickers cleanly.
    """
    out: Dict[str, pd.DataFrame] = {}
    if not tickers:
        return out
    yf_period = _RANGE_TO_YF_PERIOD.get(period.lower(), "2y")
    try:
        raw = yf.download(
            tickers,
            period=yf_period,
            interval="1d",
            progress=False,
            auto_adjust=True,
            threads=True,
            group_by="ticker",
            multi_level_index=True,
        )
        if raw is None or raw.empty:
            return out

        if isinstance(raw.columns, pd.MultiIndex):
            lvl0 = set(raw.columns.get_level_values(0))
            lvl1 = set(raw.columns.get_level_values(1))
            for t in tickers:
                sub = None
                if t in lvl0:
                    sub = raw[t].copy()
                elif t in lvl1:
                    sub = raw.xs(t, axis=1, level=1).copy()
                if sub is None or sub.empty:
                    continue
                if not all(c in sub.columns for c in ("Open", "High", "Low", "Close")):
                    continue
                sub = sub.dropna(subset=["Open", "High", "Low", "Close"]).copy()
                if sub.empty:
                    continue
                if "Volume" not in sub.columns:
                    sub["Volume"] = 0.0
                sub = sub.reset_index()
                first_col = sub.columns[0]
                if first_col != "Date":
                    sub = sub.rename(columns={first_col: "Date"})
                sub["Date"] = pd.to_datetime(sub["Date"]).dt.tz_localize(None)
                out[t] = sub[["Date", "Open", "High", "Low", "Close", "Volume"]].sort_values("Date").reset_index(drop=True)
        else:
            # Single ticker flat frame
            if all(c in raw.columns for c in ("Open", "High", "Low", "Close")):
                sub = raw.dropna(subset=["Open", "High", "Low", "Close"]).copy()
                if not sub.empty:
                    if "Volume" not in sub.columns:
                        sub["Volume"] = 0.0
                    sub = sub.reset_index()
                    first_col = sub.columns[0]
                    if first_col != "Date":
                        sub = sub.rename(columns={first_col: "Date"})
                    sub["Date"] = pd.to_datetime(sub["Date"]).dt.tz_localize(None)
                    out[tickers[0]] = sub[["Date", "Open", "High", "Low", "Close", "Volume"]].sort_values("Date").reset_index(drop=True)
    except Exception as exc:
        logger.warning("Basket batch OHLCV download failed: %s", exc)
    return out


def _df_to_price_map(df: Optional[pd.DataFrame]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    if df is None or df.empty:
        return out
    for _, row in df.iterrows():
        d_str = row["Date"].strftime("%Y-%m-%d") if hasattr(row["Date"], "strftime") else str(row["Date"])[:10]
        out[d_str] = float(row["Close"])
    return out


def _load_universe_tickers(universe_id: str) -> List[str]:
    clean_id = universe_id.strip().lower()
    path = _UNIVERSES_DIR / f"{clean_id}.json"
    if not path.exists():
        raise ValueError(f"Unknown screener universe '{universe_id}'.")
    data = json.loads(path.read_text(encoding="utf-8"))
    tickers = data.get("tickers") or []
    return [str(t).strip().upper() for t in tickers if str(t).strip()]


class BacktesterService:
    """Async orchestration facade for Phase 7 backtester, walk-forward, sweep, Monte Carlo & basket."""

    def __init__(self) -> None:
        self._sweep_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self._basket_jobs: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def _calculate_rolling_scores(enriched_df: pd.DataFrame) -> pd.Series:
        """Backward-compatible wrapper around pure calculate_rolling_scores."""
        return calculate_rolling_scores(enriched_df)

    async def run_backtest(
        self,
        ticker: str,
        strategy: str = "signal_score",
        range_val: str = "2y",
        initial_capital: float = 10000.0,
        buy_threshold: float = 20.0,
        sell_threshold: float = -10.0,
        commission_pct: float = 0.001,
        cost_model: str = "standard",
        fill_rule: Literal["next_open", "same_close"] = "next_open",
        stop_loss_type: Literal["none", "pct", "atr"] = "none",
        stop_loss_value: Optional[float] = None,
        take_profit_type: Literal["none", "pct", "atr"] = "none",
        take_profit_value: Optional[float] = None,
        trailing_stop_type: Literal["none", "pct", "atr"] = "none",
        trailing_stop_value: Optional[float] = None,
        sizing_mode: Literal["all_in", "fixed_fraction", "atr_risk"] = "all_in",
        fixed_fraction_pct: float = 100.0,
        risk_per_trade_pct: float = 1.0,
        atr_risk_multiple: float = 2.0,
        whole_shares: bool = False,
    ) -> Dict[str, Any]:
        clean_ticker = ticker.strip().upper()
        df = await data_service.get_history_df(clean_ticker, range_val=range_val, interval="1d")
        if len(df) < 40:
            raise ValueError(f"Insufficient historical bars ({len(df)}) for backtesting ticker {clean_ticker}.")

        is_indian = clean_ticker.endswith(".NS") or clean_ticker.endswith(".BO")
        bench_symbol = "^NSEI" if is_indian else "SPY"
        bench_name = "NIFTY 50" if is_indian else "S&P 500 (SPY)"
        bench_df = None
        try:
            bench_df = await data_service.get_history_df(bench_symbol, range_val=range_val, interval="1d")
        except Exception:
            pass

        enriched = prepare_enriched_df(df)
        cfg = BacktestConfig(
            strategy=strategy,
            initial_capital=initial_capital,
            buy_threshold=buy_threshold,
            sell_threshold=sell_threshold,
            commission_pct=commission_pct,
            cost_model=cost_model,
            fill_rule=fill_rule,
            stop_loss_type=stop_loss_type,
            stop_loss_value=stop_loss_value,
            take_profit_type=take_profit_type,
            take_profit_value=take_profit_value,
            trailing_stop_type=trailing_stop_type,
            trailing_stop_value=trailing_stop_value,
            sizing_mode=sizing_mode,
            fixed_fraction_pct=fixed_fraction_pct,
            risk_per_trade_pct=risk_per_trade_pct,
            atr_risk_multiple=atr_risk_multiple,
            whole_shares=whole_shares,
        )
        rf_pct = settings.get_risk_free_rate(clean_ticker) * 100.0
        res = simulate_backtest_df(
            enriched,
            cfg,
            bench_price_map=_df_to_price_map(bench_df),
            bench_name=bench_name,
            risk_free_rate_pct=rf_pct,
            ticker=clean_ticker,
        )
        res["range"] = range_val
        return res

    async def run_walk_forward(self, req: WalkForwardRequest) -> Dict[str, Any]:
        clean_ticker = req.ticker.strip().upper()
        df = await data_service.get_history_df(clean_ticker, range_val=req.range, interval="1d")
        if len(df) < 60:
            raise ValueError(f"Insufficient historical bars ({len(df)}) for walk-forward validation on {clean_ticker}.")

        enriched = prepare_enriched_df(df)
        cfg = BacktestConfig(
            strategy=req.strategy,
            initial_capital=req.initial_capital,
            buy_threshold=req.buy_threshold,
            sell_threshold=req.sell_threshold,
            commission_pct=req.commission_pct,
            cost_model=req.cost_model,
            fill_rule=req.fill_rule,
            stop_loss_type=req.stop_loss_type,
            stop_loss_value=req.stop_loss_value,
            take_profit_type=req.take_profit_type,
            take_profit_value=req.take_profit_value,
            trailing_stop_type=req.trailing_stop_type,
            trailing_stop_value=req.trailing_stop_value,
            sizing_mode=req.sizing_mode,
            fixed_fraction_pct=req.fixed_fraction_pct,
            risk_per_trade_pct=req.risk_per_trade_pct,
            atr_risk_multiple=req.atr_risk_multiple,
            whole_shares=req.whole_shares,
        )
        rf_pct = settings.get_risk_free_rate(clean_ticker) * 100.0
        return run_walk_forward_df(
            enriched,
            cfg,
            mode=req.mode,
            in_sample_pct=req.in_sample_pct,
            train_bars=req.train_bars,
            test_bars=req.test_bars,
            optimize_metric=req.optimize_metric,
            buy_grid=req.buy_grid,
            sell_grid=req.sell_grid,
            risk_free_rate_pct=rf_pct,
            ticker=clean_ticker,
        )

    async def run_sweep(self, req: SweepRequest) -> Dict[str, Any]:
        t0 = time.perf_counter()
        clean_ticker = req.ticker.strip().upper()

        # Check server-side 150-combination cap BEFORE fetching or caching
        buys = sorted({float(b) for b in req.buy_thresholds})
        sells = sorted({float(s) for s in req.sell_thresholds})
        stops = list(req.stop_loss_pcts) if (req.stop_loss_pcts and len(req.stop_loss_pcts) > 0) else [None]
        valid_count = sum(1 for _ in stops for b in buys for s in sells if b > s)
        if valid_count == 0:
            raise ValueError("No valid combinations found (buy_threshold must exceed sell_threshold).")
        if valid_count > MAX_SWEEP_COMBINATIONS:
            raise ValueError(
                f"Parameter sweep is capped at {MAX_SWEEP_COMBINATIONS} combinations (requested {valid_count})."
            )

        key_payload = json.dumps(req.model_dump(), sort_keys=True)
        cache_key = hashlib.sha256(key_payload.encode("utf-8")).hexdigest()
        now = time.monotonic()
        cached_entry = self._sweep_cache.get(cache_key)
        if cached_entry and (now - cached_entry[0]) < _SWEEP_CACHE_TTL:
            out = dict(cached_entry[1])
            out["cached"] = True
            out["runtime_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            return out

        df = await data_service.get_history_df(clean_ticker, range_val=req.range, interval="1d")
        if len(df) < 50:
            raise ValueError(f"Insufficient historical bars ({len(df)}) for parameter sweep on {clean_ticker}.")

        enriched = prepare_enriched_df(df)
        cfg = BacktestConfig(
            strategy=req.strategy,
            initial_capital=req.initial_capital,
            buy_threshold=req.buy_threshold,
            sell_threshold=req.sell_threshold,
            commission_pct=req.commission_pct,
            cost_model=req.cost_model,
            fill_rule=req.fill_rule,
            stop_loss_type=req.stop_loss_type,
            stop_loss_value=req.stop_loss_value,
            take_profit_type=req.take_profit_type,
            take_profit_value=req.take_profit_value,
            trailing_stop_type=req.trailing_stop_type,
            trailing_stop_value=req.trailing_stop_value,
            sizing_mode=req.sizing_mode,
            fixed_fraction_pct=req.fixed_fraction_pct,
            risk_per_trade_pct=req.risk_per_trade_pct,
            atr_risk_multiple=req.atr_risk_multiple,
            whole_shares=req.whole_shares,
        )
        rf_pct = settings.get_risk_free_rate(clean_ticker) * 100.0
        result = run_parameter_sweep_df(
            enriched,
            cfg,
            buy_thresholds=req.buy_thresholds,
            sell_thresholds=req.sell_thresholds,
            stop_loss_pcts=req.stop_loss_pcts,
            metric=req.metric,
            in_sample_pct=req.in_sample_pct,
            risk_free_rate_pct=rf_pct,
            ticker=clean_ticker,
        )
        result["range"] = req.range
        result["cached"] = False
        result["runtime_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        self._sweep_cache[cache_key] = (time.monotonic(), dict(result))
        return result

    async def run_monte_carlo(self, req: MonteCarloRequest) -> Dict[str, Any]:
        clean_ticker = req.ticker.strip().upper()
        if req.trade_returns_pct is not None:
            returns_list = list(req.trade_returns_pct)
        else:
            bt = await self.run_backtest(
                ticker=clean_ticker,
                strategy=req.strategy,
                range_val=req.range,
                initial_capital=req.initial_capital,
                buy_threshold=req.buy_threshold,
                sell_threshold=req.sell_threshold,
                commission_pct=req.commission_pct,
                cost_model=req.cost_model,
                fill_rule=req.fill_rule,
                stop_loss_type=req.stop_loss_type,
                stop_loss_value=req.stop_loss_value,
                take_profit_type=req.take_profit_type,
                take_profit_value=req.take_profit_value,
                trailing_stop_type=req.trailing_stop_type,
                trailing_stop_value=req.trailing_stop_value,
                sizing_mode=req.sizing_mode,
                fixed_fraction_pct=req.fixed_fraction_pct,
                risk_per_trade_pct=req.risk_per_trade_pct,
                atr_risk_multiple=req.atr_risk_multiple,
                whole_shares=req.whole_shares,
            )
            returns_list = [t["return_pct"] for t in bt["trades"]]

        return run_monte_carlo_sim(
            trade_returns_pct=returns_list,
            initial_capital=req.initial_capital,
            n_runs=req.n_runs,
            seed=req.seed,
            min_trades=req.min_trades,
            ticker=clean_ticker,
        )

    # ── Basket Backtest (Single Batched Download, Cap 50, Progress Job) ──────

    async def _resolve_basket_tickers(
        self, req: BasketBacktestRequest, db: Optional[AsyncSession]
    ) -> Tuple[List[str], str]:
        survivorship_note = ""
        if req.source == "universe":
            if not req.universe_id:
                raise ValueError("universe_id is required when source='universe'.")
            raw_tickers = _load_universe_tickers(req.universe_id)
            survivorship_note = SURVIVORSHIP_BIAS_WARNING
        elif req.source == "watchlist":
            if db is None:
                raise ValueError("Database session unavailable to load watchlist.")
            res = await db.execute(select(WatchlistItem.ticker).order_by(WatchlistItem.added_at.desc()))
            raw_tickers = [str(r[0]).strip().upper() for r in res.all() if r[0]]
            if not raw_tickers:
                raise ValueError("Your watchlist is empty. Add tickers to the watchlist first.")
        else:
            raw_tickers = [str(t).strip().upper() for t in req.tickers if str(t).strip()]

        deduped = list(dict.fromkeys(raw_tickers))
        if not deduped:
            raise ValueError("At least 1 ticker is required for a basket backtest.")
        if len(deduped) > MAX_BASKET_TICKERS:
            if req.source == "universe":
                deduped = deduped[:MAX_BASKET_TICKERS]
            else:
                raise ValueError(
                    f"Basket backtest is capped at {MAX_BASKET_TICKERS} tickers (provided {len(deduped)})."
                )
        return deduped, survivorship_note

    async def _execute_basket_job(
        self,
        job_id: str,
        req: BasketBacktestRequest,
        tickers: List[str],
        survivorship_note: str,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        indian_count = sum(1 for t in tickers if t.endswith((".NS", ".BO")))
        is_indian_basket = indian_count >= (len(tickers) / 2.0)
        bench_symbol = "^NSEI" if is_indian_basket else "SPY"
        bench_name = "NIFTY 50" if is_indian_basket else "S&P 500 (SPY)"
        rf_pct = (settings.RISK_FREE_RATE_INDIA if is_indian_basket else settings.RISK_FREE_RATE_US) * 100.0

        download_list = list(tickers) + ([bench_symbol] if bench_symbol not in tickers else [])
        loop = asyncio.get_event_loop()
        ohlcv_map = await loop.run_in_executor(None, _batch_download_ohlcv_sync, download_list, req.range)
        bench_map = _df_to_price_map(ohlcv_map.get(bench_symbol))

        # First determine which tickers have sufficient history so equal-weight allocation splits across included tickers
        valid_frames: List[Tuple[str, pd.DataFrame]] = []
        skipped: List[Dict[str, str]] = []
        for t in tickers:
            tdf = ohlcv_map.get(t)
            if tdf is None or tdf.empty:
                skipped.append({"ticker": t, "reason": "No historical OHLCV data returned by provider"})
            elif len(tdf) < 45:
                skipped.append({"ticker": t, "reason": f"Only {len(tdf)} daily bars available (minimum 45 required)"})
            else:
                valid_frames.append((t, tdf))

        per_ticker_runs: List[Tuple[str, Dict[str, Any]]] = []
        alloc_cap = req.initial_capital / len(valid_frames) if valid_frames else req.initial_capital
        done_count = len(skipped)
        if job_id in self._basket_jobs:
            self._basket_jobs[job_id]["progress_done"] = done_count

        for t, tdf in valid_frames:
            try:
                enriched = prepare_enriched_df(tdf)
                cfg = BacktestConfig(
                    strategy=req.strategy,
                    initial_capital=alloc_cap,
                    buy_threshold=req.buy_threshold,
                    sell_threshold=req.sell_threshold,
                    commission_pct=req.commission_pct,
                    cost_model=req.cost_model,
                    fill_rule=req.fill_rule,
                    stop_loss_type=req.stop_loss_type,
                    stop_loss_value=req.stop_loss_value,
                    take_profit_type=req.take_profit_type,
                    take_profit_value=req.take_profit_value,
                    trailing_stop_type=req.trailing_stop_type,
                    trailing_stop_value=req.trailing_stop_value,
                    sizing_mode=req.sizing_mode,
                    fixed_fraction_pct=req.fixed_fraction_pct,
                    risk_per_trade_pct=req.risk_per_trade_pct,
                    atr_risk_multiple=req.atr_risk_multiple,
                    whole_shares=req.whole_shares,
                )
                t_rf = settings.get_risk_free_rate(t) * 100.0
                res = simulate_backtest_df(
                    enriched,
                    cfg,
                    bench_price_map=None,
                    bench_name=None,
                    risk_free_rate_pct=t_rf,
                    ticker=t,
                    apply_warmup=True,
                    compute_cost_impact=False,
                    include_monthly=False,
                )
                per_ticker_runs.append((t, res))
            except Exception as exc:
                skipped.append({"ticker": t, "reason": f"Simulation failed: {exc}"})
            done_count += 1
            if job_id in self._basket_jobs:
                self._basket_jobs[job_id]["progress_done"] = done_count
            await asyncio.sleep(0)  # Yield to event loop so status polling remains responsive

        # Re-scale equal-weight initial capital cleanly if any ticker failed mid-run
        effective_initial = alloc_cap * len(per_ticker_runs) if per_ticker_runs else req.initial_capital
        agg = aggregate_basket_results(
            per_ticker_runs,
            initial_capital=effective_initial,
            bench_price_map=bench_map,
            bench_name=bench_name,
            risk_free_rate_pct=rf_pct,
        )

        payload = {
            "job_id": job_id,
            "status": "completed",
            "progress_done": len(tickers),
            "progress_total": len(tickers),
            "runtime_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "source": req.source,
            "universe_id": req.universe_id,
            "fill_rule": req.fill_rule,
            "initial_capital": round(effective_initial, 2),
            "included_count": agg["included_count"],
            "skipped_count": len(skipped),
            "aggregate_final_equity": agg["aggregate_final_equity"],
            "aggregate_return_pct": agg["aggregate_return_pct"],
            "aggregate_cagr_pct": agg["aggregate_cagr_pct"],
            "aggregate_sharpe_ratio": agg["aggregate_sharpe_ratio"],
            "aggregate_max_drawdown_pct": agg["aggregate_max_drawdown_pct"],
            "buy_and_hold_return_pct": agg["buy_and_hold_return_pct"],
            "benchmark_name": agg["benchmark_name"],
            "benchmark_return_pct": agg["benchmark_return_pct"],
            "dispersion": agg["dispersion"],
            "per_ticker": agg["per_ticker"],
            "skipped_tickers": skipped,
            "equity_curve": agg["equity_curve"],
            "survivorship_bias_warning": survivorship_note,
            "error": None,
            "disclaimer": BACKTEST_DISCLAIMER,
        }
        self._basket_jobs[job_id] = payload
        return payload

    async def run_basket_backtest(
        self, req: BasketBacktestRequest, db: Optional[AsyncSession] = None
    ) -> Dict[str, Any]:
        tickers, survivorship_note = await self._resolve_basket_tickers(req, db)
        job_id = uuid.uuid4().hex[:12]

        initial_state = {
            "job_id": job_id,
            "status": "running",
            "progress_done": 0,
            "progress_total": len(tickers),
            "runtime_ms": 0.0,
            "source": req.source,
            "universe_id": req.universe_id,
            "fill_rule": req.fill_rule,
            "initial_capital": req.initial_capital,
            "included_count": 0,
            "skipped_count": 0,
            "survivorship_bias_warning": survivorship_note,
            "disclaimer": BACKTEST_DISCLAIMER,
        }
        self._basket_jobs[job_id] = initial_state

        if req.async_job:
            async def _bg() -> None:
                try:
                    await self._execute_basket_job(job_id, req, tickers, survivorship_note)
                except Exception as exc:
                    self._basket_jobs[job_id]["status"] = "failed"
                    self._basket_jobs[job_id]["error"] = str(exc)

            asyncio.create_task(_bg())
            return initial_state

        return await self._execute_basket_job(job_id, req, tickers, survivorship_note)

    def get_basket_job_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        return self._basket_jobs.get(job_id)


backtester_service = BacktesterService()
