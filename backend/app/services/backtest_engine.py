"""
Phase 7 Pure Quantitative Backtesting Engine (Zero Network Calls).

Covers:
  0. Execution realism: explicit `fill_rule` ('next_open' default vs 'same_close' legacy),
     adjusted price documentation (yfinance auto_adjust=True), zero look-ahead.
  1. Risk exits: stop-loss (% / ATR), take-profit (% / ATR), trailing stop (% / ATR),
     honest gap-through-stop fills at bar Open, conservative same-bar stop-first rule.
  2. Position sizing: all_in, fixed_fraction, atr_risk (volatility-targeted),
     whole-share rounding, min 1 share, strict no-leverage cap (<= 100% cash).
  3. Cost models: Standard flat commission & India realistic delivery statutory levies
     applied consistently to every fill, plus gross-vs-net cost impact.
  4. Walk-forward & Out-of-Sample split (70/30 chronological or rolling train/test folds)
     with strict zero test-window leakage and degradation diagnostics.
  5. Parameter sweep heatmap (server-side hard cap 150 combos) reusing precomputed
     rolling Signal Scores, neighbourhood stability, and IS-vs-OOS overfitting warning.
  6. Monte Carlo trade-return bootstrap (1000 runs, fixed seed option, min-trades guard).
  7. Extended reporting: underwater drawdown, Year x Month returns table, expectancy,
     streaks, exposure %, and <10 trades statistical warning.
  8. Multi-ticker equal-weight basket aggregation & dispersion.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from backend.app.services.indicator_service import IndicatorService

# ── Indian Realistic Delivery Charges (Nov 2024 statutory schedule) ──────────
INDIA_COSTS_AS_OF = "2024-11"
INDIA_BROKERAGE_DELIVERY_RATE: float = 0.0
INDIA_STT_BUY_RATE: float = 0.001
INDIA_STT_SELL_RATE: float = 0.001
INDIA_STAMP_DUTY_BUY_RATE: float = 0.00015
INDIA_NSE_EXCHANGE_FEE: float = 0.0000297
INDIA_SEBI_TURNOVER_FEE: float = 0.000001
INDIA_GST_RATE: float = 0.18
INDIA_DP_CHARGES_SELL_FLAT: float = 15.34

MAX_SWEEP_COMBINATIONS = 150
MAX_BASKET_TICKERS = 50
MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

BACKTEST_DISCLAIMER = (
    "HISTORICAL SIMULATION ONLY — NOT A PREDICTION AND NOT FINANCIAL ADVICE. "
    "Backtests evaluate past market data under simplified execution assumptions (daily OHLCV bars, "
    "no order-book slippage beyond the selected cost model). Past simulated performance does not "
    "predict or guarantee future results."
)

PRICE_ADJUSTMENT_NOTE = (
    "Uses split- and dividend-adjusted daily OHLCV prices (yfinance auto_adjust=True) so corporate "
    "actions do not create artificial price gaps or false stop-outs."
)


@dataclass
class BacktestConfig:
    strategy: str = "signal_score"
    initial_capital: float = 10000.0
    buy_threshold: float = 20.0
    sell_threshold: float = -10.0
    commission_pct: float = 0.001
    cost_model: str = "standard"  # 'standard' | 'india_realistic'
    fill_rule: Literal["next_open", "same_close"] = "next_open"
    stop_loss_type: Literal["none", "pct", "atr"] = "none"
    stop_loss_value: Optional[float] = None
    take_profit_type: Literal["none", "pct", "atr"] = "none"
    take_profit_value: Optional[float] = None
    trailing_stop_type: Literal["none", "pct", "atr"] = "none"
    trailing_stop_value: Optional[float] = None
    sizing_mode: Literal["all_in", "fixed_fraction", "atr_risk"] = "all_in"
    fixed_fraction_pct: float = 100.0
    risk_per_trade_pct: float = 1.0
    atr_risk_multiple: float = 2.0
    whole_shares: bool = False


# ── Rolling Signal Score (Strictly Causal, Zero Look-Ahead) ───────────────────

def calculate_rolling_scores(enriched_df: pd.DataFrame) -> pd.Series:
    """
    Computes rolling Signal Score (-100 to +100) across all historical bars
    without lookahead bias. Preserves exact pre-Phase-7 logic for reproducibility.
    """
    n = len(enriched_df)
    scores = np.zeros(n, dtype=float)

    close = enriched_df["Close"].values
    open_arr = enriched_df["Open"].values
    high_arr = enriched_df["High"].values
    low_arr = enriched_df["Low"].values

    sma20 = enriched_df["SMA_20"].values if "SMA_20" in enriched_df else close
    sma50 = enriched_df["SMA_50"].values if "SMA_50" in enriched_df else close
    sma200 = enriched_df["SMA_200"].values if "SMA_200" in enriched_df else close

    rsi = enriched_df["RSI_14"].values if "RSI_14" in enriched_df else np.full(n, 50.0)
    macd = enriched_df["MACD"].values if "MACD" in enriched_df else np.zeros(n)
    macd_signal = enriched_df["MACD_Signal"].values if "MACD_Signal" in enriched_df else np.zeros(n)
    macd_hist = enriched_df["MACD_Hist"].values if "MACD_Hist" in enriched_df else np.zeros(n)

    adx = enriched_df["ADX"].values if "ADX" in enriched_df else np.full(n, 20.0)
    slope = enriched_df["Linear_Slope_Pct"].values if "Linear_Slope_Pct" in enriched_df else np.zeros(n)
    bb_b = enriched_df["BB_Percent_B"].values if "BB_Percent_B" in enriched_df else np.full(n, 0.5)

    for i in range(n):
        score = 0.0

        # 1. Moving Averages (±25)
        if not np.isnan(sma20[i]):
            score += 7.0 if close[i] > sma20[i] else -7.0
        if not np.isnan(sma50[i]):
            score += 8.0 if close[i] > sma50[i] else -8.0
        if not np.isnan(sma200[i]):
            score += 10.0 if close[i] > sma200[i] else -10.0
        elif not np.isnan(sma50[i]):
            score += 10.0 if close[i] > sma50[i] else -10.0

        # 2. RSI (±20)
        cur_rsi = rsi[i]
        if not np.isnan(cur_rsi):
            if cur_rsi >= 70:
                score -= 10.0
            elif cur_rsi <= 30:
                score += 10.0
            elif 50 <= cur_rsi < 70:
                score += 15.0 + ((cur_rsi - 50.0) / 20.0) * 5.0
            else:
                score += -15.0 + ((cur_rsi - 30.0) / 20.0) * 5.0

        # 3. MACD (±20)
        if not np.isnan(macd[i]) and not np.isnan(macd_signal[i]):
            score += 12.0 if macd[i] > macd_signal[i] else -12.0
        if not np.isnan(macd_hist[i]):
            score += 8.0 if macd_hist[i] > 0 else -8.0

        # 4. Trend Strength & Direction (±15)
        cur_slope = slope[i] if not np.isnan(slope[i]) else 0.0
        score += 7.5 if cur_slope > 0 else -7.5
        cur_adx = adx[i] if not np.isnan(adx[i]) else 20.0
        if cur_adx >= 25:
            score += 7.5 if cur_slope > 0 else -7.5

        # 5. Bollinger Bands (±10)
        cur_b = bb_b[i] if not np.isnan(bb_b[i]) else 0.5
        if cur_b < 0.1:
            score += 10.0
        elif cur_b > 0.9:
            score -= 10.0
        elif cur_b >= 0.5:
            score += 5.0
        else:
            score -= 5.0

        # 6. Basic Candlestick pattern proxy (±10)
        if i >= 1:
            o1, c1, h1, l1 = open_arr[i], close[i], high_arr[i], low_arr[i]
            rng = h1 - l1
            body = abs(c1 - o1)
            if rng > 0:
                if (min(o1, c1) - l1) >= 2.0 * body and (h1 - max(o1, c1)) <= 0.2 * body and body > 0:
                    score += 10.0
                elif close[i - 1] < open_arr[i - 1] and c1 > o1 and c1 >= open_arr[i - 1]:
                    score += 10.0
                elif close[i - 1] > open_arr[i - 1] and c1 < o1 and c1 <= open_arr[i - 1]:
                    score -= 10.0

        scores[i] = max(-100.0, min(100.0, score))

    return pd.Series(scores, index=enriched_df.index)


def prepare_enriched_df(df: pd.DataFrame) -> pd.DataFrame:
    """Computes technical indicators and rolling Signal Scores ONCE for reuse across simulations/sweeps."""
    enriched = IndicatorService.compute_all_indicators(df)
    enriched["Signal_Score"] = calculate_rolling_scores(enriched)
    return enriched


# ── Cost Model Helpers ────────────────────────────────────────────────────────

def _india_buy_cost_fraction() -> float:
    fees_gst_base = INDIA_BROKERAGE_DELIVERY_RATE + INDIA_NSE_EXCHANGE_FEE + INDIA_SEBI_TURNOVER_FEE
    return (
        INDIA_BROKERAGE_DELIVERY_RATE
        + INDIA_NSE_EXCHANGE_FEE
        + INDIA_SEBI_TURNOVER_FEE
        + (fees_gst_base * INDIA_GST_RATE)
        + INDIA_STT_BUY_RATE
        + INDIA_STAMP_DUTY_BUY_RATE
    )


def _india_sell_variable_fraction() -> float:
    fees_gst_base = INDIA_BROKERAGE_DELIVERY_RATE + INDIA_NSE_EXCHANGE_FEE + INDIA_SEBI_TURNOVER_FEE
    return fees_gst_base * (1.0 + INDIA_GST_RATE) + INDIA_STT_SELL_RATE


def calc_buy_for_budget(
    budget_cash: float,
    price: float,
    cost_model: str,
    commission_pct: float,
    whole_shares: bool,
) -> Tuple[float, float, float]:
    """
    Given available `budget_cash` and fill `price`, computes:
      (shares, buy_costs, total_cash_spent)
    Guarantees total_cash_spent <= budget_cash (zero leverage).
    When `whole_shares=True`, floors to integer shares (returns 0 if < 1 affordable).
    """
    if budget_cash <= 0 or price <= 0:
        return 0.0, 0.0, 0.0

    if cost_model == "india_realistic":
        frac = _india_buy_cost_fraction()
        max_turnover = budget_cash / (1.0 + frac)
        if whole_shares:
            shares = float(math.floor(max_turnover / price))
            if shares < 1.0:
                return 0.0, 0.0, 0.0
            turnover = shares * price
            costs = turnover * frac
            spent = turnover + costs
            # Guard floating-point rounding against exceeding cash
            if spent > budget_cash + 1e-9:
                shares -= 1.0
                if shares < 1.0:
                    return 0.0, 0.0, 0.0
                turnover = shares * price
                costs = turnover * frac
                spent = turnover + costs
            return shares, costs, spent
        else:
            shares = max_turnover / price
            costs = budget_cash - max_turnover
            return shares, costs, budget_cash
    else:
        if whole_shares:
            # For standard commission: turnover * (1 + commission_pct) <= budget_cash
            max_turnover = budget_cash / (1.0 + commission_pct) if commission_pct > 0 else budget_cash
            shares = float(math.floor(max_turnover / price))
            if shares < 1.0:
                return 0.0, 0.0, 0.0
            turnover = shares * price
            costs = turnover * commission_pct
            spent = turnover + costs
            if spent > budget_cash + 1e-9:
                shares -= 1.0
                if shares < 1.0:
                    return 0.0, 0.0, 0.0
                turnover = shares * price
                costs = turnover * commission_pct
                spent = turnover + costs
            return shares, costs, spent
        else:
            # Exact legacy all-in fractional formula
            turnover = budget_cash * (1.0 - commission_pct)
            shares = turnover / price
            costs = budget_cash * commission_pct
            return shares, costs, budget_cash


def calc_buy_for_shares(
    target_shares: float,
    available_cash: float,
    price: float,
    cost_model: str,
    commission_pct: float,
) -> Tuple[float, float, float]:
    """
    Buys up to `floor(target_shares)` whole shares without ever exceeding `available_cash` (no leverage).
    Returns (shares, buy_costs, total_cash_spent). Returns (0, 0, 0) if < 1 share.
    """
    if target_shares < 1.0 or available_cash <= 0 or price <= 0:
        return 0.0, 0.0, 0.0
    max_shares, _, _ = calc_buy_for_budget(
        available_cash, price, cost_model, commission_pct, whole_shares=True
    )
    shares = float(min(math.floor(target_shares), int(max_shares)))
    if shares < 1.0:
        return 0.0, 0.0, 0.0
    turnover = shares * price
    frac = _india_buy_cost_fraction() if cost_model == "india_realistic" else commission_pct
    costs = turnover * frac
    spent = turnover + costs
    if spent > available_cash + 1e-9:
        shares -= 1.0
        if shares < 1.0:
            return 0.0, 0.0, 0.0
        turnover = shares * price
        costs = turnover * frac
        spent = turnover + costs
    return shares, costs, spent


def calc_sell_proceeds(
    num_shares: float,
    price: float,
    cost_model: str,
    commission_pct: float,
) -> Tuple[float, float]:
    """Computes (net_cash_proceeds, sell_costs) for selling `num_shares` at `price`."""
    gross_turnover = num_shares * price
    if cost_model == "india_realistic":
        var_costs = gross_turnover * _india_sell_variable_fraction()
        dp = INDIA_DP_CHARGES_SELL_FLAT
        costs = var_costs + dp
        return max(0.0, gross_turnover - costs), costs
    else:
        costs = gross_turnover * commission_pct
        return max(0.0, gross_turnover - costs), costs


# ── Monthly Returns Table Helper ──────────────────────────────────────────────

def compute_monthly_returns(equity_curve: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Aggregates daily strategy equity curve into a Year x Month (Jan..Dec) + YTD % return grid.
    Each month's return is computed from the prior month's ending equity (or starting equity for
    the first month) to that month's ending equity.
    """
    if not equity_curve:
        return []

    dates = pd.to_datetime([pt["date"] for pt in equity_curve])
    eq = pd.Series([float(pt["strategy_equity"]) for pt in equity_curve], index=dates)
    eq = eq[~eq.index.duplicated(keep="last")].sort_index()
    if eq.empty:
        return []

    monthly_end = eq.resample("ME").last().dropna()
    if monthly_end.empty:
        return []

    # Compute return for each calendar month using prior month-end (or initial day's equity for first month)
    start_eq = float(eq.iloc[0])
    by_year: Dict[int, Dict[str, Optional[float]]] = {}
    year_start_eq: Dict[int, float] = {}
    year_end_eq: Dict[int, float] = {}

    prev_val = start_eq
    for ts, val in monthly_end.items():
        yr = int(ts.year)
        mo_name = MONTH_ABBR[int(ts.month) - 1]
        if yr not in by_year:
            by_year[yr] = {m: None for m in MONTH_ABBR}
            year_start_eq[yr] = prev_val
        ret_pct = ((float(val) / prev_val) - 1.0) * 100.0 if prev_val > 0 else 0.0
        by_year[yr][mo_name] = round(ret_pct, 2)
        year_end_eq[yr] = float(val)
        prev_val = float(val)

    rows: List[Dict[str, Any]] = []
    for yr in sorted(by_year.keys()):
        y_start = year_start_eq[yr]
        y_end = year_end_eq[yr]
        ytd = round(((y_end / y_start) - 1.0) * 100.0, 2) if y_start > 0 else None
        rows.append({"year": yr, "months": by_year[yr], "ytd_pct": ytd})
    return rows


# ── Core Simulation Engine ────────────────────────────────────────────────────

def _compute_distance(
    kind: str,
    value: Optional[float],
    ref_price: float,
    ref_atr: float,
) -> Optional[float]:
    if kind == "none" or value is None or value <= 0:
        return None
    if kind == "pct":
        return ref_price * (value / 100.0)
    if kind == "atr":
        if ref_atr > 0 and math.isfinite(ref_atr):
            return value * ref_atr
        return None
    return None


def simulate_backtest_df(
    enriched_df: pd.DataFrame,
    config: BacktestConfig,
    bench_price_map: Optional[Dict[str, float]] = None,
    bench_name: Optional[str] = None,
    risk_free_rate_pct: float = 4.5,
    ticker: str = "",
    apply_warmup: bool = True,
    compute_cost_impact: bool = True,
    include_monthly: bool = True,
) -> Dict[str, Any]:
    """
    Executes a single-ticker backtest purely on a pre-enriched DataFrame.
    Guarantees:
      - fill_rule='next_open' (default): day T close signal fills at day T+1 open (zero look-ahead).
      - fill_rule='same_close' with all risk exits='none', sizing_mode='all_in', whole_shares=False:
        reproduces the pre-Phase-7 backtester exactly.
      - Gap handling: if Open gaps through active stop, fills at Open (gap_filled=True).
      - Same-bar conflict: if both stop and target touch in same bar, stop wins first (conservative).
    """
    if "Signal_Score" not in enriched_df.columns:
        enriched_df = prepare_enriched_df(enriched_df)

    if apply_warmup:
        warmup = min(35, len(enriched_df) // 4)
        sim_df = enriched_df.iloc[warmup:].copy().reset_index(drop=True)
    else:
        sim_df = enriched_df.copy().reset_index(drop=True)

    if len(sim_df) < 2:
        raise ValueError(f"Insufficient bars ({len(sim_df)}) in simulation window.")

    eff_cost_model = "india_realistic" if config.cost_model == "india_realistic" else "standard"
    enforce_whole = bool(config.whole_shares or config.sizing_mode in ("fixed_fraction", "atr_risk"))

    dates = [
        d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10]
        for d in sim_df["Date"]
    ]
    opens = sim_df["Open"].values.astype(float)
    highs = sim_df["High"].values.astype(float)
    lows = sim_df["Low"].values.astype(float)
    closes = sim_df["Close"].values.astype(float)
    scores = sim_df["Signal_Score"].values.astype(float)
    atrs = sim_df["ATR_14"].values.astype(float) if "ATR_14" in sim_df.columns else np.zeros(len(sim_df))
    sma20 = sim_df["SMA_20"].values.astype(float) if "SMA_20" in sim_df.columns else closes
    sma50 = sim_df["SMA_50"].values.astype(float) if "SMA_50" in sim_df.columns else closes

    # Buy & Hold baseline
    bh_entry_price = opens[0] if config.fill_rule == "next_open" else closes[0]
    if config.fill_rule == "same_close":
        bh_shares, _, _ = calc_buy_for_budget(
            config.initial_capital, closes[0], eff_cost_model, config.commission_pct, whole_shares=False
        )
    else:
        bh_shares, _, _ = calc_buy_for_budget(
            config.initial_capital, bh_entry_price, eff_cost_model, config.commission_pct, whole_shares=False
        )

    # Benchmark alignment
    bench_map = bench_price_map or {}
    first_bench_price = bench_map.get(dates[0])
    if not first_bench_price and bench_map:
        first_bench_price = next(iter(bench_map.values()), None)
    last_known_bench_price = first_bench_price

    # Simulation state
    cash = float(config.initial_capital)
    shares = 0.0
    in_trade = False
    entry_price = 0.0
    entry_date = ""
    entry_signal_date = ""
    entry_idx = 0
    trade_entry_cost = 0.0
    total_commissions_paid = 0.0
    fixed_stop_price: Optional[float] = None
    target_price: Optional[float] = None
    trailing_stop_price: Optional[float] = None
    trailing_dist: Optional[float] = None
    highest_high = 0.0
    pending_action: Optional[Literal["buy", "sell"]] = None
    pending_signal_date: str = ""
    pending_atr: float = 0.0

    trades: List[Dict[str, Any]] = []
    equity_curve: List[Dict[str, Any]] = []
    bars_in_position = 0

    def _enter_position(bar_idx: int, fill_px: float, sig_date: str, atr_ref: float) -> None:
        nonlocal cash, shares, in_trade, entry_price, entry_date, entry_signal_date
        nonlocal entry_idx, trade_entry_cost, total_commissions_paid
        nonlocal fixed_stop_price, target_price, trailing_stop_price, trailing_dist, highest_high

        if fill_px <= 0 or cash <= 0:
            return

        # Position sizing (strictly <= 100% cash, no leverage!)
        if config.sizing_mode == "all_in":
            num_sh, b_cost, spent = calc_buy_for_budget(
                cash, fill_px, eff_cost_model, config.commission_pct, whole_shares=enforce_whole
            )
        elif config.sizing_mode == "fixed_fraction":
            frac = min(100.0, max(1.0, config.fixed_fraction_pct)) / 100.0
            budget = cash * frac
            num_sh, b_cost, spent = calc_buy_for_budget(
                budget, fill_px, eff_cost_model, config.commission_pct, whole_shares=True
            )
        else:  # atr_risk (volatility-targeted)
            risk_dollars = cash * (config.risk_per_trade_pct / 100.0)
            stop_dist = _compute_distance(config.stop_loss_type, config.stop_loss_value, fill_px, atr_ref)
            if stop_dist is None or stop_dist <= 0:
                stop_dist = config.atr_risk_multiple * atr_ref if (atr_ref > 0 and math.isfinite(atr_ref)) else (fill_px * 0.05)
            target_sh = math.floor(risk_dollars / stop_dist) if stop_dist > 0 else 0
            num_sh, b_cost, spent = calc_buy_for_shares(
                float(target_sh), cash, fill_px, eff_cost_model, config.commission_pct
            )

        if num_sh <= 0 or spent <= 0:
            return

        shares = num_sh
        trade_entry_cost = b_cost
        total_commissions_paid += b_cost
        cash = max(0.0, cash - spent)
        in_trade = True
        entry_price = fill_px
        entry_date = dates[bar_idx]
        entry_signal_date = sig_date
        entry_idx = bar_idx
        highest_high = fill_px

        sl_dist = _compute_distance(config.stop_loss_type, config.stop_loss_value, fill_px, atr_ref)
        fixed_stop_price = round(fill_px - sl_dist, 4) if sl_dist is not None else None

        tp_dist = _compute_distance(config.take_profit_type, config.take_profit_value, fill_px, atr_ref)
        target_price = round(fill_px + tp_dist, 4) if tp_dist is not None else None

        tr_dist = _compute_distance(config.trailing_stop_type, config.trailing_stop_value, fill_px, atr_ref)
        trailing_dist = tr_dist
        trailing_stop_price = round(fill_px - tr_dist, 4) if tr_dist is not None else None

    def _exit_position(bar_idx: int, fill_px: float, reason: str, gap_filled: bool = False) -> None:
        nonlocal cash, shares, in_trade, total_commissions_paid
        nonlocal fixed_stop_price, target_price, trailing_stop_price, trailing_dist

        proceeds, s_cost = calc_sell_proceeds(shares, fill_px, eff_cost_model, config.commission_pct)
        total_commissions_paid += s_cost
        trade_comm = trade_entry_cost + s_cost
        cost_basis = shares * entry_price
        pnl = proceeds - cost_basis - trade_entry_cost if config.fill_rule == "next_open" else (proceeds - cost_basis)
        # Note: in legacy same_close mode, entry cost was deducted before buying shares so
        # proceeds - (shares * entry_price) already equals net cash delta minus entry cost?
        # Wait: let's verify exact legacy formula!
        # Legacy: cash_before = C; shares = C*(1-comm)/entry_price -> cost_basis = C*(1-comm).
        # Legacy pnl = proceeds - cost_basis; ret_pct = pnl / (cost_basis + trade_entry_cost) * 100.
        # For next_open with whole shares: total spent = cost_basis + trade_entry_cost.
        # Net P&L on trade = proceeds - (cost_basis + trade_entry_cost) = proceeds - spent!
        if config.fill_rule == "same_close" and not enforce_whole:
            pnl = proceeds - cost_basis
        else:
            pnl = proceeds - (cost_basis + trade_entry_cost)

        denom = cost_basis + trade_entry_cost
        ret_pct = (pnl / denom) * 100.0 if denom > 0 else 0.0
        eff_stop_out = None
        if fixed_stop_price is not None and trailing_stop_price is not None:
            eff_stop_out = round(max(fixed_stop_price, trailing_stop_price), 2)
        elif fixed_stop_price is not None:
            eff_stop_out = round(fixed_stop_price, 2)
        elif trailing_stop_price is not None:
            eff_stop_out = round(trailing_stop_price, 2)

        trades.append({
            "trade_num": len(trades) + 1,
            "signal_date": entry_signal_date or entry_date,
            "entry_date": entry_date,
            "exit_date": dates[bar_idx],
            "entry_price": round(entry_price, 2),
            "exit_price": round(fill_px, 2),
            "shares": round(shares, 4),
            "pnl": round(pnl, 2),
            "return_pct": round(ret_pct, 2),
            "holding_days": bar_idx - entry_idx,
            "exit_reason": reason,
            "commission_paid": round(trade_comm, 2),
            "stop_price": eff_stop_out,
            "target_price": round(target_price, 2) if target_price is not None else None,
            "gap_filled": gap_filled,
        })

        cash += proceeds
        shares = 0.0
        in_trade = False
        fixed_stop_price = None
        target_price = None
        trailing_stop_price = None
        trailing_dist = None

    def _eval_signals(bar_idx: int) -> Tuple[bool, bool]:
        if config.strategy == "sma_cross":
            s20 = sma20[bar_idx] if not np.isnan(sma20[bar_idx]) else closes[bar_idx]
            s50 = sma50[bar_idx] if not np.isnan(sma50[bar_idx]) else closes[bar_idx]
            return bool(s20 > s50), bool(s20 < s50)
        return bool(scores[bar_idx] >= config.buy_threshold), bool(scores[bar_idx] <= config.sell_threshold)

    def _check_intraday_risk_exits(bar_idx: int) -> bool:
        """Checks stop-loss, trailing stop, and take-profit on bar `bar_idx`. Returns True if exited."""
        nonlocal highest_high, trailing_stop_price
        if not in_trade:
            return False

        op = opens[bar_idx]
        hi = highs[bar_idx]
        lo = lows[bar_idx]

        # Determine active stop (higher of fixed stop and trailing stop)
        eff_stop: Optional[float] = None
        stop_label = "Stop-Loss"
        if fixed_stop_price is not None and trailing_stop_price is not None:
            if trailing_stop_price >= fixed_stop_price:
                eff_stop = trailing_stop_price
                stop_label = "Trailing Stop"
            else:
                eff_stop = fixed_stop_price
                stop_label = "Stop-Loss"
        elif trailing_stop_price is not None:
            eff_stop = trailing_stop_price
            stop_label = "Trailing Stop"
        elif fixed_stop_price is not None:
            eff_stop = fixed_stop_price
            stop_label = "Stop-Loss"

        # 1. Honest gap handling at the Open: if open gaps through stop, fill at Open (worse!)
        if eff_stop is not None and op <= eff_stop:
            _exit_position(bar_idx, op, stop_label, gap_filled=True)
            return True

        # Gap through take-profit at Open (only if not stopped at open)
        if target_price is not None and op >= target_price:
            _exit_position(bar_idx, op, "Take-Profit", gap_filled=True)
            return True

        # 2. Intraday bar touches — CONSERVATIVE STOP-FIRST RULE if both touch in the same bar
        stop_hit = eff_stop is not None and lo <= eff_stop
        target_hit = target_price is not None and hi >= target_price

        if stop_hit:
            # Even if target_hit is also True on this bar, stop is assumed hit first (conservative)
            _exit_position(bar_idx, eff_stop, stop_label, gap_filled=False)
            return True

        if target_hit and target_price is not None:
            _exit_position(bar_idx, target_price, "Take-Profit", gap_filled=False)
            return True

        # 3. Ratchet trailing stop upward AFTER bar checks (zero intra-bar look-ahead!)
        if trailing_dist is not None and trailing_stop_price is not None:
            if hi > highest_high:
                highest_high = hi
                if config.trailing_stop_type == "pct" and config.trailing_stop_value:
                    new_trail = highest_high * (1.0 - config.trailing_stop_value / 100.0)
                else:
                    new_trail = highest_high - trailing_dist
                if new_trail > trailing_stop_price:
                    trailing_stop_price = round(new_trail, 4)

        return False

    n_bars = len(sim_df)
    has_risk_exits = (
        config.stop_loss_type != "none"
        or config.take_profit_type != "none"
        or config.trailing_stop_type != "none"
    )

    for i in range(n_bars):
        date_str = dates[i]
        close_px = closes[i]
        score = scores[i]
        is_last_day = (i == n_bars - 1)

        if config.fill_rule == "next_open":
            # Step 1: Execute any pending signal from day i-1 close at day i OPEN
            if pending_action == "buy" and not in_trade and not is_last_day:
                _enter_position(i, opens[i], pending_signal_date, pending_atr)
            elif pending_action == "sell" and in_trade:
                _exit_position(i, opens[i], "Signal Exit", gap_filled=False)
            pending_action = None

            # Step 2: Check intraday stop-loss / trailing stop / take-profit on bar i
            exited_intraday = False
            if in_trade and has_risk_exits:
                exited_intraday = _check_intraday_risk_exits(i)

            # Step 3: End-of-data liquidation on final bar, OR queue next-day signal from day i CLOSE
            if is_last_day and in_trade:
                _exit_position(i, close_px, "End of Data", gap_filled=False)
            elif not is_last_day and not exited_intraday:
                buy_cond, sell_cond = _eval_signals(i)
                if not in_trade and buy_cond:
                    pending_action = "buy"
                    pending_signal_date = date_str
                    pending_atr = float(atrs[i]) if not np.isnan(atrs[i]) else 0.0
                elif in_trade and sell_cond:
                    pending_action = "sell"
                    pending_signal_date = date_str
        else:
            # Legacy same_close execution mode (reproduces pre-Phase-7 backtester exactly!)
            if in_trade and has_risk_exits:
                _check_intraday_risk_exits(i)

            buy_cond, sell_cond = _eval_signals(i)
            if not in_trade:
                if buy_cond and not is_last_day:
                    cur_atr = float(atrs[i]) if not np.isnan(atrs[i]) else 0.0
                    _enter_position(i, close_px, date_str, cur_atr)
            else:
                if sell_cond or is_last_day:
                    reason = "Signal Exit" if sell_cond else "End of Backtest"
                    _exit_position(i, close_px, reason, gap_filled=False)

        if in_trade:
            bars_in_position += 1

        # Daily mark-to-market valuation
        curr_strat_val = cash + (shares * close_px)
        curr_bh_val = bh_shares * close_px

        curr_bench_px = bench_map.get(date_str, last_known_bench_price)
        if curr_bench_px is not None:
            last_known_bench_price = curr_bench_px
        bench_eq = (
            round(config.initial_capital * (curr_bench_px / first_bench_price), 2)
            if (first_bench_price and curr_bench_px)
            else None
        )

        equity_curve.append({
            "date": date_str,
            "strategy_equity": round(curr_strat_val, 2),
            "buy_and_hold_equity": round(curr_bh_val, 2),
            "benchmark_equity": bench_eq,
            "drawdown_pct": 0.0,
            "buy_and_hold_drawdown_pct": 0.0,
            "close": round(close_px, 2),
            "signal_score": round(score, 1),
            "in_position": in_trade,
        })

    # Compute drawdown series & summary metrics
    strat_eq_arr = np.array([pt["strategy_equity"] for pt in equity_curve], dtype=float)
    bh_eq_arr = np.array([pt["buy_and_hold_equity"] for pt in equity_curve], dtype=float)

    strat_cummax = np.maximum.accumulate(strat_eq_arr)
    strat_dd_arr = np.where(strat_cummax > 0, ((strat_eq_arr - strat_cummax) / strat_cummax) * 100.0, 0.0)
    bh_cummax = np.maximum.accumulate(bh_eq_arr)
    bh_dd_arr = np.where(bh_cummax > 0, ((bh_eq_arr - bh_cummax) / bh_cummax) * 100.0, 0.0)

    for idx in range(len(equity_curve)):
        equity_curve[idx]["drawdown_pct"] = round(float(strat_dd_arr[idx]), 2)
        equity_curve[idx]["buy_and_hold_drawdown_pct"] = round(float(bh_dd_arr[idx]), 2)

    final_strat_eq = float(strat_eq_arr[-1])
    final_bh_eq = float(bh_eq_arr[-1])
    strat_return = ((final_strat_eq / config.initial_capital) - 1.0) * 100.0
    bh_return = ((final_bh_eq / config.initial_capital) - 1.0) * 100.0

    years = max(len(equity_curve) / 252.0, 0.1)
    strat_cagr = (((final_strat_eq / config.initial_capital) ** (1.0 / years)) - 1.0) * 100.0 if final_strat_eq > 0 else -100.0
    bh_cagr = (((final_bh_eq / config.initial_capital) ** (1.0 / years)) - 1.0) * 100.0 if final_bh_eq > 0 else -100.0

    strat_max_dd = float(np.min(strat_dd_arr))
    bh_max_dd = float(np.min(bh_dd_arr))

    strat_rets = pd.Series(strat_eq_arr).pct_change().dropna()
    strat_ann_vol = float(strat_rets.std() * np.sqrt(252) * 100.0) if len(strat_rets) > 1 else 0.0
    bh_rets = pd.Series(bh_eq_arr).pct_change().dropna()
    bh_ann_vol = float(bh_rets.std() * np.sqrt(252) * 100.0) if len(bh_rets) > 1 else 0.0

    strat_sharpe = round((strat_cagr - risk_free_rate_pct) / strat_ann_vol, 2) if strat_ann_vol > 1e-9 else 0.0
    bh_sharpe = round((bh_cagr - risk_free_rate_pct) / bh_ann_vol, 2) if bh_ann_vol > 1e-9 else 0.0

    # Benchmark summary
    bench_eq_vals = [pt["benchmark_equity"] for pt in equity_curve if pt["benchmark_equity"] is not None]
    bench_return_pct = None
    bench_cagr_pct = None
    bench_sharpe_ratio = None
    bench_max_dd = None
    if len(bench_eq_vals) == len(equity_curve) and len(bench_eq_vals) > 0:
        final_bench = bench_eq_vals[-1]
        bench_return_pct = round(((final_bench / config.initial_capital) - 1.0) * 100.0, 2)
        bench_cagr_pct = round((((final_bench / config.initial_capital) ** (1.0 / years)) - 1.0) * 100.0, 2) if final_bench > 0 else -100.0
        b_np = np.array(bench_eq_vals, dtype=float)
        b_cm = np.maximum.accumulate(b_np)
        bench_max_dd = round(float(np.min((b_np - b_cm) / b_cm) * 100.0), 2)
        b_r = pd.Series(b_np).pct_change().dropna()
        b_vol = float(b_r.std() * np.sqrt(252) * 100.0) if len(b_r) > 1 else 0.0
        bench_sharpe_ratio = round((bench_cagr_pct - risk_free_rate_pct) / b_vol, 2) if b_vol > 1e-9 else 0.0

    # Trade statistics
    total_trades = len(trades)
    winners = [t for t in trades if t["pnl"] > 0]
    losers = [t for t in trades if t["pnl"] <= 0]
    winning_trades = len(winners)
    losing_trades = len(losers)
    win_rate = round((winning_trades / total_trades * 100.0), 2) if total_trades > 0 else 0.0

    gross_profit = sum(t["pnl"] for t in winners)
    gross_loss = abs(sum(t["pnl"] for t in losers if t["pnl"] < 0))
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_profit > 0 else 1.0)
    avg_trade_return = round(sum(t["return_pct"] for t in trades) / total_trades, 2) if total_trades > 0 else 0.0

    avg_win_pct = round(sum(t["return_pct"] for t in winners) / len(winners), 2) if winners else None
    avg_loss_pct = round(sum(t["return_pct"] for t in losers) / len(losers), 2) if losers else None
    expectancy_pct: Optional[float] = None
    if total_trades > 0:
        wr_dec = winning_trades / total_trades
        aw = avg_win_pct if avg_win_pct is not None else 0.0
        al = avg_loss_pct if avg_loss_pct is not None else 0.0
        expectancy_pct = round(wr_dec * aw + (1.0 - wr_dec) * al, 2)

    longest_losing_streak = 0
    cur_streak = 0
    for t in trades:
        if t["pnl"] <= 0:
            cur_streak += 1
            if cur_streak > longest_losing_streak:
                longest_losing_streak = cur_streak
        else:
            cur_streak = 0

    avg_holding_days = round(sum(t["holding_days"] for t in trades) / total_trades, 1) if total_trades > 0 else 0.0
    exposure_pct = round((bars_in_position / len(equity_curve)) * 100.0, 2) if equity_curve else 0.0

    # Gross-vs-net cost impact (exact zero-cost baseline run)
    gross_return_pct = round(strat_return, 2)
    cost_impact_pct = 0.0
    if compute_cost_impact and (config.commission_pct > 0 or eff_cost_model == "india_realistic"):
        zero_cfg = BacktestConfig(
            strategy=config.strategy,
            initial_capital=config.initial_capital,
            buy_threshold=config.buy_threshold,
            sell_threshold=config.sell_threshold,
            commission_pct=0.0,
            cost_model="standard",
            fill_rule=config.fill_rule,
            stop_loss_type=config.stop_loss_type,
            stop_loss_value=config.stop_loss_value,
            take_profit_type=config.take_profit_type,
            take_profit_value=config.take_profit_value,
            trailing_stop_type=config.trailing_stop_type,
            trailing_stop_value=config.trailing_stop_value,
            sizing_mode=config.sizing_mode,
            fixed_fraction_pct=config.fixed_fraction_pct,
            risk_per_trade_pct=config.risk_per_trade_pct,
            atr_risk_multiple=config.atr_risk_multiple,
            whole_shares=config.whole_shares,
        )
        zero_res = simulate_backtest_df(
            enriched_df,
            zero_cfg,
            bench_price_map=None,
            bench_name=None,
            risk_free_rate_pct=risk_free_rate_pct,
            ticker=ticker,
            apply_warmup=apply_warmup,
            compute_cost_impact=False,
            include_monthly=False,
        )
        gross_return_pct = zero_res["summary"]["strategy_return_pct"]
        cost_impact_pct = round(strat_return - gross_return_pct, 2)

    min_trades_warning = (
        f"Only {total_trades} trade(s) executed (< 10): results are statistically weak."
        if total_trades < 10
        else ""
    )

    same_bar_note = (
        "Execution realism: signals on day T close execute on day T+1 open. "
        if config.fill_rule == "next_open"
        else "Legacy mode: fills at signal day T close (optimistic compared to live daily execution). "
    )
    if has_risk_exits:
        same_bar_note += (
            "Gap handling: if a bar opens beyond a stop, the exit fills at the bar Open (worse than the stop). "
            "If both stop and take-profit touch in the same daily bar, the stop is assumed hit first (conservative)."
        )

    summary = {
        "initial_capital": round(config.initial_capital, 2),
        "final_strategy_value": round(final_strat_eq, 2),
        "final_buy_and_hold_value": round(final_bh_eq, 2),
        "strategy_return_pct": round(strat_return, 2),
        "buy_and_hold_return_pct": round(bh_return, 2),
        "strategy_cagr_pct": round(strat_cagr, 2),
        "buy_and_hold_cagr_pct": round(bh_cagr, 2),
        "strategy_max_drawdown_pct": round(strat_max_dd, 2),
        "buy_and_hold_max_drawdown_pct": round(bh_max_dd, 2),
        "strategy_sharpe_ratio": strat_sharpe,
        "buy_and_hold_sharpe_ratio": bh_sharpe,
        "strategy_annualized_volatility_pct": round(strat_ann_vol, 2),
        "benchmark_name": bench_name,
        "benchmark_return_pct": bench_return_pct,
        "benchmark_cagr_pct": bench_cagr_pct,
        "benchmark_sharpe_ratio": bench_sharpe_ratio,
        "benchmark_max_drawdown_pct": bench_max_dd,
        "risk_free_rate_used": round(risk_free_rate_pct, 2),
        "cost_model_used": eff_cost_model,
        "total_commissions_paid": round(total_commissions_paid, 2),
        "gross_strategy_return_pct": round(gross_return_pct, 2),
        "cost_impact_pct": round(cost_impact_pct, 2),
        "total_trades": total_trades,
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "win_rate_pct": win_rate,
        "profit_factor": profit_factor,
        "avg_trade_return_pct": avg_trade_return,
        "fill_rule": config.fill_rule,
        "price_adjustment_note": PRICE_ADJUSTMENT_NOTE,
        "sizing_mode": config.sizing_mode,
        "avg_win_pct": avg_win_pct,
        "avg_loss_pct": avg_loss_pct,
        "expectancy_pct": expectancy_pct,
        "longest_losing_streak": longest_losing_streak,
        "avg_holding_days": avg_holding_days,
        "exposure_pct": exposure_pct,
        "min_trades_warning": min_trades_warning,
        "same_bar_assumption_note": same_bar_note.strip(),
    }

    return {
        "ticker": ticker,
        "strategy": config.strategy,
        "summary": summary,
        "equity_curve": equity_curve,
        "trades": trades,
        "monthly_returns": compute_monthly_returns(equity_curve) if include_monthly else [],
        "disclaimer": BACKTEST_DISCLAIMER,
    }


# ── Metric Extractor Helper ───────────────────────────────────────────────────

def _extract_metric(summary: Dict[str, Any], metric: str) -> float:
    mapping = {
        "sharpe": "strategy_sharpe_ratio",
        "cagr": "strategy_cagr_pct",
        "return": "strategy_return_pct",
        "max_drawdown": "strategy_max_drawdown_pct",
        "profit_factor": "profit_factor",
        "win_rate": "win_rate_pct",
    }
    return float(summary.get(mapping.get(metric, "strategy_sharpe_ratio"), 0.0))


def _window_metrics_from_res(res: Dict[str, Any]) -> Dict[str, Any]:
    eq = res["equity_curve"]
    s = res["summary"]
    return {
        "start_date": eq[0]["date"],
        "end_date": eq[-1]["date"],
        "bars": len(eq),
        "total_return_pct": s["strategy_return_pct"],
        "cagr_pct": s["strategy_cagr_pct"],
        "sharpe_ratio": s["strategy_sharpe_ratio"],
        "max_drawdown_pct": s["strategy_max_drawdown_pct"],
        "win_rate_pct": s["win_rate_pct"],
        "total_trades": s["total_trades"],
        "buy_and_hold_return_pct": s["buy_and_hold_return_pct"],
    }


# ── 4. Walk-Forward & Out-of-Sample Split ─────────────────────────────────────

def _optimize_thresholds_on_slice(
    train_df: pd.DataFrame,
    base_config: BacktestConfig,
    buy_grid: Sequence[float],
    sell_grid: Sequence[float],
    metric: str,
    risk_free_rate_pct: float,
    ticker: str,
) -> Tuple[float, float, Dict[str, Any]]:
    """Selects best (buy_threshold, sell_threshold) strictly on `train_df` ONLY."""
    best_score = -1e18
    best_pair = (base_config.buy_threshold, base_config.sell_threshold)
    best_res: Optional[Dict[str, Any]] = None

    for b in buy_grid:
        for s in sell_grid:
            if b <= s:
                continue
            cfg = BacktestConfig(**{**base_config.__dict__, "buy_threshold": float(b), "sell_threshold": float(s)})
            res = simulate_backtest_df(
                train_df,
                cfg,
                risk_free_rate_pct=risk_free_rate_pct,
                ticker=ticker,
                apply_warmup=False,
                compute_cost_impact=False,
                include_monthly=False,
            )
            val = _extract_metric(res["summary"], metric)
            # Prefer parameter sets that actually executed at least 1 trade
            rank_val = val if res["summary"]["total_trades"] > 0 else val - 1000.0
            if rank_val > best_score:
                best_score = rank_val
                best_pair = (float(b), float(s))
                best_res = res

    if best_res is None:
        best_res = simulate_backtest_df(
            train_df,
            base_config,
            risk_free_rate_pct=risk_free_rate_pct,
            ticker=ticker,
            apply_warmup=False,
            compute_cost_impact=False,
            include_monthly=False,
        )
    return best_pair[0], best_pair[1], best_res


def _degradation_label(sharpe_deg: float, cagr_deg: float) -> str:
    if sharpe_deg >= -0.25 and cagr_deg >= -5.0:
        return "Stable / Consistent Out-of-Sample"
    if sharpe_deg >= -0.75 and cagr_deg >= -15.0:
        return "Moderate Out-of-Sample Degradation"
    return "Substantial Degradation (High Overfitting Risk)"


def run_walk_forward_df(
    enriched_df: pd.DataFrame,
    base_config: BacktestConfig,
    mode: Literal["split", "rolling"] = "split",
    in_sample_pct: float = 70.0,
    train_bars: int = 504,
    test_bars: int = 126,
    optimize_metric: str = "sharpe",
    buy_grid: Sequence[float] = (10.0, 20.0, 30.0, 40.0),
    sell_grid: Sequence[float] = (-30.0, -20.0, -10.0, 0.0),
    risk_free_rate_pct: float = 4.5,
    ticker: str = "",
) -> Dict[str, Any]:
    """
    Chronological IS/OOS split OR rolling walk-forward validation.
    Parameters are NEVER selected using any test-window bars.
    """
    if "Signal_Score" not in enriched_df.columns:
        enriched_df = prepare_enriched_df(enriched_df)

    warmup = min(35, len(enriched_df) // 4)
    work_df = enriched_df.iloc[warmup:].copy().reset_index(drop=True)
    n = len(work_df)

    leakage_note = (
        "Strict chronological validation: entry/exit thresholds are selected ONLY on each training/in-sample "
        "window and applied unchanged to the subsequent out-of-sample test window. Parameters must NEVER "
        "be tuned using the test window."
    )

    if mode == "split":
        if n < 40:
            raise ValueError(f"Insufficient bars ({n}) after warm-up for IS/OOS split (need >= 40).")
        split_idx = int(round(n * (in_sample_pct / 100.0)))
        split_idx = max(20, min(n - 20, split_idx))

        train_df = work_df.iloc[:split_idx].copy().reset_index(drop=True)
        test_df = work_df.iloc[split_idx:].copy().reset_index(drop=True)

        best_b, best_s, is_res = _optimize_thresholds_on_slice(
            train_df, base_config, buy_grid, sell_grid, optimize_metric, risk_free_rate_pct, ticker
        )
        oos_cfg = BacktestConfig(**{**base_config.__dict__, "buy_threshold": best_b, "sell_threshold": best_s})
        oos_res = simulate_backtest_df(
            test_df,
            oos_cfg,
            risk_free_rate_pct=risk_free_rate_pct,
            ticker=ticker,
            apply_warmup=False,
            compute_cost_impact=False,
            include_monthly=False,
        )

        is_m = _window_metrics_from_res(is_res)
        oos_m = _window_metrics_from_res(oos_res)
        sharpe_deg = round(oos_m["sharpe_ratio"] - is_m["sharpe_ratio"], 2)
        cagr_deg = round(oos_m["cagr_pct"] - is_m["cagr_pct"], 2)

        # Stitch continuous visual equity curve (scaling OOS to chain off IS final equity)
        curve: List[Dict[str, Any]] = [
            {
                "date": pt["date"],
                "strategy_equity": pt["strategy_equity"],
                "buy_and_hold_equity": pt["buy_and_hold_equity"],
                "phase": "in_sample",
            }
            for pt in is_res["equity_curve"]
        ]
        is_end_strat = is_res["equity_curve"][-1]["strategy_equity"]
        is_end_bh = is_res["equity_curve"][-1]["buy_and_hold_equity"]
        for pt in oos_res["equity_curve"]:
            curve.append({
                "date": pt["date"],
                "strategy_equity": round(is_end_strat * (pt["strategy_equity"] / base_config.initial_capital), 2),
                "buy_and_hold_equity": round(is_end_bh * (pt["buy_and_hold_equity"] / base_config.initial_capital), 2),
                "phase": "out_of_sample",
            })

        fold = {
            "fold_num": 1,
            "train_start": is_m["start_date"],
            "train_end": is_m["end_date"],
            "test_start": oos_m["start_date"],
            "test_end": oos_m["end_date"],
            "chosen_buy_threshold": best_b,
            "chosen_sell_threshold": best_s,
            "in_sample": is_m,
            "out_of_sample": oos_m,
        }

        return {
            "ticker": ticker,
            "mode": "split",
            "optimize_metric": optimize_metric,
            "fill_rule": base_config.fill_rule,
            "selected_buy_threshold": best_b,
            "selected_sell_threshold": best_s,
            "in_sample": is_m,
            "out_of_sample": oos_m,
            "sharpe_degradation": sharpe_deg,
            "cagr_degradation_pct": cagr_deg,
            "degradation_label": _degradation_label(sharpe_deg, cagr_deg),
            "folds": [fold],
            "equity_curve": curve,
            "leakage_note": leakage_note,
            "disclaimer": BACKTEST_DISCLAIMER,
        }

    # Rolling walk-forward mode: step forward by `test_bars`
    if n < train_bars + test_bars:
        raise ValueError(
            f"Rolling walk-forward needs at least {train_bars + test_bars} bars after warm-up "
            f"(only {n} available; try a longer range like 5y or smaller train/test windows)."
        )

    folds: List[Dict[str, Any]] = []
    stitched_curve: List[Dict[str, Any]] = []
    oos_strat_eq = float(base_config.initial_capital)
    oos_bh_eq = float(base_config.initial_capital)
    oos_trades_all: List[Dict[str, Any]] = []
    is_sharpes: List[float] = []
    is_cagrs: List[float] = []
    is_rets: List[float] = []
    is_dds: List[float] = []
    is_wrs: List[float] = []
    is_trades_total = 0

    start = 0
    fold_num = 1
    while start + train_bars + 20 <= n:
        train_end = start + train_bars
        test_end = min(n, train_end + test_bars)
        train_df = work_df.iloc[start:train_end].copy().reset_index(drop=True)
        test_df = work_df.iloc[train_end:test_end].copy().reset_index(drop=True)
        if len(test_df) < 10:
            break

        best_b, best_s, is_res = _optimize_thresholds_on_slice(
            train_df, base_config, buy_grid, sell_grid, optimize_metric, risk_free_rate_pct, ticker
        )
        oos_cfg = BacktestConfig(**{**base_config.__dict__, "buy_threshold": best_b, "sell_threshold": best_s})
        oos_res = simulate_backtest_df(
            test_df,
            oos_cfg,
            risk_free_rate_pct=risk_free_rate_pct,
            ticker=ticker,
            apply_warmup=False,
            compute_cost_impact=False,
            include_monthly=False,
        )

        is_m = _window_metrics_from_res(is_res)
        oos_m = _window_metrics_from_res(oos_res)
        folds.append({
            "fold_num": fold_num,
            "train_start": is_m["start_date"],
            "train_end": is_m["end_date"],
            "test_start": oos_m["start_date"],
            "test_end": oos_m["end_date"],
            "chosen_buy_threshold": best_b,
            "chosen_sell_threshold": best_s,
            "in_sample": is_m,
            "out_of_sample": oos_m,
        })

        is_sharpes.append(is_m["sharpe_ratio"])
        is_cagrs.append(is_m["cagr_pct"])
        is_rets.append(is_m["total_return_pct"])
        is_dds.append(is_m["max_drawdown_pct"])
        is_wrs.append(is_m["win_rate_pct"])
        is_trades_total += is_m["total_trades"]
        oos_trades_all.extend(oos_res["trades"])

        for pt in oos_res["equity_curve"]:
            stitched_curve.append({
                "date": pt["date"],
                "strategy_equity": round(oos_strat_eq * (pt["strategy_equity"] / base_config.initial_capital), 2),
                "buy_and_hold_equity": round(oos_bh_eq * (pt["buy_and_hold_equity"] / base_config.initial_capital), 2),
                "phase": "out_of_sample",
            })
        oos_strat_eq = stitched_curve[-1]["strategy_equity"]
        oos_bh_eq = stitched_curve[-1]["buy_and_hold_equity"]

        start += test_bars
        fold_num += 1
        if test_end == n:
            break

    if not folds:
        raise ValueError("Could not form any rolling walk-forward folds for the given window parameters.")

    # Aggregate stitched OOS metrics
    eq_arr = np.array([p["strategy_equity"] for p in stitched_curve], dtype=float)
    bh_arr = np.array([p["buy_and_hold_equity"] for p in stitched_curve], dtype=float)
    oos_years = max(len(eq_arr) / 252.0, 0.1)
    oos_ret = ((eq_arr[-1] / base_config.initial_capital) - 1.0) * 100.0
    oos_bh_ret = ((bh_arr[-1] / base_config.initial_capital) - 1.0) * 100.0
    oos_cagr = (((eq_arr[-1] / base_config.initial_capital) ** (1.0 / oos_years)) - 1.0) * 100.0 if eq_arr[-1] > 0 else -100.0
    oos_cm = np.maximum.accumulate(eq_arr)
    oos_dd = float(np.min((eq_arr - oos_cm) / oos_cm) * 100.0)
    oos_rets = pd.Series(eq_arr).pct_change().dropna()
    oos_vol = float(oos_rets.std() * np.sqrt(252) * 100.0) if len(oos_rets) > 1 else 0.0
    oos_sharpe = round((oos_cagr - risk_free_rate_pct) / oos_vol, 2) if oos_vol > 1e-9 else 0.0
    oos_wr = round((sum(1 for t in oos_trades_all if t["pnl"] > 0) / len(oos_trades_all) * 100.0), 2) if oos_trades_all else 0.0

    agg_is = {
        "start_date": folds[0]["train_start"],
        "end_date": folds[-1]["train_end"],
        "bars": sum(f["in_sample"]["bars"] for f in folds),
        "total_return_pct": round(float(np.mean(is_rets)), 2),
        "cagr_pct": round(float(np.mean(is_cagrs)), 2),
        "sharpe_ratio": round(float(np.mean(is_sharpes)), 2),
        "max_drawdown_pct": round(float(np.mean(is_dds)), 2),
        "win_rate_pct": round(float(np.mean(is_wrs)), 2),
        "total_trades": is_trades_total,
        "buy_and_hold_return_pct": round(float(np.mean([f["in_sample"]["buy_and_hold_return_pct"] for f in folds])), 2),
    }
    agg_oos = {
        "start_date": stitched_curve[0]["date"],
        "end_date": stitched_curve[-1]["date"],
        "bars": len(stitched_curve),
        "total_return_pct": round(oos_ret, 2),
        "cagr_pct": round(oos_cagr, 2),
        "sharpe_ratio": oos_sharpe,
        "max_drawdown_pct": round(oos_dd, 2),
        "win_rate_pct": oos_wr,
        "total_trades": len(oos_trades_all),
        "buy_and_hold_return_pct": round(oos_bh_ret, 2),
    }

    sharpe_deg = round(agg_oos["sharpe_ratio"] - agg_is["sharpe_ratio"], 2)
    cagr_deg = round(agg_oos["cagr_pct"] - agg_is["cagr_pct"], 2)

    return {
        "ticker": ticker,
        "mode": "rolling",
        "optimize_metric": optimize_metric,
        "fill_rule": base_config.fill_rule,
        "selected_buy_threshold": folds[-1]["chosen_buy_threshold"],
        "selected_sell_threshold": folds[-1]["chosen_sell_threshold"],
        "in_sample": agg_is,
        "out_of_sample": agg_oos,
        "sharpe_degradation": sharpe_deg,
        "cagr_degradation_pct": cagr_deg,
        "degradation_label": _degradation_label(sharpe_deg, cagr_deg),
        "folds": folds,
        "equity_curve": stitched_curve,
        "leakage_note": leakage_note,
        "disclaimer": BACKTEST_DISCLAIMER,
    }


# ── 5. Parameter Sweep Heatmap (Hard Cap: 150 Combinations) ───────────────────

def run_parameter_sweep_df(
    enriched_df: pd.DataFrame,
    base_config: BacktestConfig,
    buy_thresholds: Sequence[float],
    sell_thresholds: Sequence[float],
    stop_loss_pcts: Optional[Sequence[Optional[float]]] = None,
    metric: str = "sharpe",
    in_sample_pct: float = 70.0,
    risk_free_rate_pct: float = 4.5,
    ticker: str = "",
) -> Dict[str, Any]:
    """
    Sweeps (buy_threshold, sell_threshold, optional stop_loss_pct) reusing precomputed
    rolling Signal Scores. Enforces hard server-side cap of 150 combinations.
    """
    buys = sorted({float(b) for b in buy_thresholds})
    sells = sorted({float(s) for s in sell_thresholds})
    stops: List[Optional[float]] = (
        list(stop_loss_pcts) if (stop_loss_pcts and len(stop_loss_pcts) > 0) else [None]
    )

    valid_combos = [(b, s, st) for st in stops for b in buys for s in sells if b > s]
    if not valid_combos:
        raise ValueError("No valid combinations found (buy_threshold must exceed sell_threshold).")
    if len(valid_combos) > MAX_SWEEP_COMBINATIONS:
        raise ValueError(
            f"Parameter sweep is capped at {MAX_SWEEP_COMBINATIONS} combinations "
            f"(requested {len(valid_combos)}). Narrow your grid."
        )

    if "Signal_Score" not in enriched_df.columns:
        enriched_df = prepare_enriched_df(enriched_df)

    warmup = min(35, len(enriched_df) // 4)
    work_df = enriched_df.iloc[warmup:].copy().reset_index(drop=True)
    if len(work_df) < 30:
        raise ValueError(f"Insufficient bars ({len(work_df)}) after warm-up for parameter sweep.")

    cells: List[Dict[str, Any]] = []
    cell_lookup: Dict[Tuple[float, float, Optional[float]], Dict[str, Any]] = {}

    for b, s, st in valid_combos:
        cfg_dict = dict(base_config.__dict__)
        cfg_dict["buy_threshold"] = b
        cfg_dict["sell_threshold"] = s
        if st is not None and st > 0:
            cfg_dict["stop_loss_type"] = "pct"
            cfg_dict["stop_loss_value"] = float(st)
        cfg = BacktestConfig(**cfg_dict)

        res = simulate_backtest_df(
            work_df,
            cfg,
            risk_free_rate_pct=risk_free_rate_pct,
            ticker=ticker,
            apply_warmup=False,
            compute_cost_impact=False,
            include_monthly=False,
        )
        sm = res["summary"]
        m_val = _extract_metric(sm, metric)
        cell = {
            "buy_threshold": b,
            "sell_threshold": s,
            "stop_loss_pct": st,
            "metric_value": round(m_val, 2),
            "sharpe_ratio": sm["strategy_sharpe_ratio"],
            "cagr_pct": sm["strategy_cagr_pct"],
            "total_return_pct": sm["strategy_return_pct"],
            "max_drawdown_pct": sm["strategy_max_drawdown_pct"],
            "win_rate_pct": sm["win_rate_pct"],
            "profit_factor": sm["profit_factor"],
            "total_trades": sm["total_trades"],
            "sufficient_trades": sm["total_trades"] >= 10,
        }
        cells.append(cell)
        cell_lookup[(b, s, st)] = cell

    # Pick best cell (preferring cells with >= 10 trades if any exist)
    eligible = [c for c in cells if c["sufficient_trades"]]
    pool = eligible if eligible else cells
    best_cell = max(pool, key=lambda c: c["metric_value"])

    # Neighbourhood stability: average of immediate 2D adjacent cells around best_cell on same stop slice
    bi = buys.index(best_cell["buy_threshold"])
    si = sells.index(best_cell["sell_threshold"])
    best_st = best_cell["stop_loss_pct"]
    neigh_vals: List[float] = []
    for db in (-1, 0, 1):
        for ds in (-1, 0, 1):
            if db == 0 and ds == 0:
                continue
            nb, ns = bi + db, si + ds
            if 0 <= nb < len(buys) and 0 <= ns < len(sells):
                nc = cell_lookup.get((buys[nb], sells[ns], best_st))
                if nc is not None:
                    neigh_vals.append(nc["metric_value"])
    neighbour_avg = round(float(np.mean(neigh_vals)), 2) if neigh_vals else None
    stability_ratio: Optional[float] = None
    if neighbour_avg is not None and abs(best_cell["metric_value"]) > 1e-6:
        stability_ratio = round(neighbour_avg / best_cell["metric_value"], 2)

    # Evaluate best cell on chronological IS vs OOS split to expose overfitting gap
    best_is_metric: Optional[float] = None
    best_oos_metric: Optional[float] = None
    is_vs_oos_gap: Optional[float] = None
    if len(work_df) >= 40:
        split_idx = max(20, min(len(work_df) - 20, int(round(len(work_df) * (in_sample_pct / 100.0)))))
        is_df = work_df.iloc[:split_idx].copy().reset_index(drop=True)
        oos_df = work_df.iloc[split_idx:].copy().reset_index(drop=True)
        best_cfg_dict = dict(base_config.__dict__)
        best_cfg_dict["buy_threshold"] = best_cell["buy_threshold"]
        best_cfg_dict["sell_threshold"] = best_cell["sell_threshold"]
        if best_st is not None and best_st > 0:
            best_cfg_dict["stop_loss_type"] = "pct"
            best_cfg_dict["stop_loss_value"] = float(best_st)
        b_cfg = BacktestConfig(**best_cfg_dict)

        r_is = simulate_backtest_df(
            is_df, b_cfg, risk_free_rate_pct=risk_free_rate_pct, ticker=ticker,
            apply_warmup=False, compute_cost_impact=False, include_monthly=False,
        )
        r_oos = simulate_backtest_df(
            oos_df, b_cfg, risk_free_rate_pct=risk_free_rate_pct, ticker=ticker,
            apply_warmup=False, compute_cost_impact=False, include_monthly=False,
        )
        best_is_metric = round(_extract_metric(r_is["summary"], metric), 2)
        best_oos_metric = round(_extract_metric(r_oos["summary"], metric), 2)
        is_vs_oos_gap = round(best_oos_metric - best_is_metric, 2)

    gap_text = (
        f"Best cell in-sample {metric}={best_is_metric} vs out-of-sample {metric}={best_oos_metric} "
        f"(gap {is_vs_oos_gap:+.2f})."
        if (best_is_metric is not None and best_oos_metric is not None and is_vs_oos_gap is not None)
        else ""
    )
    overfitting_warning = (
        f"MULTIPLE-TESTING / OVERFITTING WARNING: {len(cells)} parameter combinations were tested on the "
        f"same history. Selecting the highest cell is prone to data-mining bias. {gap_text} "
        "Prefer broad, stable plateaus (neighbourhood average close to best cell) over isolated spikes, "
        "and validate out-of-sample."
    ).strip()

    return {
        "ticker": ticker,
        "metric": metric,
        "fill_rule": base_config.fill_rule,
        "combinations_tested": len(cells),
        "max_combinations_allowed": MAX_SWEEP_COMBINATIONS,
        "buy_thresholds": buys,
        "sell_thresholds": sells,
        "stop_loss_pcts": stops,
        "cells": cells,
        "best_cell": best_cell,
        "neighbour_avg_metric": neighbour_avg,
        "stability_ratio": stability_ratio,
        "best_in_sample_metric": best_is_metric,
        "best_out_of_sample_metric": best_oos_metric,
        "is_vs_oos_gap": is_vs_oos_gap,
        "overfitting_warning": overfitting_warning,
        "disclaimer": BACKTEST_DISCLAIMER,
    }


# ── 6. Monte Carlo Trade-Return Bootstrap ─────────────────────────────────────

def run_monte_carlo_sim(
    trade_returns_pct: Sequence[float],
    initial_capital: float = 10000.0,
    n_runs: int = 1000,
    seed: Optional[int] = None,
    min_trades: int = 20,
    ticker: str = "",
) -> Dict[str, Any]:
    """
    Bootstraps realized trade returns with replacement to estimate final-equity
    and max-drawdown distributions (5th, 50th, 95th percentiles) and loss probability.
    Enforces `min_trades` guard (default 20).
    """
    clean_rets = [float(r) for r in trade_returns_pct if r is not None and math.isfinite(float(r))]
    n_trades = len(clean_rets)
    methodology_note = (
        "Bootstrap resampling with replacement reshuffles past realized trade returns assuming trades "
        "are independent and identically distributed. It illustrates path-dependency and sequence risk "
        "on past trades — it does NOT predict future returns."
    )

    if n_trades < min_trades:
        return {
            "ticker": ticker,
            "available": False,
            "message": (
                f"Not enough trades for a meaningful simulation "
                f"(found {n_trades}, minimum {min_trades} required)."
            ),
            "n_runs": n_runs,
            "seed_used": seed,
            "trades_sampled": n_trades,
            "min_trades_required": min_trades,
            "initial_capital": round(initial_capital, 2),
            "final_equity_p5": None,
            "final_equity_p50": None,
            "final_equity_p95": None,
            "total_return_p5_pct": None,
            "total_return_p50_pct": None,
            "total_return_p95_pct": None,
            "max_drawdown_p5_pct": None,
            "max_drawdown_p50_pct": None,
            "max_drawdown_p95_pct": None,
            "prob_loss_pct": None,
            "histogram": [],
            "methodology_note": methodology_note,
            "disclaimer": BACKTEST_DISCLAIMER,
        }

    rng = np.random.default_rng(seed)
    multipliers = 1.0 + (np.array(clean_rets, dtype=float) / 100.0)
    multipliers = np.clip(multipliers, 0.0, None)  # Equity cannot go below 0

    sampled = rng.choice(multipliers, size=(n_runs, n_trades), replace=True)
    # Build equity paths starting at initial_capital
    paths = np.empty((n_runs, n_trades + 1), dtype=float)
    paths[:, 0] = initial_capital
    paths[:, 1:] = initial_capital * np.cumprod(sampled, axis=1)

    final_eq = paths[:, -1]
    total_ret_pct = ((final_eq / initial_capital) - 1.0) * 100.0

    running_max = np.maximum.accumulate(paths, axis=1)
    drawdowns = np.where(running_max > 0, ((paths - running_max) / running_max) * 100.0, 0.0)
    max_dds = np.min(drawdowns, axis=1)  # Negative values (e.g. -25.4%)

    eq_p5, eq_p50, eq_p95 = np.percentile(final_eq, [5, 50, 95])
    ret_p5, ret_p50, ret_p95 = np.percentile(total_ret_pct, [5, 50, 95])
    # Note: for drawdowns (negative %), p5 is worst 5% tail, p50 is median, p95 is mildest 5%
    dd_p5, dd_p50, dd_p95 = np.percentile(max_dds, [5, 50, 95])
    prob_loss = float(np.mean(final_eq < initial_capital) * 100.0)

    # 15-bin histogram of final equity
    counts, edges = np.histogram(final_eq, bins=min(15, max(5, n_runs // 50)))
    histogram = [
        {
            "range_label": f"{edges[j]:,.0f}–{edges[j + 1]:,.0f}",
            "min_equity": round(float(edges[j]), 2),
            "max_equity": round(float(edges[j + 1]), 2),
            "count": int(counts[j]),
        }
        for j in range(len(counts))
    ]

    return {
        "ticker": ticker,
        "available": True,
        "message": "",
        "n_runs": n_runs,
        "seed_used": seed,
        "trades_sampled": n_trades,
        "min_trades_required": min_trades,
        "initial_capital": round(initial_capital, 2),
        "final_equity_p5": round(float(eq_p5), 2),
        "final_equity_p50": round(float(eq_p50), 2),
        "final_equity_p95": round(float(eq_p95), 2),
        "total_return_p5_pct": round(float(ret_p5), 2),
        "total_return_p50_pct": round(float(ret_p50), 2),
        "total_return_p95_pct": round(float(ret_p95), 2),
        "max_drawdown_p5_pct": round(float(dd_p5), 2),
        "max_drawdown_p50_pct": round(float(dd_p50), 2),
        "max_drawdown_p95_pct": round(float(dd_p95), 2),
        "prob_loss_pct": round(prob_loss, 2),
        "histogram": histogram,
        "methodology_note": methodology_note,
        "disclaimer": BACKTEST_DISCLAIMER,
    }


# ── 8. Basket Aggregation & Dispersion ────────────────────────────────────────

def aggregate_basket_results(
    per_ticker_runs: List[Tuple[str, Dict[str, Any]]],
    initial_capital: float,
    bench_price_map: Optional[Dict[str, float]] = None,
    bench_name: Optional[str] = None,
    risk_free_rate_pct: float = 4.5,
) -> Dict[str, Any]:
    """
    Aggregates equal-weight per-ticker backtest runs into portfolio equity curve,
    equal-weight buy-and-hold basket curve, benchmark comparison, and dispersion stats.
    """
    if not per_ticker_runs:
        return {
            "included_count": 0,
            "aggregate_final_equity": None,
            "aggregate_return_pct": None,
            "aggregate_cagr_pct": None,
            "aggregate_sharpe_ratio": None,
            "aggregate_max_drawdown_pct": None,
            "buy_and_hold_return_pct": None,
            "benchmark_name": bench_name,
            "benchmark_return_pct": None,
            "dispersion": None,
            "per_ticker": [],
            "equity_curve": [],
        }

    per_ticker_rows: List[Dict[str, Any]] = []
    strat_series_map: Dict[str, pd.Series] = {}
    bh_series_map: Dict[str, pd.Series] = {}
    alloc_per_ticker = initial_capital / len(per_ticker_runs)

    for ticker, res in per_ticker_runs:
        sm = res["summary"]
        eq = res["equity_curve"]
        idx = pd.to_datetime([p["date"] for p in eq])
        s_ser = pd.Series([p["strategy_equity"] for p in eq], index=idx)
        b_ser = pd.Series([p["buy_and_hold_equity"] for p in eq], index=idx)
        strat_series_map[ticker] = s_ser[~s_ser.index.duplicated(keep="last")]
        bh_series_map[ticker] = b_ser[~b_ser.index.duplicated(keep="last")]

        per_ticker_rows.append({
            "ticker": ticker,
            "allocated_capital": round(alloc_per_ticker, 2),
            "final_equity": sm["final_strategy_value"],
            "strategy_return_pct": sm["strategy_return_pct"],
            "buy_and_hold_return_pct": sm["buy_and_hold_return_pct"],
            "cagr_pct": sm["strategy_cagr_pct"],
            "sharpe_ratio": sm["strategy_sharpe_ratio"],
            "max_drawdown_pct": sm["strategy_max_drawdown_pct"],
            "win_rate_pct": sm["win_rate_pct"],
            "total_trades": sm["total_trades"],
            "beats_buy_and_hold": sm["strategy_return_pct"] > sm["buy_and_hold_return_pct"],
        })

    # Align on union of dates, forward-filling & back-filling leading holidays to allocated capital
    strat_df = pd.DataFrame(strat_series_map).sort_index().ffill().bfill()
    bh_df = pd.DataFrame(bh_series_map).sort_index().ffill().bfill()
    agg_strat = strat_df.sum(axis=1)
    agg_bh = bh_df.sum(axis=1)

    bench_map = bench_price_map or {}
    first_dt_str = agg_strat.index[0].strftime("%Y-%m-%d")
    first_bench = bench_map.get(first_dt_str) or (next(iter(bench_map.values()), None) if bench_map else None)
    last_bench = first_bench

    equity_curve: List[Dict[str, Any]] = []
    for dt, s_val, b_val in zip(agg_strat.index, agg_strat.values, agg_bh.values):
        d_str = dt.strftime("%Y-%m-%d")
        c_bench = bench_map.get(d_str, last_bench)
        if c_bench is not None:
            last_bench = c_bench
        bench_eq = round(initial_capital * (c_bench / first_bench), 2) if (first_bench and c_bench) else None
        equity_curve.append({
            "date": d_str,
            "strategy_equity": round(float(s_val), 2),
            "buy_and_hold_equity": round(float(b_val), 2),
            "benchmark_equity": bench_eq,
        })

    eq_arr = agg_strat.values.astype(float)
    bh_arr = agg_bh.values.astype(float)
    years = max(len(eq_arr) / 252.0, 0.1)
    agg_final = float(eq_arr[-1])
    agg_ret = ((agg_final / initial_capital) - 1.0) * 100.0
    bh_ret = ((float(bh_arr[-1]) / initial_capital) - 1.0) * 100.0
    agg_cagr = (((agg_final / initial_capital) ** (1.0 / years)) - 1.0) * 100.0 if agg_final > 0 else -100.0
    cm = np.maximum.accumulate(eq_arr)
    agg_dd = float(np.min((eq_arr - cm) / cm) * 100.0)
    rets = pd.Series(eq_arr).pct_change().dropna()
    ann_vol = float(rets.std() * np.sqrt(252) * 100.0) if len(rets) > 1 else 0.0
    agg_sharpe = round((agg_cagr - risk_free_rate_pct) / ann_vol, 2) if ann_vol > 1e-9 else 0.0

    bench_ret_pct = None
    if equity_curve and equity_curve[-1]["benchmark_equity"] is not None:
        bench_ret_pct = round(((equity_curve[-1]["benchmark_equity"] / initial_capital) - 1.0) * 100.0, 2)

    # Dispersion stats
    sorted_rows = sorted(per_ticker_rows, key=lambda r: r["strategy_return_pct"], reverse=True)
    returns_list = [r["strategy_return_pct"] for r in sorted_rows]
    beating = sum(1 for r in sorted_rows if r["beats_buy_and_hold"])
    dispersion = {
        "best_ticker": sorted_rows[0]["ticker"],
        "best_return_pct": sorted_rows[0]["strategy_return_pct"],
        "median_return_pct": round(float(np.median(returns_list)), 2),
        "worst_ticker": sorted_rows[-1]["ticker"],
        "worst_return_pct": sorted_rows[-1]["strategy_return_pct"],
        "pct_beating_buy_and_hold": round((beating / len(sorted_rows)) * 100.0, 1),
    }

    return {
        "included_count": len(sorted_rows),
        "aggregate_final_equity": round(agg_final, 2),
        "aggregate_return_pct": round(agg_ret, 2),
        "aggregate_cagr_pct": round(agg_cagr, 2),
        "aggregate_sharpe_ratio": agg_sharpe,
        "aggregate_max_drawdown_pct": round(agg_dd, 2),
        "buy_and_hold_return_pct": round(bh_ret, 2),
        "benchmark_name": bench_name,
        "benchmark_return_pct": bench_ret_pct,
        "dispersion": dispersion,
        "per_ticker": sorted_rows,
        "equity_curve": equity_curve,
    }
