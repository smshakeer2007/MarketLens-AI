"""
Phase 4 Alerts Service:
  - Pure, unit-testable alert evaluator (crossing detection, cooldown, one-shot, missing-data handling)
  - Market-hours gating for NSE (IST) and US (ET) plus one final post-close check
  - In-process asyncio background scheduler (grouped by ticker, cache-reusing, failure-isolated)
  - Delivery: always in-app SQLite AlertEvent; optional Telegram (httpx) & Email (SMTP)
"""
from __future__ import annotations

import asyncio
import datetime
import logging
import math
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
import yfinance as yf
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.db.database import AsyncSessionLocal
from backend.app.db.models import Alert, AlertEvent
from backend.app.schemas.alerts import (
    AlertCheckNowResponse,
    AlertCreateRequest,
    AlertEventListResponse,
    AlertEventResponse,
    AlertResponse,
    AlertSchedulerStatusResponse,
    AlertTickerError,
    AlertUpdateRequest,
    DeliveryChannelStatus,
    validate_alert_params,
)
from backend.app.services.data_service import data_service
from backend.app.services.indicator_service import IndicatorService
from backend.app.services.market_hours import extract_last_bar_date, filter_completed_bars
from backend.app.services.trend_service import TrendService

logger = logging.getLogger(__name__)

_IST = ZoneInfo("Asia/Kolkata")
_ET = ZoneInfo("America/New_York")

ALERTS_DISCLAIMER = (
    "Alerts are checked only while the MarketLens AI server is running and during market hours "
    "(NSE 09:15–15:30 IST; US 09:30–16:00 ET, plus one final check after close). "
    "Notifications may be delayed by the configured check interval. "
    "EDUCATIONAL TOOL ONLY — NOT FINANCIAL ADVICE OR A RECOMMENDATION TO BUY OR SELL."
)


# ── Market Detection & Market-Hours Gating ────────────────────────────────────

def detect_ticker_market(ticker: str) -> str:
    clean = ticker.strip().upper()
    if clean.endswith((".NS", ".BO")) or clean in ("^NSEI", "^BSESN"):
        return "IN"
    return "US"


def should_check_market(
    market: str,
    now_utc: datetime.datetime,
    last_post_close_date: Optional[str] = None,
) -> Tuple[bool, str, str]:
    """
    Pure market-hours check.
    Returns (should_check, reason, local_date_iso).

    Rules:
      - Weekdays (Mon–Fri) only.
      - NSE ("IN"): 09:15–15:30 IST -> (True, "market_open", date)
      - US  ("US"): 09:30–16:00 ET  -> (True, "market_open", date)
      - After close on a weekday: allows ONE final post-close check per local trading day
        when last_post_close_date != today_local_iso -> (True, "post_close_final", date).
      - Otherwise -> (False, "market_closed", date).
    """
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=datetime.timezone.utc)

    if market == "IN":
        local_dt = now_utc.astimezone(_IST)
        open_t = datetime.time(9, 15)
        close_t = datetime.time(15, 30)
    else:
        local_dt = now_utc.astimezone(_ET)
        open_t = datetime.time(9, 30)
        close_t = datetime.time(16, 0)

    local_date_iso = local_dt.date().isoformat()
    # Weekend (Saturday=5, Sunday=6)
    if local_dt.weekday() >= 5:
        return False, "weekend_closed", local_date_iso

    t = local_dt.time()
    if open_t <= t <= close_t:
        return True, "market_open", local_date_iso

    if t > close_t and last_post_close_date != local_date_iso:
        return True, "post_close_final", local_date_iso

    return False, "market_closed", local_date_iso


# ── Pure Alert Evaluator ──────────────────────────────────────────────────────

@dataclass
class AlertEvalResult:
    triggered: bool
    message: str = ""
    trigger_values: Dict[str, Any] = field(default_factory=dict)
    new_state: Dict[str, Any] = field(default_factory=dict)
    data_available: bool = True
    skip_reason: str = ""


def _in_cooldown(
    last_triggered_at: Optional[datetime.datetime],
    cooldown_minutes: int,
    now_utc: datetime.datetime,
) -> bool:
    if not last_triggered_at or cooldown_minutes <= 0:
        return False
    lt = last_triggered_at.replace(tzinfo=datetime.timezone.utc) if last_triggered_at.tzinfo is None else last_triggered_at
    nu = now_utc.replace(tzinfo=datetime.timezone.utc) if now_utc.tzinfo is None else now_utc
    return (nu - lt) < datetime.timedelta(minutes=cooldown_minutes)


def evaluate_alert(
    ticker: str,
    alert_type: str,
    params: Dict[str, Any],
    market_data: Dict[str, Any],
    prev_state: Optional[Dict[str, Any]] = None,
    last_triggered_at: Optional[datetime.datetime] = None,
    cooldown_minutes: int = 60,
    now_utc: Optional[datetime.datetime] = None,
) -> AlertEvalResult:
    """
    Pure, deterministic alert evaluator with zero side effects.

    `market_data` keys:
      price, prev_price, signal_score, rsi_14, sma_50, sma_200,
      prev_sma_50, prev_sma_200, pct_from_52w_high, pct_from_52w_low,
      high_52w, low_52w, latest_bar_date,
      next_earnings_date (ISO YYYY-MM-DD or None),
      next_dividend_date (ISO YYYY-MM-DD or None)
    """
    now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    state = dict(prev_state or {})
    price = market_data.get("price")

    def _finish(
        cond_triggered: bool,
        msg: str,
        vals: Dict[str, Any],
        next_state: Dict[str, Any],
    ) -> AlertEvalResult:
        if not cond_triggered:
            return AlertEvalResult(triggered=False, new_state=next_state)
        if _in_cooldown(last_triggered_at, cooldown_minutes, now):
            return AlertEvalResult(
                triggered=False,
                new_state=next_state,
                skip_reason=f"Suppressed by {cooldown_minutes}m cooldown",
            )
        return AlertEvalResult(
            triggered=True,
            message=msg,
            trigger_values=vals,
            new_state=next_state,
        )

    # 1. Price above
    if alert_type == "price_above":
        if price is None:
            return AlertEvalResult(False, new_state=state, data_available=False, skip_reason="Price unavailable")
        thr = float(params["threshold"])
        curr_met = float(price) >= thr
        prev_met = bool(state.get("condition_met", False))
        next_state = {"last_value": float(price), "condition_met": curr_met}
        triggered = curr_met and not prev_met
        return _finish(
            triggered,
            f"{ticker} price ({price:.2f}) reached/crossed above {thr:.2f}.",
            {"price": round(float(price), 2), "threshold": thr},
            next_state,
        )

    # 2. Price below
    if alert_type == "price_below":
        if price is None:
            return AlertEvalResult(False, new_state=state, data_available=False, skip_reason="Price unavailable")
        thr = float(params["threshold"])
        curr_met = float(price) <= thr
        prev_met = bool(state.get("condition_met", False))
        next_state = {"last_value": float(price), "condition_met": curr_met}
        triggered = curr_met and not prev_met
        return _finish(
            triggered,
            f"{ticker} price ({price:.2f}) reached/crossed below {thr:.2f}.",
            {"price": round(float(price), 2), "threshold": thr},
            next_state,
        )

    # 3. Signal Score crosses threshold (up or down) — evaluated on COMPLETED daily bars
    if alert_type == "signal_score_cross":
        curr = market_data.get("signal_score")
        if curr is None:
            return AlertEvalResult(False, new_state=state, data_available=False, skip_reason="Signal score unavailable")
        curr = float(curr)
        thr = float(params["threshold"])
        direction = params.get("direction", "up")
        bar_date = market_data.get("completed_bar_date") or market_data.get("latest_bar_date")
        date_suffix = f" (based on the close of {bar_date})" if bar_date else ""
        prev_val = state.get("last_value")
        next_state = {"last_value": curr, "bar_date": bar_date}
        if prev_val is None:
            return AlertEvalResult(
                triggered=False,
                new_state=next_state,
                skip_reason="Baseline signal score recorded; waiting for crossing",
            )
        prev_val = float(prev_val)
        crossed = (prev_val <= thr < curr) if direction == "up" else (prev_val >= thr > curr)
        return _finish(
            crossed,
            f"{ticker} Signal Score crossed {direction} through {thr:+.1f} (from {prev_val:+.1f} to {curr:+.1f}){date_suffix}.",
            {
                "previous_signal_score": round(prev_val, 1),
                "signal_score": round(curr, 1),
                "threshold": thr,
                "direction": direction,
                "bar_date": bar_date,
                "evaluation_basis": "completed_daily_bars",
            },
            next_state,
        )

    # 4. RSI crosses overbought / oversold level — evaluated on COMPLETED daily bars
    if alert_type == "rsi_cross":
        curr = market_data.get("rsi_14")
        if curr is None:
            return AlertEvalResult(False, new_state=state, data_available=False, skip_reason="RSI(14) unavailable")
        curr = float(curr)
        level = float(params["level"])
        direction = params.get("direction", "down" if level <= 50 else "up")
        bar_date = market_data.get("completed_bar_date") or market_data.get("latest_bar_date")
        date_suffix = f" (based on the close of {bar_date})" if bar_date else ""
        prev_val = state.get("last_value")
        next_state = {"last_value": curr, "bar_date": bar_date}
        if prev_val is None:
            return AlertEvalResult(
                triggered=False,
                new_state=next_state,
                skip_reason="Baseline RSI(14) recorded; waiting for crossing",
            )
        prev_val = float(prev_val)
        crossed = (prev_val <= level < curr) if direction == "up" else (prev_val >= level > curr)
        return _finish(
            crossed,
            f"{ticker} RSI(14) crossed {direction} through {level:.1f} (from {prev_val:.1f} to {curr:.1f}){date_suffix}.",
            {
                "previous_rsi": round(prev_val, 2),
                "rsi_14": round(curr, 2),
                "level": level,
                "direction": direction,
                "bar_date": bar_date,
                "evaluation_basis": "completed_daily_bars",
            },
            next_state,
        )

    # 5. Golden cross / Death cross (SMA 50 vs SMA 200) — evaluated on COMPLETED daily bars
    if alert_type == "golden_death_cross":
        sma50 = market_data.get("sma_50")
        sma200 = market_data.get("sma_200")
        if sma50 is None or sma200 is None:
            return AlertEvalResult(False, new_state=state, data_available=False, skip_reason="SMA 50/200 unavailable")
        curr_diff = float(sma50) - float(sma200)
        cross_type = params.get("cross_type", "golden_cross")
        bar_date = market_data.get("completed_bar_date") or market_data.get("latest_bar_date")
        date_suffix = f" (based on the close of {bar_date})" if bar_date else ""
        prev_diff = state.get("last_value")
        # If first check and prior bar's SMAs are available, allow detecting a fresh same-day cross
        if prev_diff is None and market_data.get("prev_sma_50") is not None and market_data.get("prev_sma_200") is not None:
            prev_diff = float(market_data["prev_sma_50"]) - float(market_data["prev_sma_200"])

        next_state = {"last_value": round(curr_diff, 4), "bar_date": bar_date}
        if prev_diff is None:
            return AlertEvalResult(False, new_state=next_state, skip_reason="Baseline SMA spread recorded")
        prev_diff = float(prev_diff)
        if cross_type == "golden_cross":
            crossed = prev_diff <= 0 < curr_diff
            label = "Golden Cross (SMA 50 crossed above SMA 200)"
        else:
            crossed = prev_diff >= 0 > curr_diff
            label = "Death Cross (SMA 50 crossed below SMA 200)"
        return _finish(
            crossed,
            f"{ticker} registered a {label}: SMA50={sma50:.2f}, SMA200={sma200:.2f}{date_suffix}.",
            {
                "sma_50": round(float(sma50), 2),
                "sma_200": round(float(sma200), 2),
                "cross_type": cross_type,
                "bar_date": bar_date,
                "evaluation_basis": "completed_daily_bars",
            },
            next_state,
        )

    # 6. Price crosses above/below SMA 50 or 200 — evaluated on COMPLETED daily bars
    if alert_type == "sma_cross":
        period = int(params.get("sma_period", 50))
        direction = params.get("direction", "up")
        sma_key = f"sma_{period}"
        sma_val = market_data.get(sma_key)
        close_for_sma = market_data.get("completed_close", price)
        if close_for_sma is None or sma_val is None:
            return AlertEvalResult(False, new_state=state, data_available=False, skip_reason=f"Price or SMA {period} unavailable")
        bar_date = market_data.get("completed_bar_date") or market_data.get("latest_bar_date")
        date_suffix = f" (based on the close of {bar_date})" if bar_date else ""
        curr_diff = float(close_for_sma) - float(sma_val)
        prev_diff = state.get("last_value")
        next_state = {"last_value": round(curr_diff, 4), "last_price": float(close_for_sma), "last_sma": float(sma_val), "bar_date": bar_date}
        if prev_diff is None:
            return AlertEvalResult(False, new_state=next_state, skip_reason=f"Baseline price vs SMA {period} recorded")
        prev_diff = float(prev_diff)
        crossed = (prev_diff <= 0 < curr_diff) if direction == "up" else (prev_diff >= 0 > curr_diff)
        return _finish(
            crossed,
            f"{ticker} close ({close_for_sma:.2f}) crossed {direction} {'above' if direction == 'up' else 'below'} SMA {period} ({sma_val:.2f}){date_suffix}.",
            {
                "price": round(float(close_for_sma), 2),
                sma_key: round(float(sma_val), 2),
                "sma_period": period,
                "direction": direction,
                "bar_date": bar_date,
                "evaluation_basis": "completed_daily_bars",
            },
            next_state,
        )

    # 7. 52-week high touch
    if alert_type == "week52_high_touch":
        pct_hi = market_data.get("pct_from_52w_high")
        if pct_hi is None or price is None:
            return AlertEvalResult(False, new_state=state, data_available=False, skip_reason="52-week high unavailable")
        tol = float(params.get("tolerance_pct", 1.0))
        curr_met = float(pct_hi) >= -tol
        prev_met = bool(state.get("condition_met", False))
        next_state = {"last_value": float(pct_hi), "condition_met": curr_met}
        triggered = curr_met and not prev_met
        return _finish(
            triggered,
            f"{ticker} ({price:.2f}) is within {tol:.1f}% of its 52-week high ({market_data.get('high_52w')}, {pct_hi:+.2f}%).",
            {"price": round(float(price), 2), "high_52w": market_data.get("high_52w"), "pct_from_52w_high": round(float(pct_hi), 2)},
            next_state,
        )

    # 8. 52-week low touch
    if alert_type == "week52_low_touch":
        pct_lo = market_data.get("pct_from_52w_low")
        if pct_lo is None or price is None:
            return AlertEvalResult(False, new_state=state, data_available=False, skip_reason="52-week low unavailable")
        tol = float(params.get("tolerance_pct", 1.0))
        curr_met = float(pct_lo) <= tol
        prev_met = bool(state.get("condition_met", False))
        next_state = {"last_value": float(pct_lo), "condition_met": curr_met}
        triggered = curr_met and not prev_met
        return _finish(
            triggered,
            f"{ticker} ({price:.2f}) is within {tol:.1f}% of its 52-week low ({market_data.get('low_52w')}, +{pct_lo:.2f}%).",
            {"price": round(float(price), 2), "low_52w": market_data.get("low_52w"), "pct_from_52w_low": round(float(pct_lo), 2)},
            next_state,
        )

    # 9. Earnings / dividend date within N days
    if alert_type == "earnings_dividend_within_days":
        kind = params.get("event_kind", "earnings")
        days_window = int(params.get("days", 7))
        date_key = "next_earnings_date" if kind == "earnings" else "next_dividend_date"
        raw_date = market_data.get(date_key)
        if not raw_date:
            return AlertEvalResult(
                triggered=False,
                new_state={"data_available": False, "last_note": f"Not available from current data source ({kind} date missing)"},
                data_available=False,
                skip_reason=f"Not available from current data source ({kind} date missing)",
            )
        try:
            event_dt = datetime.date.fromisoformat(str(raw_date)[:10])
        except ValueError:
            return AlertEvalResult(False, new_state=state, data_available=False, skip_reason="Unparseable calendar date")

        today = now.date()
        days_until = (event_dt - today).days
        curr_met = 0 <= days_until <= days_window
        last_notified_date = state.get("notified_event_date")
        next_state = {
            "data_available": True,
            "upcoming_date": event_dt.isoformat(),
            "days_until": days_until,
            "notified_event_date": event_dt.isoformat() if (curr_met and last_notified_date != event_dt.isoformat()) else last_notified_date,
        }
        triggered = curr_met and (last_notified_date != event_dt.isoformat())
        return _finish(
            triggered,
            f"{ticker} upcoming {kind} date ({event_dt.isoformat()}) is in {days_until} day(s) (within {days_window}-day window).",
            {"event_kind": kind, "event_date": event_dt.isoformat(), "days_until": days_until},
            next_state,
        )

    return AlertEvalResult(False, new_state=state, data_available=False, skip_reason=f"Unknown alert_type {alert_type}")


# ── Delivery Channels (In-App always; Telegram & Email optional) ──────────────

async def send_telegram_notification(message: str) -> Dict[str, Any]:
    token = settings.TELEGRAM_BOT_TOKEN.strip()
    chat_id = settings.TELEGRAM_CHAT_ID.strip()
    if not token or not chat_id:
        return {"status": "skipped", "reason": "Telegram not configured"}

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, json={"chat_id": chat_id, "text": message})
            if resp.status_code == 200:
                return {"status": "sent"}
            return {"status": "error", "reason": f"HTTP {resp.status_code}"}
    except Exception as exc:
        logger.warning("Telegram alert delivery failed (non-fatal): %s", exc)
        return {"status": "error", "reason": str(exc)}


def _send_email_sync(subject: str, body: str) -> Dict[str, Any]:
    host = settings.SMTP_HOST.strip()
    to_addr = settings.ALERT_EMAIL_TO.strip()
    from_addr = (settings.SMTP_FROM or settings.SMTP_USER).strip()
    if not host or not to_addr or not from_addr:
        return {"status": "skipped", "reason": "Email not configured"}

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, settings.SMTP_PORT, timeout=8) as server:
            server.ehlo()
            if settings.SMTP_PORT == 587:
                server.starttls()
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return {"status": "sent"}
    except Exception as exc:
        logger.warning("SMTP alert delivery failed (non-fatal): %s", exc)
        return {"status": "error", "reason": str(exc)}


async def send_email_notification(subject: str, body: str) -> Dict[str, Any]:
    if not settings.SMTP_HOST.strip() or not settings.ALERT_EMAIL_TO.strip():
        return {"status": "skipped", "reason": "Email not configured"}
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _send_email_sync, subject, body)


# ── Market Data Fetcher for Alerts (Reuses data_service Cache) ────────────────

def _fetch_calendar_dates_sync(ticker: str) -> Tuple[Optional[str], Optional[str]]:
    """Extracts next upcoming earnings date and ex-dividend date from yfinance calendar."""
    today = datetime.date.today()
    next_earnings: Optional[str] = None
    next_dividend: Optional[str] = None
    try:
        cal = yf.Ticker(ticker).calendar
        if isinstance(cal, dict):
            ed_raw = cal.get("Earnings Date")
            ed_list = ed_raw if isinstance(ed_raw, list) else ([ed_raw] if ed_raw else [])
            future_ed = []
            for d in ed_list:
                if isinstance(d, datetime.datetime):
                    d = d.date()
                if isinstance(d, datetime.date) and d >= today:
                    future_ed.append(d)
            if future_ed:
                next_earnings = min(future_ed).isoformat()

            div_raw = cal.get("Ex-Dividend Date") or cal.get("Dividend Date")
            if isinstance(div_raw, datetime.datetime):
                div_raw = div_raw.date()
            if isinstance(div_raw, datetime.date) and div_raw >= today:
                next_dividend = div_raw.isoformat()
    except Exception as exc:
        logger.warning("Calendar fetch failed for %s: %s", ticker, exc)
    return next_earnings, next_dividend


async def fetch_ticker_alert_data(
    ticker: str,
    need_calendar: bool = False,
    now_utc: Optional[datetime.datetime] = None,
) -> Dict[str, Any]:
    """
    Fetches 1Y daily history via cached data_service and computes all alert metrics
    for a single ticker. Called at most ONCE per ticker per check cycle.

    - Live price & 52-week high/low use all bars (including intraday bar).
    - Derived indicator alerts (Signal Score, RSI, Golden/Death Cross, SMA Cross)
      use COMPLETED daily bars only via `filter_completed_bars` so mid-session
      ticks cannot trigger unstable indicator alerts.
    """
    df = await data_service.get_history_df(ticker, range_val="1y", interval="1d")
    if df is None or df.empty or len(df) < 2:
        raise ValueError(f"Insufficient price history for {ticker}")

    clean = df.dropna(subset=["Close"]).copy()
    close = clean["Close"].astype(float)
    high = clean["High"].astype(float) if "High" in clean.columns else close
    low = clean["Low"].astype(float) if "Low" in clean.columns else close

    price = float(close.iloc[-1])
    prev_price = float(close.iloc[-2])
    high_52w = float(high.max())
    low_52w = float(low.min())
    pct_hi = round(((price - high_52w) / high_52w) * 100.0, 2) if high_52w > 0 else None
    pct_lo = round(((price - low_52w) / low_52w) * 100.0, 2) if low_52w > 0 else None
    live_bar_date = extract_last_bar_date(clean)

    # Completed daily bars only for indicator-derived alerts
    completed_df, is_provisional = filter_completed_bars(clean, ticker, now_utc=now_utc)
    if completed_df is None or len(completed_df) < 2:
        completed_df = clean
    comp_close_s = completed_df["Close"].astype(float)
    completed_close = float(comp_close_s.iloc[-1])
    completed_bar_date = extract_last_bar_date(completed_df)

    sma50_s = comp_close_s.rolling(50).mean()
    sma200_s = comp_close_s.rolling(200).mean()
    sma_50 = float(sma50_s.iloc[-1]) if len(comp_close_s) >= 50 and pd.notna(sma50_s.iloc[-1]) else None
    prev_sma_50 = float(sma50_s.iloc[-2]) if len(comp_close_s) >= 51 and pd.notna(sma50_s.iloc[-2]) else None
    sma_200 = float(sma200_s.iloc[-1]) if len(comp_close_s) >= 200 and pd.notna(sma200_s.iloc[-1]) else None
    prev_sma_200 = float(sma200_s.iloc[-2]) if len(comp_close_s) >= 201 and pd.notna(sma200_s.iloc[-2]) else None

    rsi_14: Optional[float] = None
    signal_score: Optional[float] = None
    if len(completed_df) >= 35:
        ind_df = completed_df.copy()
        if "Date" not in ind_df.columns:
            ind_df = ind_df.reset_index()
            first_col = ind_df.columns[0]
            if first_col != "Date":
                ind_df = ind_df.rename(columns={first_col: "Date"})
            ind_df["Date"] = pd.to_datetime(ind_df["Date"]).dt.strftime("%Y-%m-%d")
        snap = IndicatorService.get_summary_snapshot(ind_df)
        if snap.get("rsi_14") is not None and math.isfinite(float(snap["rsi_14"])):
            rsi_14 = round(float(snap["rsi_14"]), 2)
        pats = TrendService.detect_candlestick_patterns(ind_df, lookback=10)
        sig = TrendService.calculate_signal_score(ind_df, snap, pats)
        if sig.get("score") is not None and math.isfinite(float(sig["score"])):
            signal_score = round(float(sig["score"]), 1)

    next_earnings: Optional[str] = None
    next_dividend: Optional[str] = None
    if need_calendar:
        loop = asyncio.get_event_loop()
        next_earnings, next_dividend = await loop.run_in_executor(None, _fetch_calendar_dates_sync, ticker)

    return {
        "price": round(price, 2),
        "prev_price": round(prev_price, 2),
        "completed_close": round(completed_close, 2),
        "completed_bar_date": completed_bar_date,
        "live_bar_date": live_bar_date,
        "is_provisional": is_provisional,
        "signal_score": signal_score,
        "rsi_14": rsi_14,
        "sma_50": round(sma_50, 2) if sma_50 is not None else None,
        "prev_sma_50": round(prev_sma_50, 2) if prev_sma_50 is not None else None,
        "sma_200": round(sma_200, 2) if sma_200 is not None else None,
        "prev_sma_200": round(prev_sma_200, 2) if prev_sma_200 is not None else None,
        "high_52w": round(high_52w, 2),
        "low_52w": round(low_52w, 2),
        "pct_from_52w_high": pct_hi,
        "pct_from_52w_low": pct_lo,
        "next_earnings_date": next_earnings,
        "next_dividend_date": next_dividend,
    }


# ── Helpers for ORM -> Pydantic Serialization ─────────────────────────────────

def _fmt_dt(dt: Optional[datetime.datetime]) -> Optional[str]:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def _alert_to_schema(a: Alert) -> AlertResponse:
    return AlertResponse(
        id=a.id,
        ticker=a.ticker,
        alert_type=a.alert_type,
        params=a.params or {},
        status=a.status,
        cooldown_minutes=a.cooldown_minutes,
        one_shot=bool(a.one_shot),
        last_state=a.last_state,
        note=a.note,
        created_at=_fmt_dt(a.created_at) or "",
        last_checked_at=_fmt_dt(a.last_checked_at),
        last_triggered_at=_fmt_dt(a.last_triggered_at),
    )


def _event_to_schema(e: AlertEvent) -> AlertEventResponse:
    return AlertEventResponse(
        id=e.id,
        alert_id=e.alert_id,
        ticker=e.ticker,
        alert_type=e.alert_type,
        triggered_at=_fmt_dt(e.triggered_at) or "",
        message=e.message,
        trigger_values=e.trigger_values or {},
        read=bool(e.read),
        delivery_status=e.delivery_status or {},
    )


# ── Alert Service & Background Scheduler Singleton ────────────────────────────

class AlertService:
    def __init__(self) -> None:
        self._task: Optional[asyncio.Task] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._last_cycle_at: Optional[datetime.datetime] = None
        self._next_cycle_at: Optional[datetime.datetime] = None
        self._last_cycle_alerts_checked: int = 0
        self._last_cycle_events_created: int = 0
        self._last_cycle_errors: List[AlertTickerError] = []
        self._last_post_close_by_market: Dict[str, str] = {}
        self._last_news_snapshot_date: Optional[str] = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def get_channel_status(self) -> DeliveryChannelStatus:
        return DeliveryChannelStatus(
            in_app=True,
            telegram_configured=bool(settings.TELEGRAM_BOT_TOKEN.strip() and settings.TELEGRAM_CHAT_ID.strip()),
            email_configured=bool(settings.SMTP_HOST.strip() and settings.ALERT_EMAIL_TO.strip()),
        )

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start_scheduler(self) -> None:
        if not settings.ALERTS_SCHEDULER_ENABLED:
            logger.info("Alerts scheduler disabled via ALERTS_SCHEDULER_ENABLED=false.")
            return
        if self.is_running:
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._scheduler_loop())
        logger.info(
            "Alerts background scheduler started (interval=%d min).",
            settings.ALERTS_CHECK_INTERVAL_MINUTES,
        )

    async def stop_scheduler(self) -> None:
        if self._stop_event:
            self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._next_cycle_at = None

    async def _scheduler_loop(self) -> None:
        interval_sec = max(60, settings.ALERTS_CHECK_INTERVAL_MINUTES * 60)
        while self._stop_event and not self._stop_event.is_set():
            next_run = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=interval_sec)
            self._next_cycle_at = next_run.replace(tzinfo=None)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval_sec)
                break
            except asyncio.TimeoutError:
                pass
            except asyncio.CancelledError:
                break

            try:
                await self.run_check_cycle(ignore_market_hours=False)
            except Exception as exc:
                logger.error("Alerts scheduler cycle error (non-fatal): %s", exc, exc_info=True)

            # Once per UTC calendar day, capture real news sentiment snapshots for watchlist & portfolio tickers
            today_utc = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
            if self._last_news_snapshot_date != today_utc:
                try:
                    from backend.app.services.news_trend_service import snapshot_tracked_tickers_daily
                    async with AsyncSessionLocal() as snap_db:
                        await snapshot_tracked_tickers_daily(snap_db)
                    self._last_news_snapshot_date = today_utc
                except Exception as snap_exc:
                    logger.warning("Daily news sentiment snapshot job error (non-fatal): %s", snap_exc)

    # ── CRUD ──────────────────────────────────────────────────────────────────

    async def list_alerts(self, db: AsyncSession, status: Optional[str] = None) -> List[AlertResponse]:
        stmt = select(Alert).order_by(Alert.created_at.desc())
        if status:
            stmt = stmt.where(Alert.status == status)
        res = await db.execute(stmt)
        return [_alert_to_schema(a) for a in res.scalars().all()]

    async def create_alert(self, req: AlertCreateRequest, db: AsyncSession) -> AlertResponse:
        alert = Alert(
            ticker=req.ticker,
            alert_type=req.alert_type,
            params=req.params,
            status="active",
            cooldown_minutes=req.cooldown_minutes,
            one_shot=req.one_shot,
            note=req.note,
            created_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
        )
        db.add(alert)
        await db.commit()
        await db.refresh(alert)
        return _alert_to_schema(alert)

    async def update_alert(self, alert_id: int, req: AlertUpdateRequest, db: AsyncSession) -> Optional[AlertResponse]:
        res = await db.execute(select(Alert).where(Alert.id == alert_id))
        alert = res.scalar_one_or_none()
        if not alert:
            return None
        if req.status is not None:
            alert.status = req.status
            # Re-activating a triggered alert resets condition_met so it can fire again
            if req.status == "active" and isinstance(alert.last_state, dict):
                st = dict(alert.last_state)
                st["condition_met"] = False
                alert.last_state = st
        if req.params is not None:
            alert.params = validate_alert_params(alert.alert_type, req.params)
        if req.cooldown_minutes is not None:
            alert.cooldown_minutes = req.cooldown_minutes
        if req.one_shot is not None:
            alert.one_shot = req.one_shot
        if req.note is not None:
            alert.note = req.note
        await db.commit()
        await db.refresh(alert)
        return _alert_to_schema(alert)

    async def delete_alert(self, alert_id: int, db: AsyncSession) -> bool:
        res = await db.execute(select(Alert).where(Alert.id == alert_id))
        alert = res.scalar_one_or_none()
        if not alert:
            return False
        await db.delete(alert)
        await db.commit()
        return True

    async def list_events(
        self,
        db: AsyncSession,
        unread_only: bool = False,
        page: int = 1,
        page_size: int = 25,
    ) -> AlertEventListResponse:
        unread_res = await db.execute(select(func.count(AlertEvent.id)).where(AlertEvent.read == False))  # noqa: E712
        unread_count = int(unread_res.scalar() or 0)

        count_stmt = select(func.count(AlertEvent.id))
        stmt = select(AlertEvent).order_by(AlertEvent.triggered_at.desc())
        if unread_only:
            count_stmt = count_stmt.where(AlertEvent.read == False)  # noqa: E712
            stmt = stmt.where(AlertEvent.read == False)  # noqa: E712

        total = int((await db.execute(count_stmt)).scalar() or 0)
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        stmt = stmt.offset((page - 1) * page_size).limit(page_size)
        items = [_event_to_schema(e) for e in (await db.execute(stmt)).scalars().all()]

        return AlertEventListResponse(
            items=items,
            total=total,
            unread_count=unread_count,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def mark_event_read(self, event_id: int, db: AsyncSession) -> Optional[AlertEventResponse]:
        res = await db.execute(select(AlertEvent).where(AlertEvent.id == event_id))
        ev = res.scalar_one_or_none()
        if not ev:
            return None
        ev.read = True
        await db.commit()
        await db.refresh(ev)
        return _event_to_schema(ev)

    async def mark_all_events_read(self, db: AsyncSession) -> int:
        res = await db.execute(
            update(AlertEvent).where(AlertEvent.read == False).values(read=True)  # noqa: E712
        )
        await db.commit()
        return int(res.rowcount or 0)

    async def get_status(self, db: AsyncSession) -> AlertSchedulerStatusResponse:
        active_cnt = int(
            (await db.execute(select(func.count(Alert.id)).where(Alert.status == "active"))).scalar() or 0
        )
        unread_cnt = int(
            (await db.execute(select(func.count(AlertEvent.id)).where(AlertEvent.read == False))).scalar() or 0  # noqa: E712
        )
        return AlertSchedulerStatusResponse(
            scheduler_enabled=settings.ALERTS_SCHEDULER_ENABLED,
            scheduler_running=self.is_running,
            check_interval_minutes=settings.ALERTS_CHECK_INTERVAL_MINUTES,
            last_cycle_at=_fmt_dt(self._last_cycle_at),
            next_cycle_at=_fmt_dt(self._next_cycle_at),
            last_cycle_alerts_checked=self._last_cycle_alerts_checked,
            last_cycle_events_created=self._last_cycle_events_created,
            last_cycle_errors=list(self._last_cycle_errors),
            active_alerts_count=active_cnt,
            unread_events_count=unread_cnt,
            channels=self.get_channel_status(),
            market_hours_note="NSE 09:15–15:30 IST; US 09:30–16:00 ET (plus one final check after close).",
            disclaimer=ALERTS_DISCLAIMER,
        )

    # ── Check Cycle Execution (Grouped by Ticker, Failure-Isolated) ───────────

    async def run_check_cycle(
        self,
        ignore_market_hours: bool = False,
        session_factory=AsyncSessionLocal,
        now_utc: Optional[datetime.datetime] = None,
    ) -> AlertCheckNowResponse:
        now = now_utc or datetime.datetime.now(datetime.timezone.utc)
        now_naive = now.replace(tzinfo=None)
        errors: List[AlertTickerError] = []
        created_events: List[AlertEventResponse] = []
        skipped_markets: set = set()
        alerts_checked = 0

        async with session_factory() as db:
            res = await db.execute(select(Alert).where(Alert.status == "active"))
            active_alerts = list(res.scalars().all())

            # Group alerts by ticker so each ticker is fetched at most once
            by_ticker: Dict[str, List[Alert]] = {}
            for a in active_alerts:
                market = detect_ticker_market(a.ticker)
                if not ignore_market_hours:
                    can_check, reason, local_date = should_check_market(
                        market, now, self._last_post_close_by_market.get(market)
                    )
                    if not can_check:
                        skipped_markets.add(f"{market} ({reason})")
                        continue
                    if reason == "post_close_final":
                        self._last_post_close_by_market[market] = local_date
                by_ticker.setdefault(a.ticker, []).append(a)

            for ticker, ticker_alerts in by_ticker.items():
                need_cal = any(a.alert_type == "earnings_dividend_within_days" for a in ticker_alerts)
                try:
                    if now_utc is not None:
                        market_data = await fetch_ticker_alert_data(ticker, need_calendar=need_cal, now_utc=now_utc)
                    else:
                        market_data = await fetch_ticker_alert_data(ticker, need_calendar=need_cal)
                except Exception as exc:
                    logger.warning("Alert cycle: failed to fetch data for %s: %s", ticker, exc)
                    errors.append(AlertTickerError(ticker=ticker, reason=str(exc)))
                    continue

                for alert in ticker_alerts:
                    alerts_checked += 1
                    try:
                        eval_res = evaluate_alert(
                            ticker=alert.ticker,
                            alert_type=alert.alert_type,
                            params=alert.params or {},
                            market_data=market_data,
                            prev_state=alert.last_state,
                            last_triggered_at=alert.last_triggered_at,
                            cooldown_minutes=alert.cooldown_minutes,
                            now_utc=now,
                        )
                    except Exception as exc:
                        logger.warning("Alert evaluation error on alert %d (%s): %s", alert.id, alert.ticker, exc)
                        errors.append(AlertTickerError(ticker=alert.ticker, reason=f"Alert #{alert.id}: {exc}"))
                        continue

                    alert.last_state = eval_res.new_state
                    alert.last_checked_at = now_naive

                    if eval_res.triggered:
                        alert.last_triggered_at = now_naive
                        if alert.one_shot:
                            alert.status = "triggered"

                        event = AlertEvent(
                            alert_id=alert.id,
                            ticker=alert.ticker,
                            alert_type=alert.alert_type,
                            triggered_at=now_naive,
                            message=eval_res.message,
                            trigger_values=eval_res.trigger_values,
                            read=False,
                            delivery_status={"in_app": "saved"},
                        )
                        db.add(event)
                        await db.flush()

                        # Optional external delivery — never blocks saving the in-app event
                        tg_status = await send_telegram_notification(
                            f"[MarketLens AI Alert] {eval_res.message}\n(Educational tool only — not financial advice)"
                        )
                        email_status = await send_email_notification(
                            subject=f"MarketLens AI Alert: {alert.ticker}",
                            body=f"{eval_res.message}\n\nEducational tool only — not financial advice.",
                        )
                        event.delivery_status = {
                            "in_app": "saved",
                            "telegram": tg_status,
                            "email": email_status,
                        }
                        created_events.append(_event_to_schema(event))

            await db.commit()

        self._last_cycle_at = now_naive
        self._last_cycle_alerts_checked = alerts_checked
        self._last_cycle_events_created = len(created_events)
        self._last_cycle_errors = errors

        return AlertCheckNowResponse(
            checked_at=now_naive.strftime("%Y-%m-%dT%H:%M:%SZ"),
            alerts_checked=alerts_checked,
            events_created=len(created_events),
            skipped_closed_markets=sorted(skipped_markets),
            errors=errors,
            events=created_events,
        )


alert_service = AlertService()
