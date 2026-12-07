"""
Exchange market-hours and provisional intraday bar detection.

Pure functions (deterministic when `now_utc` is supplied) covering:
  - NSE / BSE India (.NS, .BO, ^NSEI, ^BSESN, ^NSEBANK, ^INDIAVIX): Mon–Fri 09:15–15:30 IST
  - US Exchanges (default): Mon–Fri 09:30–16:00 ET
"""
from __future__ import annotations

import datetime
from typing import Any, Optional, Tuple
from zoneinfo import ZoneInfo

import pandas as pd

_IST = ZoneInfo("Asia/Kolkata")
_ET = ZoneInfo("America/New_York")


def detect_exchange_market(ticker: str) -> str:
    clean = ticker.strip().upper()
    if clean.endswith((".NS", ".BO")) or clean in (
        "^NSEI",
        "^BSESN",
        "^NSEBANK",
        "^INDIAVIX",
        "NIFTY",
        "SENSEX",
    ):
        return "IN"
    return "US"


def is_exchange_open(
    ticker: str,
    now_utc: Optional[datetime.datetime] = None,
) -> Tuple[bool, str]:
    """
    Returns (is_open, local_exchange_date_iso).
    Weekdays only: NSE 09:15–15:30 IST, US 09:30–16:00 ET.
    """
    ref = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=datetime.timezone.utc)

    market = detect_exchange_market(ticker)
    if market == "IN":
        local_dt = ref.astimezone(_IST)
        open_t = datetime.time(9, 15)
        close_t = datetime.time(15, 30)
    else:
        local_dt = ref.astimezone(_ET)
        open_t = datetime.time(9, 30)
        close_t = datetime.time(16, 0)

    today_iso = local_dt.date().isoformat()
    if local_dt.weekday() >= 5:
        return False, today_iso

    now_t = local_dt.time().replace(tzinfo=None)
    return (open_t <= now_t < close_t), today_iso


def extract_last_bar_date(df: Optional[pd.DataFrame]) -> Optional[str]:
    if df is None or df.empty:
        return None
    if "Date" in df.columns:
        val = df["Date"].iloc[-1]
    else:
        val = df.index[-1]
    return val.strftime("%Y-%m-%d") if hasattr(val, "strftime") else str(val)[:10]


def compute_provisional_status(
    ticker: str,
    last_bar_date: Optional[Any],
    now_utc: Optional[datetime.datetime] = None,
) -> Tuple[bool, str]:
    """
    Returns (is_provisional, as_of_utc_iso).
    `is_provisional` is True ONLY when the ticker's exchange is currently open
    AND the last daily bar is dated today in that exchange's local timezone.
    """
    ref = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=datetime.timezone.utc)
    as_of_iso = ref.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if not last_bar_date:
        return False, as_of_iso

    bar_str = last_bar_date.strftime("%Y-%m-%d") if hasattr(last_bar_date, "strftime") else str(last_bar_date)[:10]
    open_now, local_today = is_exchange_open(ticker, now_utc=ref)
    return bool(open_now and bar_str == local_today), as_of_iso


def filter_completed_bars(
    df: pd.DataFrame,
    ticker: str,
    now_utc: Optional[datetime.datetime] = None,
) -> Tuple[pd.DataFrame, bool]:
    """
    If the exchange is open and the last bar is dated today (provisional intraday bar),
    drops that partial last bar and returns (completed_df, dropped_bool).
    Otherwise returns (df, False).
    """
    if df is None or len(df) < 2:
        return df, False
    last_dt = extract_last_bar_date(df)
    is_prov, _ = compute_provisional_status(ticker, last_dt, now_utc=now_utc)
    if is_prov:
        return df.iloc[:-1].copy().reset_index(drop=True), True
    return df, False
