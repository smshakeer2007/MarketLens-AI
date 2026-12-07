"""
Phase 6 Advanced Technical Analysis, Multi-Timeframe Resampling, Seasonality & Market Context.

Strict design guarantees:
- Existing Signal Score weights and existing IndicatorService outputs are NEVER modified.
- All new chart indicators are additive, pure, hand-verifiable functions.
- Multi-timeframe analysis resamples existing daily bars into Weekly (W-FRI) and Monthly (ME)
  without making extra Yahoo Finance downloads.
- Seasonality and Market Context are purely descriptive/historical — never predictive advice.
"""
from __future__ import annotations

import asyncio
import datetime
import logging
import math
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.schemas.advanced import (
    AdvancedIndicatorsResponse,
    FibonacciLevel,
    FibonacciResponse,
    IchimokuPoint,
    IchimokuResponse,
    MarketContextItem,
    MarketContextResponse,
    MultiTimeframeResponse,
    ObvPoint,
    ParabolicSarResponse,
    SarPoint,
    SeasonalityBucket,
    SeasonalityResponse,
    SupertrendPoint,
    SupertrendResponse,
    SupportResistanceResponse,
    SupportResistanceZone,
    TimeframeSummary,
    VwapPoint,
    VwapResponse,
)
from backend.app.services.data_service import data_service
from backend.app.services.indicator_service import IndicatorService
from backend.app.services.market_hours import compute_provisional_status
from backend.app.services.trend_service import TrendService

logger = logging.getLogger(__name__)

_MARKET_CONTEXT_TTL = 900.0  # 15 minutes

MARKET_CONTEXT_UNIVERSE: List[Dict[str, str]] = [
    {"symbol": "^INDIAVIX", "name": "India VIX", "market": "india", "kind": "volatility"},
    {"symbol": "^NSEI", "name": "NIFTY 50", "market": "india", "kind": "index"},
    {"symbol": "^NSEBANK", "name": "Bank NIFTY", "market": "india", "kind": "index"},
    {"symbol": "^VIX", "name": "CBOE VIX (US)", "market": "us", "kind": "volatility"},
    {"symbol": "^GSPC", "name": "S&P 500", "market": "us", "kind": "index"},
]

MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri"]
FIB_RATIOS = [23.6, 38.2, 50.0, 61.8, 78.6]


def _normalize_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    """Returns a sorted copy with clean datetime 'Date' column and float OHLCV columns."""
    out = df.copy()
    if "Date" not in out.columns:
        out = out.reset_index()
        if "Date" not in out.columns:
            out = out.rename(columns={out.columns[0]: "Date"})
    out["Date"] = pd.to_datetime(out["Date"]).dt.tz_localize(None)
    out = out.sort_values("Date").drop_duplicates(subset=["Date"], keep="last").reset_index(drop=True)
    for col in ("Open", "High", "Low", "Close"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    if "Volume" in out.columns:
        out["Volume"] = pd.to_numeric(out["Volume"], errors="coerce").fillna(0.0)
    else:
        out["Volume"] = 0.0
    out = out.dropna(subset=["Open", "High", "Low", "Close"]).reset_index(drop=True)
    return out


def _date_str(val: Any) -> str:
    return val.strftime("%Y-%m-%d") if hasattr(val, "strftime") else str(val)[:10]


def _safe_round(val: Any, digits: int = 2) -> Optional[float]:
    if val is None:
        return None
    try:
        fv = float(val)
        return round(fv, digits) if math.isfinite(fv) else None
    except (TypeError, ValueError):
        return None


# ── 1. Supertrend (ATR 10, Multiplier 3.0, configurable) ─────────────────────

def compute_supertrend(
    df: pd.DataFrame,
    atr_period: int = 10,
    multiplier: float = 3.0,
) -> Dict[str, Any]:
    """
    Standard Olivier Seban / TradingView Supertrend using Wilder's ATR.
    - ATR initializes at index `atr_period - 1` as simple mean of first `atr_period` True Ranges,
      then recurses via Wilder smoothing: ATR[i] = (ATR[i-1]*(p-1) + TR[i]) / p.
    - direction = +1 (bullish uptrend, Supertrend line = Final Lower Band below price)
    - direction = -1 (bearish downtrend, Supertrend line = Final Upper Band above price)
    """
    clean = _normalize_ohlcv_df(df)
    n = len(clean)
    if n == 0 or atr_period < 1:
        return {
            "atr_period": atr_period,
            "multiplier": multiplier,
            "current_direction": "unknown",
            "series": [],
        }

    high = clean["High"].values.astype(float)
    low = clean["Low"].values.astype(float)
    close = clean["Close"].values.astype(float)
    dates = [_date_str(d) for d in clean["Date"]]

    tr = np.zeros(n, dtype=float)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))

    atr = np.full(n, np.nan, dtype=float)
    if n >= atr_period:
        atr[atr_period - 1] = float(np.mean(tr[:atr_period]))
        for i in range(atr_period, n):
            atr[i] = (atr[i - 1] * (atr_period - 1) + tr[i]) / atr_period

    hl2 = (high + low) / 2.0
    basic_upper = hl2 + multiplier * atr
    basic_lower = hl2 - multiplier * atr

    final_upper = np.full(n, np.nan, dtype=float)
    final_lower = np.full(n, np.nan, dtype=float)
    st = np.full(n, np.nan, dtype=float)
    direction = np.zeros(n, dtype=int)

    start = atr_period - 1
    if start < n:
        final_upper[start] = basic_upper[start]
        final_lower[start] = basic_lower[start]
        if close[start] >= hl2[start]:
            direction[start] = 1
            st[start] = final_lower[start]
        else:
            direction[start] = -1
            st[start] = final_upper[start]

        for i in range(start + 1, n):
            # Final Upper Band
            if basic_upper[i] < final_upper[i - 1] or close[i - 1] > final_upper[i - 1]:
                final_upper[i] = basic_upper[i]
            else:
                final_upper[i] = final_upper[i - 1]

            # Final Lower Band
            if basic_lower[i] > final_lower[i - 1] or close[i - 1] < final_lower[i - 1]:
                final_lower[i] = basic_lower[i]
            else:
                final_lower[i] = final_lower[i - 1]

            # Trend & flip logic
            if direction[i - 1] == 1:
                if close[i] < final_lower[i]:
                    direction[i] = -1
                    st[i] = final_upper[i]
                else:
                    direction[i] = 1
                    st[i] = final_lower[i]
            else:
                if close[i] > final_upper[i]:
                    direction[i] = 1
                    st[i] = final_lower[i]
                else:
                    direction[i] = -1
                    st[i] = final_upper[i]

    series: List[Dict[str, Any]] = []
    for i in range(n):
        if direction[i] == 0:
            continue
        series.append({
            "time": dates[i],
            "value": _safe_round(st[i], 2),
            "direction": int(direction[i]),
            "upper_band": _safe_round(final_upper[i], 2),
            "lower_band": _safe_round(final_lower[i], 2),
        })

    curr_dir = "unknown"
    if series:
        curr_dir = "bullish" if series[-1]["direction"] == 1 else "bearish"

    return {
        "atr_period": atr_period,
        "multiplier": multiplier,
        "current_direction": curr_dir,
        "series": series,
    }


# ── 2. Parabolic SAR (Welles Wilder, step=0.02, max_step=0.20) ────────────────

def compute_parabolic_sar(
    df: pd.DataFrame,
    step: float = 0.02,
    max_step: float = 0.20,
) -> Dict[str, Any]:
    """
    Textbook Welles Wilder Parabolic Stop and Reverse (PSAR).
    - trend = +1 (uptrend; SAR dots sit below price)
    - trend = -1 (downtrend; SAR dots sit above price)
    - Reverses when Low < SAR (in uptrend) or High > SAR (in downtrend), resetting SAR to prior EP.
    """
    clean = _normalize_ohlcv_df(df)
    n = len(clean)
    if n < 2:
        return {"step": step, "max_step": max_step, "current_trend": "unknown", "series": []}

    high = clean["High"].values.astype(float)
    low = clean["Low"].values.astype(float)
    close = clean["Close"].values.astype(float)
    dates = [_date_str(d) for d in clean["Date"]]

    sar = np.zeros(n, dtype=float)
    trend = np.zeros(n, dtype=int)

    # Initialize trend from bar 0 -> bar 1
    if close[1] >= close[0]:
        trend[0] = 1
        sar[0] = low[0]
        ep = high[0]
    else:
        trend[0] = -1
        sar[0] = high[0]
        ep = low[0]
    af = step

    for i in range(1, n):
        prev_trend = trend[i - 1]
        next_sar = sar[i - 1] + af * (ep - sar[i - 1])

        if prev_trend == 1:
            # Clamp SAR below prior 1-2 lows
            next_sar = min(next_sar, low[i - 1])
            if i >= 2:
                next_sar = min(next_sar, low[i - 2])

            if low[i] < next_sar:
                # Bearish reversal
                trend[i] = -1
                sar[i] = max(ep, high[i])
                ep = low[i]
                af = step
            else:
                trend[i] = 1
                sar[i] = next_sar
                if high[i] > ep:
                    ep = high[i]
                    af = min(max_step, round(af + step, 6))
        else:
            # Clamp SAR above prior 1-2 highs
            next_sar = max(next_sar, high[i - 1])
            if i >= 2:
                next_sar = max(next_sar, high[i - 2])

            if high[i] > next_sar:
                # Bullish reversal
                trend[i] = 1
                sar[i] = min(ep, low[i])
                ep = high[i]
                af = step
            else:
                trend[i] = -1
                sar[i] = next_sar
                if low[i] < ep:
                    ep = low[i]
                    af = min(max_step, round(af + step, 6))

    series = [
        {"time": dates[i], "value": round(float(sar[i]), 2), "trend": int(trend[i])}
        for i in range(n)
    ]
    curr_trend = "bullish" if trend[-1] == 1 else "bearish"
    return {
        "step": step,
        "max_step": max_step,
        "current_trend": curr_trend,
        "series": series,
    }


# ── 3. Ichimoku Cloud (9 / 26 / 52, displaced +26 forward) ────────────────────

def compute_ichimoku(
    df: pd.DataFrame,
    tenkan_period: int = 9,
    kijun_period: int = 26,
    senkou_b_period: int = 52,
    displacement: int = 26,
) -> Dict[str, Any]:
    """
    Standard Ichimoku Kinko Hyo:
    - Tenkan-sen (9): (max(H, 9) + min(L, 9)) / 2
    - Kijun-sen (26): (max(H, 26) + min(L, 26)) / 2
    - Senkou Span A: ((Tenkan + Kijun) / 2) shifted FORWARD by +26 periods
    - Senkou Span B: ((max(H, 52) + min(L, 52)) / 2) shifted FORWARD by +26 periods
    - Chikou Span: Close shifted BACKWARD by -26 periods
    Includes `displacement` future business-day points (`is_future=True`) for the forward cloud.
    """
    clean = _normalize_ohlcv_df(df)
    n = len(clean)
    if n == 0:
        return {
            "tenkan_period": tenkan_period,
            "kijun_period": kijun_period,
            "senkou_b_period": senkou_b_period,
            "displacement": displacement,
            "cloud_state": "insufficient_data",
            "series": [],
        }

    high = clean["High"]
    low = clean["Low"]
    close = clean["Close"]

    tenkan = (high.rolling(tenkan_period, min_periods=tenkan_period).max() +
              low.rolling(tenkan_period, min_periods=tenkan_period).min()) / 2.0
    kijun = (high.rolling(kijun_period, min_periods=kijun_period).max() +
             low.rolling(kijun_period, min_periods=kijun_period).min()) / 2.0
    raw_span_a = (tenkan + kijun) / 2.0
    raw_span_b = (high.rolling(senkou_b_period, min_periods=senkou_b_period).max() +
                  low.rolling(senkou_b_period, min_periods=senkou_b_period).min()) / 2.0

    # Shift Chikou backward by `displacement` bars (value at bar t is plotted at t - displacement)
    chikou = close.shift(-displacement)

    # Displaced Span A & Span B across historical indices [0..n-1] + future indices [n..n+displacement-1]
    total_len = n + displacement
    span_a_ext = np.full(total_len, np.nan, dtype=float)
    span_b_ext = np.full(total_len, np.nan, dtype=float)
    for i in range(n):
        target_idx = i + displacement
        if not pd.isna(raw_span_a.iloc[i]):
            span_a_ext[target_idx] = float(raw_span_a.iloc[i])
        if not pd.isna(raw_span_b.iloc[i]):
            span_b_ext[target_idx] = float(raw_span_b.iloc[i])

    hist_dates = [_date_str(d) for d in clean["Date"]]
    last_dt = pd.Timestamp(clean["Date"].iloc[-1])
    future_dates = [
        _date_str(d) for d in pd.bdate_range(start=last_dt + pd.offsets.BDay(1), periods=displacement)
    ]

    series: List[Dict[str, Any]] = []
    for i in range(n):
        series.append({
            "time": hist_dates[i],
            "tenkan_sen": _safe_round(tenkan.iloc[i], 2),
            "kijun_sen": _safe_round(kijun.iloc[i], 2),
            "senkou_span_a": _safe_round(span_a_ext[i], 2),
            "senkou_span_b": _safe_round(span_b_ext[i], 2),
            "chikou_span": _safe_round(chikou.iloc[i], 2),
            "is_future": False,
        })

    for j in range(displacement):
        idx = n + j
        sa = _safe_round(span_a_ext[idx], 2)
        sb = _safe_round(span_b_ext[idx], 2)
        if sa is None and sb is None:
            continue
        series.append({
            "time": future_dates[j],
            "tenkan_sen": None,
            "kijun_sen": None,
            "senkou_span_a": sa,
            "senkou_span_b": sb,
            "chikou_span": None,
            "is_future": True,
        })

    # Current price vs current cloud (bar n-1)
    cloud_state = "insufficient_data"
    last_sa = span_a_ext[n - 1]
    last_sb = span_b_ext[n - 1]
    if not (np.isnan(last_sa) or np.isnan(last_sb)):
        top = max(last_sa, last_sb)
        bot = min(last_sa, last_sb)
        last_close = float(close.iloc[-1])
        if last_close > top:
            cloud_state = "above_cloud"
        elif last_close < bot:
            cloud_state = "below_cloud"
        else:
            cloud_state = "inside_cloud"

    return {
        "tenkan_period": tenkan_period,
        "kijun_period": kijun_period,
        "senkou_b_period": senkou_b_period,
        "displacement": displacement,
        "cloud_state": cloud_state,
        "series": series,
    }


# ── 4. On-Balance Volume (OBV) ────────────────────────────────────────────────

def compute_obv(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Joseph Granville On-Balance Volume:
      OBV[0] = 0
      OBV[i] = OBV[i-1] + Volume[i]  if Close[i] > Close[i-1]
      OBV[i] = OBV[i-1] - Volume[i]  if Close[i] < Close[i-1]
      OBV[i] = OBV[i-1]              if Close[i] == Close[i-1]
    """
    clean = _normalize_ohlcv_df(df)
    n = len(clean)
    if n == 0:
        return []
    close = clean["Close"].values.astype(float)
    vol = clean["Volume"].values.astype(float)
    dates = [_date_str(d) for d in clean["Date"]]

    obv = np.zeros(n, dtype=float)
    for i in range(1, n):
        if close[i] > close[i - 1]:
            obv[i] = obv[i - 1] + vol[i]
        elif close[i] < close[i - 1]:
            obv[i] = obv[i - 1] - vol[i]
        else:
            obv[i] = obv[i - 1]

    return [{"time": dates[i], "value": round(float(obv[i]), 2)} for i in range(n)]


# ── 5. Anchored VWAP & Rolling VWAP (20D / 50D) ──────────────────────────────

def compute_vwap(
    df: pd.DataFrame,
    anchor_date: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Computes:
    - Anchored VWAP: cumulative sum(TypicalPrice * Volume) / sum(Volume) starting from
      `anchor_date` (default: first bar of df).
    - Rolling 20D VWAP & Rolling 50D VWAP over trailing 20 / 50 trading days.
    Explicitly NOT intraday daily-reset VWAP.
    """
    clean = _normalize_ohlcv_df(df)
    n = len(clean)
    if n == 0:
        return {
            "anchor_date": anchor_date or "",
            "anchor_label": "Anchored VWAP",
            "anchored_vwap": [],
            "rolling_vwap_20": [],
            "rolling_vwap_50": [],
            "note": "No price/volume data available.",
        }

    tp = (clean["High"] + clean["Low"] + clean["Close"]) / 3.0
    vol = clean["Volume"].astype(float)
    pv = tp * vol
    dates = [_date_str(d) for d in clean["Date"]]

    # Locate anchor index (first bar with Date >= anchor_date, else bar 0)
    anchor_idx = 0
    if anchor_date:
        try:
            target = pd.Timestamp(anchor_date)
            matches = clean.index[clean["Date"] >= target]
            if len(matches) > 0:
                anchor_idx = int(matches[0])
            else:
                anchor_idx = n - 1
        except Exception:
            anchor_idx = 0

    eff_anchor_date = dates[anchor_idx]

    # Anchored cumulative VWAP from anchor_idx onward
    anchored: List[Dict[str, Any]] = []
    cum_pv = 0.0
    cum_vol = 0.0
    for i in range(n):
        if i < anchor_idx:
            anchored.append({"time": dates[i], "value": None})
            continue
        cum_pv += float(pv.iloc[i])
        cum_vol += float(vol.iloc[i])
        val = (cum_pv / cum_vol) if cum_vol > 0 else float(tp.iloc[i])
        anchored.append({"time": dates[i], "value": _safe_round(val, 2)})

    # Rolling 20D & 50D VWAP
    def _rolling_vwap(window: int) -> List[Dict[str, Any]]:
        r_pv = pv.rolling(window=window, min_periods=window).sum()
        r_vol = vol.rolling(window=window, min_periods=window).sum()
        out: List[Dict[str, Any]] = []
        for i in range(n):
            if pd.isna(r_pv.iloc[i]) or pd.isna(r_vol.iloc[i]) or r_vol.iloc[i] <= 0:
                out.append({"time": dates[i], "value": None})
            else:
                out.append({"time": dates[i], "value": _safe_round(r_pv.iloc[i] / r_vol.iloc[i], 2)})
        return out

    return {
        "anchor_date": eff_anchor_date,
        "anchor_label": f"Anchored VWAP (from {eff_anchor_date})",
        "anchored_vwap": anchored,
        "rolling_vwap_20": _rolling_vwap(20),
        "rolling_vwap_50": _rolling_vwap(50),
        "note": (
            f"Daily multi-bar VWAPs: Anchored VWAP accumulates Typical Price x Volume from {eff_anchor_date}; "
            "Rolling 20D and 50D VWAP use trailing 20-day and 50-day windows. "
            "These are NOT intraday daily-reset VWAPs."
        ),
    }


# ── 6. Fibonacci Retracement Levels ──────────────────────────────────────────

def compute_fibonacci_retracement(
    df: pd.DataFrame,
    swing_window_bars: int = 120,
) -> Dict[str, Any]:
    """
    Computes Fibonacci retracement levels (23.6%, 38.2%, 50.0%, 61.8%, 78.6%)
    from the highest High and lowest Low within the most recent `swing_window_bars`.
    Always reports exact swing high/low dates, prices, and detection window.
    """
    clean = _normalize_ohlcv_df(df)
    n = len(clean)
    if n < 5:
        return {
            "available": False,
            "direction": "unavailable",
            "swing_window_bars": n,
            "swing_high_date": None,
            "swing_high_price": None,
            "swing_low_date": None,
            "swing_low_price": None,
            "levels": [],
            "note": "Not enough bars to identify a swing high and swing low.",
        }

    eff_window = min(max(10, swing_window_bars), n)
    sub = clean.iloc[-eff_window:].reset_index(drop=True)

    high_idx = int(sub["High"].idxmax())
    low_idx = int(sub["Low"].idxmin())
    swing_high = float(sub["High"].iloc[high_idx])
    swing_low = float(sub["Low"].iloc[low_idx])
    swing_high_date = _date_str(sub["Date"].iloc[high_idx])
    swing_low_date = _date_str(sub["Date"].iloc[low_idx])

    span = swing_high - swing_low
    if span <= 1e-9:
        return {
            "available": False,
            "direction": "unavailable",
            "swing_window_bars": eff_window,
            "swing_high_date": swing_high_date,
            "swing_high_price": round(swing_high, 2),
            "swing_low_date": swing_low_date,
            "swing_low_price": round(swing_low, 2),
            "levels": [],
            "note": "Price range is flat across the swing window.",
        }

    if low_idx < high_idx:
        direction = "uptrend"
        levels = [
            {"ratio_pct": r, "price": round(swing_high - (r / 100.0) * span, 2)}
            for r in FIB_RATIOS
        ]
        note = (
            f"Retracement levels measured from swing low {swing_low:.2f} ({swing_low_date}) "
            f"to swing high {swing_high:.2f} ({swing_high_date}) over trailing {eff_window} trading bars."
        )
    else:
        direction = "downtrend"
        levels = [
            {"ratio_pct": r, "price": round(swing_low + (r / 100.0) * span, 2)}
            for r in FIB_RATIOS
        ]
        note = (
            f"Retracement bounce levels measured from swing high {swing_high:.2f} ({swing_high_date}) "
            f"to swing low {swing_low:.2f} ({swing_low_date}) over trailing {eff_window} trading bars."
        )

    return {
        "available": True,
        "direction": direction,
        "swing_window_bars": eff_window,
        "swing_high_date": swing_high_date,
        "swing_high_price": round(swing_high, 2),
        "swing_low_date": swing_low_date,
        "swing_low_price": round(swing_low, 2),
        "levels": levels,
        "note": note,
    }


# ── 7. Support / Resistance Zones (Heuristic Pivot Clustering) ────────────────

def compute_support_resistance_zones(
    df: pd.DataFrame,
    pivot_window: int = 5,
    tolerance_pct: float = 1.5,
    max_zones_per_side: int = 3,
) -> Dict[str, Any]:
    """
    Heuristic support/resistance detector:
    1. Finds local pivot highs (max in [i - w, i + w]) and pivot lows (min in [i - w, i + w]).
    2. Clusters pivot prices within `tolerance_pct` into horizontal bands.
    3. Records touch counts and last touch date, classifies relative to current price,
       and returns the nearest zones on each side (support below, resistance above).
    """
    clean = _normalize_ohlcv_df(df)
    n = len(clean)
    heuristic_note = (
        f"Heuristic price bands formed by clustering local {pivot_window}-bar swing pivots within "
        f"±{tolerance_pct:.1f}% tolerance. Zones summarize past price reactions and are NOT guaranteed barriers."
    )
    if n < (2 * pivot_window + 1):
        return {
            "pivot_window": pivot_window,
            "tolerance_pct": tolerance_pct,
            "current_price": _safe_round(clean["Close"].iloc[-1], 2) if n > 0 else None,
            "zones": [],
            "heuristic_note": heuristic_note,
        }

    high = clean["High"].values.astype(float)
    low = clean["Low"].values.astype(float)
    dates = [_date_str(d) for d in clean["Date"]]
    curr_price = float(clean["Close"].iloc[-1])

    pivots: List[Tuple[float, str]] = []
    for i in range(pivot_window, n - pivot_window):
        h_win = high[i - pivot_window : i + pivot_window + 1]
        l_win = low[i - pivot_window : i + pivot_window + 1]
        if high[i] >= np.max(h_win):
            pivots.append((float(high[i]), dates[i]))
        if low[i] <= np.min(l_win):
            pivots.append((float(low[i]), dates[i]))

    if not pivots:
        return {
            "pivot_window": pivot_window,
            "tolerance_pct": tolerance_pct,
            "current_price": round(curr_price, 2),
            "zones": [],
            "heuristic_note": heuristic_note,
        }

    # Sort pivots by price and greedily cluster adjacent pivots within tolerance_pct
    pivots.sort(key=lambda x: x[0])
    tol_frac = tolerance_pct / 100.0
    clusters: List[List[Tuple[float, str]]] = []
    for price, dt in pivots:
        placed = False
        if clusters:
            last_cluster = clusters[-1]
            cluster_mean = sum(p for p, _ in last_cluster) / len(last_cluster)
            if cluster_mean > 0 and abs(price - cluster_mean) / cluster_mean <= tol_frac:
                last_cluster.append((price, dt))
                placed = True
        if not placed:
            clusters.append([(price, dt)])

    supports: List[Dict[str, Any]] = []
    resistances: List[Dict[str, Any]] = []
    for cl in clusters:
        prices = [p for p, _ in cl]
        cl_dates = [d for _, d in cl]
        lo = min(prices)
        hi = max(prices)
        mid = sum(prices) / len(prices)
        dist_pct = ((mid - curr_price) / curr_price) * 100.0 if curr_price > 0 else 0.0
        zone = {
            "kind": "support" if mid <= curr_price else "resistance",
            "low_price": round(lo, 2),
            "high_price": round(hi, 2),
            "mid_price": round(mid, 2),
            "touch_count": len(cl),
            "last_touch_date": max(cl_dates),
            "distance_pct": round(dist_pct, 2),
        }
        if zone["kind"] == "support":
            supports.append(zone)
        else:
            resistances.append(zone)

    # Prefer multi-touch zones near current price (sort by distance, favoring >=2 touches first if available)
    def _pick_top(side: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        multi = [z for z in side if z["touch_count"] >= 2]
        pool = multi if len(multi) >= max_zones_per_side else side
        pool.sort(key=lambda z: (abs(z["distance_pct"]), -z["touch_count"]))
        return pool[:max_zones_per_side]

    top_zones = _pick_top(supports) + _pick_top(resistances)
    top_zones.sort(key=lambda z: z["mid_price"], reverse=True)

    return {
        "pivot_window": pivot_window,
        "tolerance_pct": tolerance_pct,
        "current_price": round(curr_price, 2),
        "zones": top_zones,
        "heuristic_note": heuristic_note,
    }


# ── 8. Multi-Timeframe OHLCV Resampling & Alignment ──────────────────────────

def resample_ohlcv(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """
    Resamples daily OHLCV bars into Weekly ('W-FRI') or Monthly ('ME') bars
    using exact OHLCV aggregation (Open=first, High=max, Low=min, Close=last, Volume=sum).
    Restores a clean 'Date' column compatible with IndicatorService & TrendService.
    """
    clean = _normalize_ohlcv_df(df)
    if clean.empty:
        return clean

    indexed = clean.set_index("Date")
    resampled = indexed.resample(rule).agg({
        "Open": "first",
        "High": "max",
        "Low": "min",
        "Close": "last",
        "Volume": "sum",
    }).dropna(subset=["Open", "High", "Low", "Close"])

    resampled = resampled.reset_index()
    return resampled


def _summarize_single_timeframe(
    df: pd.DataFrame,
    timeframe: str,
    label: str,
    min_bars: int = 35,
) -> Dict[str, Any]:
    bars = len(df)
    if bars < min_bars:
        return {
            "timeframe": timeframe,
            "label": label,
            "available": False,
            "bars_count": bars,
            "last_bar_date": _date_str(df["Date"].iloc[-1]) if bars > 0 else None,
            "close": _safe_round(df["Close"].iloc[-1], 2) if bars > 0 else None,
            "trend_state": "Not enough history",
            "rsi_14": None,
            "macd_state": "Not enough history",
            "price_vs_sma50_pct": None,
            "price_vs_sma200_pct": None,
            "signal_score": None,
            "signal_label": "Not enough history",
            "note": f"Only {bars} {timeframe} bars available (minimum {min_bars} required).",
        }

    # Reuse UNCHANGED IndicatorService & TrendService!
    snapshot = IndicatorService.get_summary_snapshot(df)
    patterns = TrendService.detect_candlestick_patterns(df)
    sig = TrendService.calculate_signal_score(df, snapshot, patterns)

    close = float(snapshot["close"])
    sma50 = float(snapshot["sma_50"]) if bars >= 50 and snapshot.get("sma_50") else None
    sma200 = float(snapshot["sma_200"]) if bars >= 200 and snapshot.get("sma_200") else None
    vs_sma50 = round(((close - sma50) / sma50) * 100.0, 2) if (sma50 and sma50 > 0) else None
    vs_sma200 = round(((close - sma200) / sma200) * 100.0, 2) if (sma200 and sma200 > 0) else None

    score = float(sig["score"])
    if score >= 15:
        trend_state = "Bullish"
    elif score <= -15:
        trend_state = "Bearish"
    else:
        trend_state = "Neutral"

    macd_val = float(snapshot["macd"])
    macd_sig = float(snapshot["macd_signal"])
    macd_hist = float(snapshot["macd_hist"])
    if macd_val > macd_sig and macd_hist > 0:
        macd_state = "Bullish"
    elif macd_val < macd_sig and macd_hist < 0:
        macd_state = "Bearish"
    else:
        macd_state = "Neutral"

    notes: List[str] = []
    if bars < 50:
        notes.append("SMA 50 not available (<50 bars).")
    if bars < 200:
        notes.append("SMA 200 not available (<200 bars).")

    return {
        "timeframe": timeframe,
        "label": label,
        "available": True,
        "bars_count": bars,
        "last_bar_date": _date_str(df["Date"].iloc[-1]),
        "close": round(close, 2),
        "trend_state": trend_state,
        "rsi_14": _safe_round(snapshot["rsi_14"], 2),
        "macd_state": macd_state,
        "price_vs_sma50_pct": vs_sma50,
        "price_vs_sma200_pct": vs_sma200,
        "signal_score": round(score, 1),
        "signal_label": str(sig.get("category", trend_state)),
        "note": " ".join(notes),
    }


def compute_multi_timeframe(
    daily_df: pd.DataFrame,
    ticker: str,
    daily_score_df: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """
    Computes Daily, Weekly (W-FRI), and Monthly (ME) summaries with unchanged Signal Score weights.
    - Weekly & Monthly are resampled from `daily_df` (typically 5y cached daily bars).
    - Daily uses `daily_score_df` when provided (canonical 1y window matching /stocks/{ticker}/trend)
      so the Daily MTF row is guaranteed to equal the Stock Page Signal Score exactly.
    """
    clean_daily_full = _normalize_ohlcv_df(daily_df)
    clean_daily_score = _normalize_ohlcv_df(daily_score_df) if daily_score_df is not None else clean_daily_full
    weekly_df = resample_ohlcv(clean_daily_full, "W-FRI")
    monthly_df = resample_ohlcv(clean_daily_full, "ME")

    tf_daily = _summarize_single_timeframe(clean_daily_score, "daily", "Daily (1D)", min_bars=35)
    is_prov, as_of_iso = compute_provisional_status(ticker, tf_daily.get("last_bar_date"))
    tf_daily["is_provisional"] = is_prov
    tf_daily["as_of"] = as_of_iso
    tf_weekly = _summarize_single_timeframe(weekly_df, "weekly", "Weekly (W-FRI)", min_bars=35)
    tf_weekly["is_provisional"] = False
    tf_weekly["as_of"] = as_of_iso
    tf_monthly = _summarize_single_timeframe(monthly_df, "monthly", "Monthly (ME)", min_bars=35)
    tf_monthly["is_provisional"] = False
    tf_monthly["as_of"] = as_of_iso

    tfs = [tf_daily, tf_weekly, tf_monthly]
    avail = [t for t in tfs if t["available"]]
    bullish = [t["label"].split(" ")[0] for t in avail if t["trend_state"] == "Bullish"]
    bearish = [t["label"].split(" ")[0] for t in avail if t["trend_state"] == "Bearish"]

    if not avail:
        summary_text = "Not enough history across timeframes to summarize alignment."
    elif len(bullish) > len(bearish) and len(bullish) > 0:
        summary_text = f"{len(bullish)} of {len(avail)} available timeframes bullish ({', '.join(bullish)})"
    elif len(bearish) > len(bullish) and len(bearish) > 0:
        summary_text = f"{len(bearish)} of {len(avail)} available timeframes bearish ({', '.join(bearish)})"
    else:
        summary_text = f"Mixed / neutral alignment across {len(avail)} available timeframes"

    return {
        "ticker": ticker.upper(),
        "source_bars_daily": len(clean_daily_score),
        "timeframes": tfs,
        "agreement_summary": summary_text,
        "bullish_count": len(bullish),
        "bearish_count": len(bearish),
        "available_count": len(avail),
        "methodology_note": (
            "Daily row uses the exact same canonical 1-year daily window as the Stock Page Signal Score. "
            "Weekly (W-FRI) and Monthly (ME) bars are resampled directly from cached 5-year daily OHLCV bars "
            "using Open=first, High=max, Low=min, Close=last, Volume=sum aggregation, and scored "
            "with MarketLens's unchanged Signal Score engine. Purely descriptive — not trade advice."
        ),
    }


# ── 9. Seasonality (Calendar Month & Weekday) ─────────────────────────────────

def compute_seasonality(
    daily_df: pd.DataFrame,
    ticker: str,
    min_samples: int = 5,
) -> Dict[str, Any]:
    """
    Computes historical calendar-month (Jan-Dec) and weekday (Mon-Fri) average return,
    median return, win rate (% positive), and sample count per cell from longest available history.
    Marks cells with sample_count < min_samples as `sufficient_samples = False`.
    """
    clean = _normalize_ohlcv_df(daily_df)
    disclaimer = (
        "Historical seasonality is strictly descriptive of past data — calendar patterns can disappear "
        "or reverse and are NOT predictive of future returns. Cells with fewer than "
        f"{min_samples} observations are flagged as insufficient sample size."
    )

    if len(clean) < 2:
        return {
            "ticker": ticker.upper(),
            "history_start": None,
            "history_end": None,
            "years_covered": 0.0,
            "min_samples": min_samples,
            "monthly": [
                {"key": m, "label": MONTH_LABELS[m - 1], "avg_return_pct": None, "median_return_pct": None,
                 "win_rate_pct": None, "sample_count": 0, "sufficient_samples": False}
                for m in range(1, 13)
            ],
            "weekday": [
                {"key": d, "label": WEEKDAY_LABELS[d], "avg_return_pct": None, "median_return_pct": None,
                 "win_rate_pct": None, "sample_count": 0, "sufficient_samples": False}
                for d in range(5)
            ],
            "disclaimer": disclaimer,
        }

    start_dt = clean["Date"].iloc[0]
    end_dt = clean["Date"].iloc[-1]
    years_cov = round(max(0.0, (end_dt - start_dt).days / 365.25), 1)

    # Monthly returns from month-end closes
    indexed_close = clean.set_index("Date")["Close"].astype(float)
    monthly_close = indexed_close.resample("ME").last().dropna()
    monthly_ret = monthly_close.pct_change().dropna() * 100.0

    monthly_buckets: List[Dict[str, Any]] = []
    for m in range(1, 13):
        vals = monthly_ret[monthly_ret.index.month == m]
        cnt = int(len(vals))
        monthly_buckets.append({
            "key": m,
            "label": MONTH_LABELS[m - 1],
            "avg_return_pct": round(float(vals.mean()), 2) if cnt > 0 else None,
            "median_return_pct": round(float(vals.median()), 2) if cnt > 0 else None,
            "win_rate_pct": round(float((vals > 0).mean() * 100.0), 1) if cnt > 0 else None,
            "sample_count": cnt,
            "sufficient_samples": cnt >= min_samples,
        })

    # Weekday daily returns (Mon=0 .. Fri=4)
    daily_ret = indexed_close.pct_change().dropna() * 100.0
    weekday_buckets: List[Dict[str, Any]] = []
    for wd in range(5):
        vals = daily_ret[daily_ret.index.dayofweek == wd]
        cnt = int(len(vals))
        weekday_buckets.append({
            "key": wd,
            "label": WEEKDAY_LABELS[wd],
            "avg_return_pct": round(float(vals.mean()), 3) if cnt > 0 else None,
            "median_return_pct": round(float(vals.median()), 3) if cnt > 0 else None,
            "win_rate_pct": round(float((vals > 0).mean() * 100.0), 1) if cnt > 0 else None,
            "sample_count": cnt,
            "sufficient_samples": cnt >= min_samples,
        })

    return {
        "ticker": ticker.upper(),
        "history_start": _date_str(start_dt),
        "history_end": _date_str(end_dt),
        "years_covered": years_cov,
        "min_samples": min_samples,
        "monthly": monthly_buckets,
        "weekday": weekday_buckets,
        "disclaimer": disclaimer,
    }


# ── 10. Market Context (India VIX, NIFTY 50, Bank NIFTY, US VIX, S&P 500) ────

def compute_market_context_item(
    meta: Dict[str, str],
    close_series: Optional[pd.Series],
) -> Dict[str, Any]:
    """Computes latest level, 1D/1M changes, vs 50/200 DMA, and 1Y VIX percentile."""
    if close_series is None or close_series.dropna().empty:
        return {
            "symbol": meta["symbol"],
            "name": meta["name"],
            "market": meta["market"],
            "kind": meta["kind"],
            "available": False,
            "last_date": None,
            "level": None,
            "change_1d_pct": None,
            "change_1m_pct": None,
            "vs_sma50_pct": None,
            "vs_sma200_pct": None,
            "vix_1y_percentile": None,
            "vix_regime_label": None,
        }

    s = close_series.dropna().astype(float).sort_index()
    n = len(s)
    latest = float(s.iloc[-1])
    last_date = _date_str(s.index[-1])

    chg_1d = round(((latest - float(s.iloc[-2])) / float(s.iloc[-2])) * 100.0, 2) if (n >= 2 and s.iloc[-2] > 0) else None
    # ~21 trading days = 1 month
    idx_1m = max(0, n - 22)
    chg_1m = round(((latest - float(s.iloc[idx_1m])) / float(s.iloc[idx_1m])) * 100.0, 2) if (n >= 22 and s.iloc[idx_1m] > 0) else None

    vs_50 = None
    if n >= 50:
        sma50 = float(s.iloc[-50:].mean())
        if sma50 > 0:
            vs_50 = round(((latest - sma50) / sma50) * 100.0, 2)

    vs_200 = None
    if n >= 200:
        sma200 = float(s.iloc[-200:].mean())
        if sma200 > 0:
            vs_200 = round(((latest - sma200) / sma200) * 100.0, 2)

    vix_pct: Optional[float] = None
    vix_label: Optional[str] = None
    if meta["kind"] == "volatility":
        window = s.iloc[-252:] if n > 252 else s
        vix_pct = round(float((window <= latest).mean() * 100.0), 1)
        if vix_pct < 25.0:
            vix_label = "Low (<25th pct)"
        elif vix_pct > 75.0:
            vix_label = "Elevated (>75th pct)"
        else:
            vix_label = "Moderate (25th-75th pct)"

    return {
        "symbol": meta["symbol"],
        "name": meta["name"],
        "market": meta["market"],
        "kind": meta["kind"],
        "available": True,
        "last_date": last_date,
        "level": round(latest, 2),
        "change_1d_pct": chg_1d,
        "change_1m_pct": chg_1m,
        "vs_sma50_pct": vs_50,
        "vs_sma200_pct": vs_200,
        "vix_1y_percentile": vix_pct,
        "vix_regime_label": vix_label,
    }


def _batch_fetch_market_context_sync(symbols: List[str]) -> Dict[str, pd.Series]:
    """Single batched yf.download for all market context indices (1y daily)."""
    out: Dict[str, pd.Series] = {}
    if not symbols:
        return out
    try:
        raw = yf.download(
            symbols,
            period="1y",
            interval="1d",
            progress=False,
            auto_adjust=True,
            threads=True,
            multi_level_index=True,
        )
        if raw is None or raw.empty:
            return out
        if isinstance(raw.columns, pd.MultiIndex):
            closes = raw["Close"]
            if isinstance(closes, pd.Series):
                closes = closes.to_frame(name=symbols[0])
        else:
            col = "Close" if "Close" in raw.columns else raw.columns[0]
            closes = raw[[col]].rename(columns={col: symbols[0]})

        for sym in symbols:
            if sym in closes.columns:
                s = closes[sym].dropna().astype(float)
                if not s.empty:
                    out[sym] = s
    except Exception as exc:
        logger.warning("Market context batch fetch failed: %s", exc)
    return out


# ── Service Facade (Caching + Orchestration) ──────────────────────────────────

def _filter_df_for_requested_range(df: pd.DataFrame, range_val: str) -> Tuple[pd.DataFrame, Optional[pd.Timestamp]]:
    """Returns cutoff timestamp for trimming warm-up indicator output to the requested chart range."""
    if df.empty or range_val in ("1y", "5y", "max"):
        return df, None
    max_dt = df["Date"].max()
    offsets = {
        "1m": pd.DateOffset(months=1),
        "1mo": pd.DateOffset(months=1),
        "3m": pd.DateOffset(months=3),
        "3mo": pd.DateOffset(months=3),
        "6m": pd.DateOffset(months=6),
        "6mo": pd.DateOffset(months=6),
    }
    if range_val == "ytd":
        cutoff = pd.Timestamp(year=max_dt.year, month=1, day=1)
        return df.loc[df["Date"] >= cutoff].reset_index(drop=True), cutoff
    if range_val in offsets:
        cutoff = max_dt - offsets[range_val]
        return df.loc[df["Date"] >= cutoff].reset_index(drop=True), cutoff
    return df, None


class AdvancedAnalysisService:
    def __init__(self) -> None:
        self._market_context_cache: Optional[Tuple[float, MarketContextResponse]] = None

    async def get_advanced_indicators(
        self,
        ticker: str,
        range_val: str = "1y",
        db: Optional[AsyncSession] = None,
        atr_period: int = 10,
        multiplier: float = 3.0,
        sar_step: float = 0.02,
        sar_max_step: float = 0.20,
        anchor_date: Optional[str] = None,
        swing_window: int = 120,
    ) -> AdvancedIndicatorsResponse:
        # Use minimum 1y history for indicator warm-up (reuses cached 1y DataFrame!)
        fetch_range = range_val if range_val in ("1y", "5y", "max") else "1y"
        raw_df = await data_service.get_history_df(ticker, range_val=fetch_range, interval="1d", db=db)
        full_df = _normalize_ohlcv_df(raw_df)
        if len(full_df) < 10:
            raise ValueError(f"Insufficient daily bars ({len(full_df)}) for advanced indicators on {ticker}.")

        visible_df, cutoff = _filter_df_for_requested_range(full_df, range_val)
        if visible_df.empty:
            visible_df = full_df
            cutoff = None
        cutoff_str = _date_str(cutoff) if cutoff is not None else None

        # Default VWAP anchor = start of selected visible window if user didn't pick one
        eff_anchor = anchor_date or _date_str(visible_df["Date"].iloc[0])

        st = compute_supertrend(full_df, atr_period=atr_period, multiplier=multiplier)
        sar = compute_parabolic_sar(full_df, step=sar_step, max_step=sar_max_step)
        ichi = compute_ichimoku(full_df)
        obv = compute_obv(full_df)
        vwap = compute_vwap(full_df, anchor_date=eff_anchor)
        fib = compute_fibonacci_retracement(visible_df, swing_window_bars=min(swing_window, len(visible_df)))
        sr = compute_support_resistance_zones(visible_df)

        # Trim historical overlay series to the requested visible window (keep Ichimoku future cloud!)
        if cutoff_str:
            st["series"] = [p for p in st["series"] if p["time"] >= cutoff_str]
            sar["series"] = [p for p in sar["series"] if p["time"] >= cutoff_str]
            ichi["series"] = [p for p in ichi["series"] if p["is_future"] or p["time"] >= cutoff_str]
            obv = [p for p in obv if p["time"] >= cutoff_str]
            vwap["anchored_vwap"] = [p for p in vwap["anchored_vwap"] if p["time"] >= cutoff_str]
            vwap["rolling_vwap_20"] = [p for p in vwap["rolling_vwap_20"] if p["time"] >= cutoff_str]
            vwap["rolling_vwap_50"] = [p for p in vwap["rolling_vwap_50"] if p["time"] >= cutoff_str]

        return AdvancedIndicatorsResponse(
            ticker=ticker.upper(),
            range=range_val,
            interval="1d",
            data_points=len(visible_df),
            supertrend=SupertrendResponse(
                atr_period=st["atr_period"],
                multiplier=st["multiplier"],
                current_direction=st["current_direction"],
                series=[SupertrendPoint(**p) for p in st["series"]],
            ),
            parabolic_sar=ParabolicSarResponse(
                step=sar["step"],
                max_step=sar["max_step"],
                current_trend=sar["current_trend"],
                series=[SarPoint(**p) for p in sar["series"]],
            ),
            ichimoku=IchimokuResponse(
                tenkan_period=ichi["tenkan_period"],
                kijun_period=ichi["kijun_period"],
                senkou_b_period=ichi["senkou_b_period"],
                displacement=ichi["displacement"],
                cloud_state=ichi["cloud_state"],
                series=[IchimokuPoint(**p) for p in ichi["series"]],
            ),
            obv=[ObvPoint(**p) for p in obv],
            vwap=VwapResponse(
                anchor_date=vwap["anchor_date"],
                anchor_label=vwap["anchor_label"],
                anchored_vwap=[VwapPoint(**p) for p in vwap["anchored_vwap"]],
                rolling_vwap_20=[VwapPoint(**p) for p in vwap["rolling_vwap_20"]],
                rolling_vwap_50=[VwapPoint(**p) for p in vwap["rolling_vwap_50"]],
                note=vwap["note"],
            ),
            fibonacci=FibonacciResponse(
                available=fib["available"],
                direction=fib["direction"],
                swing_window_bars=fib["swing_window_bars"],
                swing_high_date=fib["swing_high_date"],
                swing_high_price=fib["swing_high_price"],
                swing_low_date=fib["swing_low_date"],
                swing_low_price=fib["swing_low_price"],
                levels=[FibonacciLevel(**lv) for lv in fib["levels"]],
                note=fib["note"],
            ),
            support_resistance=SupportResistanceResponse(
                pivot_window=sr["pivot_window"],
                tolerance_pct=sr["tolerance_pct"],
                current_price=sr["current_price"],
                zones=[SupportResistanceZone(**z) for z in sr["zones"]],
                heuristic_note=sr["heuristic_note"],
            ),
            disclaimer=settings.LEGAL_DISCLAIMER,
        )

    async def get_multi_timeframe(
        self,
        ticker: str,
        db: Optional[AsyncSession] = None,
    ) -> MultiTimeframeResponse:
        # Canonical 1y cached daily bars for the Daily row (exact match to /stocks/{ticker}/trend)
        daily_1y_df = await data_service.get_history_df(ticker, range_val="1y", interval="1d", db=db)
        # Cached 5y daily bars for Weekly (W-FRI) and Monthly (ME) resampling
        daily_5y_df = await data_service.get_history_df(ticker, range_val="5y", interval="1d", db=db)
        res = compute_multi_timeframe(daily_5y_df, ticker, daily_score_df=daily_1y_df)
        return MultiTimeframeResponse(
            ticker=res["ticker"],
            source_bars_daily=res["source_bars_daily"],
            timeframes=[TimeframeSummary(**t) for t in res["timeframes"]],
            agreement_summary=res["agreement_summary"],
            bullish_count=res["bullish_count"],
            bearish_count=res["bearish_count"],
            available_count=res["available_count"],
            methodology_note=res["methodology_note"],
        )

    async def get_seasonality(
        self,
        ticker: str,
        min_samples: int = 5,
        db: Optional[AsyncSession] = None,
    ) -> SeasonalityResponse:
        daily_df = await data_service.get_history_df(ticker, range_val="max", interval="1d", db=db)
        res = compute_seasonality(daily_df, ticker, min_samples=min_samples)
        return SeasonalityResponse(
            ticker=res["ticker"],
            history_start=res["history_start"],
            history_end=res["history_end"],
            years_covered=res["years_covered"],
            min_samples=res["min_samples"],
            monthly=[SeasonalityBucket(**b) for b in res["monthly"]],
            weekday=[SeasonalityBucket(**b) for b in res["weekday"]],
            disclaimer=res["disclaimer"],
        )

    async def get_market_context(self, force_refresh: bool = False) -> MarketContextResponse:
        now = time.monotonic()
        if (
            not force_refresh
            and self._market_context_cache is not None
            and (now - self._market_context_cache[0]) < _MARKET_CONTEXT_TTL
        ):
            return self._market_context_cache[1]

        symbols = [m["symbol"] for m in MARKET_CONTEXT_UNIVERSE]
        loop = asyncio.get_event_loop()
        series_map = await loop.run_in_executor(None, _batch_fetch_market_context_sync, symbols)

        items = [
            MarketContextItem(**compute_market_context_item(meta, series_map.get(meta["symbol"])))
            for meta in MARKET_CONTEXT_UNIVERSE
        ]
        iso_now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        resp = MarketContextResponse(
            last_refreshed=iso_now,
            items=items,
            note=(
                "Broad benchmark & volatility context from Yahoo Finance (1-year daily history, cached 15 minutes). "
                "VIX 1-year percentile ranks today's reading within the trailing 252 trading sessions."
            ),
        )
        self._market_context_cache = (now, resp)
        return resp


advanced_analysis_service = AdvancedAnalysisService()
