import numpy as np
import pandas as pd
from typing import Dict, Any, List, Optional
from backend.app.core.config import settings
from backend.app.services.data_service import data_service
from backend.app.services.indicator_service import IndicatorService

# ==============================================================================
# Indian Realistic Transaction Charges & Statutory Levies (Rates as of Nov 2024)
# Equity Cash Delivery Segment.
# Regulatory Audit & Rate Status:
# - Delivery Brokerage: Rs 0.0 at leading discount brokers (Zerodha, Groww, Angel One).
# - STT (Securities Transaction Tax): 0.1% on buy & 0.1% on sell turnover.
#   [NOTE: Union Budget 2024 / Oct 1, 2024 hiked F&O STT, but CASH DELIVERY STT
#    remained UNCHANGED at 0.1% on buy and sell.]
# - NSE Exchange Fee: 0.00297% (Rs 2.97/lakh).
#   [NOTE: SEBI true-to-label flat fee circular effective Oct 1, 2024 reduced NSE
#    cash turnover charges from ~0.00325% to a flat 0.00297%. Rate reflects this update.]
# - Stamp Duty: 0.015% on buy turnover (Indian Stamp Act, unchanged). Nil on sell.
# - SEBI Turnover Fee: 0.0001% (Rs 10/crore, unchanged).
# - GST: 18% on (Brokerage + Exchange txn fee + SEBI fee, unchanged).
# - DP Charges (Sell Side): Flat Rs 15.34 (CDSL Rs 3.50 + broker Rs 9.50-12.50 + 18% GST).
# ==============================================================================
INDIA_COSTS_AS_OF = "2024-11"
INDIA_BROKERAGE_DELIVERY_RATE: float = 0.0      # Zero delivery brokerage at discount brokers (Zerodha, Groww, Angel One)
INDIA_STT_BUY_RATE: float = 0.001               # 0.1% Securities Transaction Tax on buy turnover (unchanged in Budget 2024 for delivery)
INDIA_STT_SELL_RATE: float = 0.001              # 0.1% Securities Transaction Tax on sell turnover (unchanged in Budget 2024 for delivery)
INDIA_STAMP_DUTY_BUY_RATE: float = 0.00015      # 0.015% (Rs 1500 per crore) on buy turnover (Indian Stamp Act)
INDIA_NSE_EXCHANGE_FEE: float = 0.0000297       # 0.00297% NSE flat transaction charge (revised post-Oct 1 2024 SEBI uniform tariff circular)
INDIA_SEBI_TURNOVER_FEE: float = 0.000001       # 0.0001% (Rs 10 per crore) SEBI turnover charge
INDIA_GST_RATE: float = 0.18                    # 18% GST on (Brokerage + Exchange txn fee + SEBI fee)
INDIA_DP_CHARGES_SELL_FLAT: float = 15.34       # Flat CDSL + broker DP fee per scrip debited on sell (~Rs 13 + 18% GST = ~Rs 15.34)

class BacktesterService:
    """
    Backtesting engine simulating trading strategies based on MarketLens AI Signal Score
    and technical rules vs Buy & Hold benchmark. Zero lookahead bias.
    """

    @staticmethod
    def _calculate_rolling_scores(enriched_df: pd.DataFrame) -> pd.Series:
        """
        Computes rolling Signal Score (-100 to +100) across all historical bars
        without lookahead bias.
        """
        n = len(enriched_df)
        scores = np.zeros(n, dtype=float)

        close = enriched_df["Close"].values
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
                # If 200 SMA not yet populated, scale up SMA 50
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
                o1, c1, h1, l1 = enriched_df["Open"].iloc[i], enriched_df["Close"].iloc[i], enriched_df["High"].iloc[i], enriched_df["Low"].iloc[i]
                rng = h1 - l1
                body = abs(c1 - o1)
                if rng > 0:
                    # Hammer proxy
                    if (min(o1, c1) - l1) >= 2.0 * body and (h1 - max(o1, c1)) <= 0.2 * body and body > 0:
                        score += 10.0
                    # Bullish Engulfing proxy
                    elif i >= 1 and enriched_df["Close"].iloc[i-1] < enriched_df["Open"].iloc[i-1] and c1 > o1 and c1 >= enriched_df["Open"].iloc[i-1]:
                        score += 10.0
                    # Bearish Engulfing proxy
                    elif i >= 1 and enriched_df["Close"].iloc[i-1] > enriched_df["Open"].iloc[i-1] and c1 < o1 and c1 <= enriched_df["Open"].iloc[i-1]:
                        score -= 10.0

            scores[i] = max(-100.0, min(100.0, score))

        return pd.Series(scores, index=enriched_df.index)

    async def run_backtest(
        self,
        ticker: str,
        strategy: str = "signal_score",
        range_val: str = "2y",
        initial_capital: float = 10000.0,
        buy_threshold: float = 20.0,
        sell_threshold: float = -10.0,
        commission_pct: float = 0.001,
        cost_model: str = "standard"
    ) -> Dict[str, Any]:
        """
        Executes backtest comparing Signal Score strategy to Buy and Hold and index benchmark (NIFTY 50 / SPY).
        Supports standard slippage or Indian realistic delivery statutory levies (STT, stamp duty, GST, SEBI, DP charges).
        """
        clean_ticker = ticker.strip().upper()
        df = await data_service.get_history_df(clean_ticker, range_val=range_val, interval="1d")
        if len(df) < 40:
            raise ValueError(f"Insufficient historical bars ({len(df)}) for backtesting ticker {clean_ticker}.")

        is_indian = clean_ticker.endswith(".NS") or clean_ticker.endswith(".BO")
        effective_cost_model = "india_realistic" if cost_model == "india_realistic" else "standard"

        # Precompute cost factors for India realistic delivery:
        # Brokerage (0.0) + Exch (0.0000297) + SEBI (0.000001) + GST on fees (18%) + STT (0.001) + Stamp (0.00015)
        fees_subject_to_gst = INDIA_BROKERAGE_DELIVERY_RATE + INDIA_NSE_EXCHANGE_FEE + INDIA_SEBI_TURNOVER_FEE
        india_buy_cost_fraction = (
            INDIA_BROKERAGE_DELIVERY_RATE
            + INDIA_NSE_EXCHANGE_FEE
            + INDIA_SEBI_TURNOVER_FEE
            + (fees_subject_to_gst * INDIA_GST_RATE)
            + INDIA_STT_BUY_RATE
            + INDIA_STAMP_DUTY_BUY_RATE
        )

        def calc_buy_allocation(available_cash: float, price: float):
            if effective_cost_model == "india_realistic":
                trade_turnover = available_cash / (1.0 + india_buy_cost_fraction)
                num_shares = trade_turnover / price
                costs = available_cash - trade_turnover
                return num_shares, costs
            else:
                trade_turnover = available_cash * (1.0 - commission_pct)
                num_shares = trade_turnover / price
                costs = available_cash * commission_pct
                return num_shares, costs

        def calc_sell_proceeds(num_shares: float, price: float):
            gross_turnover = num_shares * price
            if effective_cost_model == "india_realistic":
                fees_gst = (INDIA_BROKERAGE_DELIVERY_RATE + INDIA_NSE_EXCHANGE_FEE + INDIA_SEBI_TURNOVER_FEE) * (1.0 + INDIA_GST_RATE)
                stt = gross_turnover * INDIA_STT_SELL_RATE
                dp = INDIA_DP_CHARGES_SELL_FLAT
                costs = fees_gst + stt + dp
                net_cash = max(0.0, gross_turnover - costs)
                return net_cash, costs
            else:
                costs = gross_turnover * commission_pct
                net_cash = max(0.0, gross_turnover - costs)
                return net_cash, costs

        # Index Benchmark (NIFTY 50 for Indian equities, SPY for US equities)
        bench_symbol = "^NSEI" if is_indian else "SPY"
        bench_name = "NIFTY 50" if is_indian else "S&P 500 (SPY)"
        bench_df = None
        try:
            bench_df = await data_service.get_history_df(bench_symbol, range_val=range_val, interval="1d")
        except Exception:
            pass

        bench_price_map = {}
        if bench_df is not None and not bench_df.empty:
            for _, b_row in bench_df.iterrows():
                b_date = b_row["Date"].strftime("%Y-%m-%d") if hasattr(b_row["Date"], "strftime") else str(b_row["Date"])[:10]
                bench_price_map[b_date] = float(b_row["Close"])

        enriched = IndicatorService.compute_all_indicators(df)
        enriched["Signal_Score"] = self._calculate_rolling_scores(enriched)

        # Warm-up period: 30 bars to allow indicators to stabilize
        warmup = min(35, len(enriched) // 4)
        sim_df = enriched.iloc[warmup:].copy().reset_index(drop=True)

        # Initialize tracking
        cash = initial_capital
        shares = 0.0
        in_trade = False
        entry_price = 0.0
        entry_date = ""
        entry_idx = 0
        trade_entry_cost = 0.0
        total_commissions_paid = 0.0
        trades: List[Dict[str, Any]] = []
        equity_curve: List[Dict[str, Any]] = []

        # Buy and Hold initialization
        bh_start_close = float(sim_df["Close"].iloc[0])
        bh_shares, bh_initial_cost = calc_buy_allocation(initial_capital, bh_start_close)

        # Benchmark index shares initialization
        start_date_str = sim_df.iloc[0]["Date"].strftime("%Y-%m-%d") if hasattr(sim_df.iloc[0]["Date"], "strftime") else str(sim_df.iloc[0]["Date"])[:10]
        first_bench_price = bench_price_map.get(start_date_str)
        if not first_bench_price and bench_price_map:
            # Pick first available date
            first_bench_price = next(iter(bench_price_map.values()), None)
        last_known_bench_price = first_bench_price

        for i in range(len(sim_df)):
            curr = sim_df.iloc[i]
            date_str = curr["Date"].strftime("%Y-%m-%d") if hasattr(curr["Date"], "strftime") else str(curr["Date"])[:10]
            close_price = float(curr["Close"])
            score = float(curr["Signal_Score"])
            is_last_day = (i == len(sim_df) - 1)

            # Signal evaluation:
            if strategy == "sma_cross":
                s20 = float(curr["SMA_20"]) if "SMA_20" in curr and not np.isnan(curr["SMA_20"]) else close_price
                s50 = float(curr["SMA_50"]) if "SMA_50" in curr and not np.isnan(curr["SMA_50"]) else close_price
                buy_cond = s20 > s50
                sell_cond = s20 < s50
            else:
                buy_cond = score >= buy_threshold
                sell_cond = score <= sell_threshold

            # Trading logic:
            if not in_trade:
                if buy_cond and not is_last_day:
                    # Enter long position
                    num_shares, buy_costs = calc_buy_allocation(cash, close_price)
                    shares = num_shares
                    trade_entry_cost = buy_costs
                    total_commissions_paid += buy_costs
                    cash = 0.0
                    in_trade = True
                    entry_price = close_price
                    entry_date = date_str
                    entry_idx = i
            else:
                # In trade - evaluate exit
                if sell_cond or is_last_day:
                    # Exit long position
                    proceeds, sell_costs = calc_sell_proceeds(shares, close_price)
                    total_commissions_paid += sell_costs
                    trade_commissions = trade_entry_cost + sell_costs
                    cost_basis = shares * entry_price
                    pnl = proceeds - cost_basis
                    ret_pct = (pnl / (cost_basis + trade_entry_cost)) * 100.0 if (cost_basis + trade_entry_cost) > 0 else 0.0
                    holding_days = i - entry_idx
                    exit_reason = "Signal Exit" if sell_cond else "End of Backtest"

                    trades.append({
                        "trade_num": len(trades) + 1,
                        "entry_date": entry_date,
                        "exit_date": date_str,
                        "entry_price": round(entry_price, 2),
                        "exit_price": round(close_price, 2),
                        "shares": round(shares, 4),
                        "pnl": round(pnl, 2),
                        "return_pct": round(ret_pct, 2),
                        "holding_days": holding_days,
                        "exit_reason": exit_reason,
                        "commission_paid": round(trade_commissions, 2)
                    })

                    cash = proceeds
                    shares = 0.0
                    in_trade = False

            # Daily portfolio valuation
            current_strat_value = cash + (shares * close_price)
            current_bh_value = bh_shares * close_price

            # Benchmark valuation
            current_bench_price = bench_price_map.get(date_str, last_known_bench_price)
            if current_bench_price is not None:
                last_known_bench_price = current_bench_price
            bench_equity_val = round(initial_capital * (current_bench_price / first_bench_price), 2) if (first_bench_price and current_bench_price) else None

            equity_curve.append({
                "date": date_str,
                "strategy_equity": round(current_strat_value, 2),
                "buy_and_hold_equity": round(current_bh_value, 2),
                "benchmark_equity": bench_equity_val,
                "close": round(close_price, 2),
                "signal_score": round(score, 1),
                "in_position": in_trade
            })

        # Summary performance metrics
        final_strat_equity = equity_curve[-1]["strategy_equity"]
        final_bh_equity = equity_curve[-1]["buy_and_hold_equity"]

        strat_return = ((final_strat_equity / initial_capital) - 1.0) * 100.0
        bh_return = ((final_bh_equity / initial_capital) - 1.0) * 100.0

        n_days = len(equity_curve)
        years = max(n_days / 252.0, 0.1)

        strat_cagr = (((final_strat_equity / initial_capital) ** (1.0 / years)) - 1.0) * 100.0 if final_strat_equity > 0 else -100.0
        bh_cagr = (((final_bh_equity / initial_capital) ** (1.0 / years)) - 1.0) * 100.0 if final_bh_equity > 0 else -100.0

        # Drawdown and Volatility calculations
        strat_eq_arr = np.array([pt["strategy_equity"] for pt in equity_curve])
        bh_eq_arr = np.array([pt["buy_and_hold_equity"] for pt in equity_curve])

        strat_cummax = np.maximum.accumulate(strat_eq_arr)
        strat_drawdowns = (strat_eq_arr - strat_cummax) / strat_cummax
        strat_max_dd = float(np.min(strat_drawdowns) * 100.0)

        bh_cummax = np.maximum.accumulate(bh_eq_arr)
        bh_drawdowns = (bh_eq_arr - bh_cummax) / bh_cummax
        bh_max_dd = float(np.min(bh_drawdowns) * 100.0)

        # Market-aware Risk-Free Rate for Sharpe Calculation
        rf_dec = settings.get_risk_free_rate(clean_ticker)
        rf_rate = rf_dec * 100.0

        strat_returns = pd.Series(strat_eq_arr).pct_change().dropna()
        strat_ann_vol = float(strat_returns.std() * np.sqrt(252) * 100.0) if len(strat_returns) > 1 else 0.0

        bh_returns = pd.Series(bh_eq_arr).pct_change().dropna()
        bh_ann_vol = float(bh_returns.std() * np.sqrt(252) * 100.0) if len(bh_returns) > 1 else 0.0

        strat_sharpe = round((strat_cagr - rf_rate) / strat_ann_vol, 2) if strat_ann_vol > 0 else 0.0
        bh_sharpe = round((bh_cagr - rf_rate) / bh_ann_vol, 2) if bh_ann_vol > 0 else 0.0

        # Benchmark Summary Metrics (if available)
        bench_eq_vals = [pt["benchmark_equity"] for pt in equity_curve if pt["benchmark_equity"] is not None]
        bench_return_pct = None
        bench_cagr_pct = None
        bench_sharpe_ratio = None
        bench_max_dd = None

        if len(bench_eq_vals) == len(equity_curve) and len(bench_eq_vals) > 0:
            final_bench_eq = bench_eq_vals[-1]
            bench_return_pct = round(((final_bench_eq / initial_capital) - 1.0) * 100.0, 2)
            bench_cagr_pct = round((((final_bench_eq / initial_capital) ** (1.0 / years)) - 1.0) * 100.0, 2) if final_bench_eq > 0 else -100.0
            bench_eq_np = np.array(bench_eq_vals)
            bench_cummax = np.maximum.accumulate(bench_eq_np)
            bench_dds = (bench_eq_np - bench_cummax) / bench_cummax
            bench_max_dd = round(float(np.min(bench_dds) * 100.0), 2)
            bench_ret_series = pd.Series(bench_eq_np).pct_change().dropna()
            bench_vol = float(bench_ret_series.std() * np.sqrt(252) * 100.0) if len(bench_ret_series) > 1 else 0.0
            bench_sharpe_ratio = round((bench_cagr_pct - rf_rate) / bench_vol, 2) if bench_vol > 0 else 0.0

        # Trade metrics
        total_trades = len(trades)
        winning_trades = sum(1 for t in trades if t["pnl"] > 0)
        losing_trades = sum(1 for t in trades if t["pnl"] <= 0)
        win_rate = round((winning_trades / total_trades * 100.0), 2) if total_trades > 0 else 0.0

        gross_profit = sum(t["pnl"] for t in trades if t["pnl"] > 0)
        gross_loss = abs(sum(t["pnl"] for t in trades if t["pnl"] < 0))
        profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_profit > 0 else 1.0)

        avg_trade_return = round(sum(t["return_pct"] for t in trades) / total_trades, 2) if total_trades > 0 else 0.0

        summary = {
            "initial_capital": round(initial_capital, 2),
            "final_strategy_value": round(final_strat_equity, 2),
            "final_buy_and_hold_value": round(final_bh_equity, 2),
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
            "risk_free_rate_used": round(rf_rate, 2),
            "cost_model_used": effective_cost_model,
            "total_commissions_paid": round(total_commissions_paid, 2),
            "total_trades": total_trades,
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "win_rate_pct": win_rate,
            "profit_factor": profit_factor,
            "avg_trade_return_pct": avg_trade_return
        }

        return {
            "ticker": clean_ticker,
            "strategy": strategy,
            "range": range_val,
            "summary": summary,
            "equity_curve": equity_curve,
            "trades": trades
        }

backtester_service = BacktesterService()
