"""
Sector heatmap service.

Fetches 1M / 3M / 6M / 1Y performance for Indian sector indices and
US sector ETFs from yfinance.  Each ticker is validated; missing or
stale data is surfaced as null rather than silently dropped.

Performance formula:  ((last_close - first_close) / first_close) * 100
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Dict, Any

import yfinance as yf
import pandas as pd

logger = logging.getLogger(__name__)

_SECTOR_INDEX_PATH = Path(__file__).parent.parent / "data" / "sector_indices.json"
_PERIODS: Dict[str, str] = {
    "1M": "1mo",
    "3M": "3mo",
    "6M": "6mo",
    "1Y": "1y",
}


def _load_index_config() -> dict:
    try:
        with open(_SECTOR_INDEX_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as exc:
        logger.error("Failed to load sector_indices.json: %s", exc)
        return {"india": [], "us": []}


_INDEX_CONFIG: dict = _load_index_config()


def _safe_pct_return(ticker: str, period_yf: str) -> Optional[float]:
    """
    Returns the percentage price return for *ticker* over *period_yf*.
    Returns None on any error or if fewer than 2 bars are available.
    """
    try:
        df: pd.DataFrame = yf.download(
            ticker,
            period=period_yf,
            interval="1d",
            progress=False,
            auto_adjust=True,
            multi_level_index=False,
        )
        if df is None or df.empty or len(df) < 2:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            closes = df["Close"].iloc[:, 0].dropna()
        else:
            col = "Close" if "Close" in df.columns else df.columns[0]
            closes = df[col].dropna()
        if len(closes) < 2:
            return None
        first = float(closes.iloc[0])
        last = float(closes.iloc[-1])
        if first == 0 or pd.isna(first) or pd.isna(last):
            return None
        ret = round((last - first) / first * 100, 2)
        return None if pd.isna(ret) else ret
    except Exception as exc:
        logger.warning("heatmap: failed to fetch %s/%s: %s", ticker, period_yf, exc)
        return None


def _fetch_sector_row(entry: dict) -> dict:
    """
    Builds one heatmap row for a single sector index / ETF.
    Returns None values for periods that could not be fetched.
    """
    ticker = entry["ticker"]
    label = entry["label"]
    sector = entry.get("sector", "")
    returns: Dict[str, Optional[float]] = {}

    for label_key, yf_period in _PERIODS.items():
        returns[label_key] = _safe_pct_return(ticker, yf_period)

    return {
        "ticker": ticker,
        "label": label,
        "sector": sector,
        "returns": returns,
        # True when at least one period returned data
        "has_data": any(v is not None for v in returns.values()),
    }


async def _fetch_sector_row_async(entry: dict) -> dict:
    """Runs the blocking yfinance call in the event loop's thread pool."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _fetch_sector_row, entry)


async def get_sector_heatmap() -> dict:
    """
    Returns the full sector heatmap payload.

    ``last_refreshed`` is an ISO-8601 UTC timestamp.
    Rows with no data at all are included with has_data=False so the
    frontend can display a "Not available" state rather than silently drop.
    """
    india_entries = _INDEX_CONFIG.get("india", [])
    us_entries = _INDEX_CONFIG.get("us", [])

    india_tasks = [_fetch_sector_row_async(e) for e in india_entries]
    us_tasks = [_fetch_sector_row_async(e) for e in us_entries]

    india_rows, us_rows = await asyncio.gather(
        asyncio.gather(*india_tasks),
        asyncio.gather(*us_tasks),
    )

    return {
        "india": list(india_rows),
        "us": list(us_rows),
        "last_refreshed": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "disclaimer": (
            "Sector index returns are computed from daily closing prices sourced via yfinance. "
            "Values are approximate due to data-provider rounding and holiday calendars. "
            "EDUCATIONAL TOOL ONLY — NOT INVESTMENT ADVICE."
        ),
    }
