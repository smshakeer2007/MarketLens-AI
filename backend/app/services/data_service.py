import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.db.models import CachedPriceData
from backend.app.providers.base import BaseDataProvider
from backend.app.providers.yfinance_provider import YFinanceProvider

logger = logging.getLogger(__name__)


def _iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DataService:
    """Orchestrates data fetching, caching, stale-cache fallback, and provider telemetry."""

    def __init__(self, provider: Optional[BaseDataProvider] = None):
        self.provider = provider or YFinanceProvider()
        self._memory_cache: Dict[str, Dict[str, Any]] = {}
        self._info_cache: Dict[str, Dict[str, Any]] = {}
        self._inflight_history: Dict[str, asyncio.Future] = {}
        self._inflight_info: Dict[str, asyncio.Future] = {}

        # Provider & cache telemetry for /admin/status
        self.cache_hits: int = 0
        self.cache_misses: int = 0
        self.provider_success_count: int = 0
        self.provider_error_count: int = 0
        self.last_success_at: Optional[str] = None
        self.last_error_at: Optional[str] = None
        self.last_error_message: Optional[str] = None

    def _record_success(self) -> None:
        self.provider_success_count += 1
        self.last_success_at = _iso_utc(datetime.now(timezone.utc))

    def _record_error(self, exc: Exception) -> None:
        self.provider_error_count += 1
        self.last_error_at = _iso_utc(datetime.now(timezone.utc))
        self.last_error_message = str(exc)[:200]

    def get_provider_health(self) -> Dict[str, Any]:
        total = self.cache_hits + self.cache_misses
        hit_rate = round((self.cache_hits / total) * 100.0, 1) if total > 0 else None
        return {
            "provider": type(self.provider).__name__,
            "status": "degraded" if (self.provider_error_count > 0 and self.last_error_at and (not self.last_success_at or self.last_error_at > self.last_success_at)) else "healthy",
            "last_success_at": self.last_success_at,
            "last_error_at": self.last_error_at,
            "last_error_message": self.last_error_message,
            "success_count": self.provider_success_count,
            "error_count": self.provider_error_count,
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "cache_hit_rate_pct": hit_rate,
            "memory_cache_entries": len(self._memory_cache) + len(self._info_cache),
        }

    def _get_cache_key(self, ticker: str, range_val: str, interval: str) -> str:
        return f"{ticker.upper()}:{range_val.lower()}:{interval.lower()}"

    async def get_history_df(
        self,
        ticker: str,
        range_val: str = "1y",
        interval: str = "1d",
        db: Optional[AsyncSession] = None,
    ) -> pd.DataFrame:
        cache_key = self._get_cache_key(ticker, range_val, interval)
        now = datetime.utcnow()
        is_short_term = range_val.lower() in ["1d", "5d", "1m", "3m"] or interval.lower() in ["1m", "5m", "15m", "1h"]
        memory_ttl = 30 if is_short_term else settings.CACHE_EXPIRATION_SECONDS

        # 1. Check fresh in-memory cache
        expired_mem_entry: Optional[Dict[str, Any]] = None
        if cache_key in self._memory_cache:
            entry = self._memory_cache[cache_key]
            if now - entry["timestamp"] < timedelta(seconds=memory_ttl):
                self.cache_hits += 1
                out = entry["df"].copy()
                out.attrs["is_stale"] = False
                out.attrs["as_of"] = _iso_utc(entry["timestamp"])
                return out
            expired_mem_entry = entry

        # 2. Check fresh DB cache if DB session provided
        expired_db_row: Optional[CachedPriceData] = None
        if db:
            try:
                stmt = select(CachedPriceData).where(
                    and_(
                        CachedPriceData.ticker == ticker.upper(),
                        CachedPriceData.range_param == range_val.lower(),
                        CachedPriceData.interval_param == interval.lower(),
                    )
                )
                res = await db.execute(stmt)
                cached_row = res.scalars().first()
                if cached_row and cached_row.updated_at:
                    ttl_seconds = settings.HISTORICAL_CACHE_EXPIRATION_SECONDS if range_val in ["1y", "5y", "max"] else settings.CACHE_EXPIRATION_SECONDS
                    if now - cached_row.updated_at < timedelta(seconds=ttl_seconds):
                        self.cache_hits += 1
                        df = pd.DataFrame(cached_row.data)
                        df["Date"] = pd.to_datetime(df["Date"])
                        self._memory_cache[cache_key] = {"df": df, "timestamp": cached_row.updated_at}
                        out = df.copy()
                        out.attrs["is_stale"] = False
                        out.attrs["as_of"] = _iso_utc(cached_row.updated_at)
                        return out
                    expired_db_row = cached_row
            except Exception as e:
                logger.warning("Error querying price cache: %s", e)

        self.cache_misses += 1

        # 3. Coalesce concurrent identical history fetches (singleflight) with bounded timeout
        inflight = self._inflight_history.get(cache_key)
        if inflight is not None and not inflight.done():
            df = (await asyncio.shield(inflight)).copy()
            df.attrs["is_stale"] = False
            df.attrs["as_of"] = _iso_utc(datetime.utcnow())
            return df

        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        fut.add_done_callback(lambda f: f.exception() if not f.cancelled() else None)
        self._inflight_history[cache_key] = fut

        try:
            if settings.ENVIRONMENT.lower() != "production" and os.getenv("MARKETLENS_TEST_FORCE_PROVIDER_ERROR") == "1":
                raise RuntimeError("Simulated provider failure (test hook)")
            df = await asyncio.wait_for(self.provider.get_history(ticker, range_val, interval), timeout=15.0)
            self._record_success()
            if not fut.done():
                fut.set_result(df)
        except Exception as exc:
            if not fut.done():
                fut.set_exception(exc)
            self._record_error(exc)
            logger.warning("Provider get_history failed for %s (%s); checking stale cache", ticker, exc)
            if expired_mem_entry is not None:
                stale_df = expired_mem_entry["df"].copy()
                stale_df.attrs["is_stale"] = True
                stale_df.attrs["as_of"] = _iso_utc(expired_mem_entry["timestamp"])
                return stale_df
            if expired_db_row is not None and expired_db_row.data:
                stale_df = pd.DataFrame(expired_db_row.data)
                stale_df["Date"] = pd.to_datetime(stale_df["Date"])
                stale_df.attrs["is_stale"] = True
                stale_df.attrs["as_of"] = _iso_utc(expired_db_row.updated_at)
                return stale_df
            raise
        finally:
            if self._inflight_history.get(cache_key) is fut:
                self._inflight_history.pop(cache_key, None)

        # 4. Save to in-memory cache
        self._memory_cache[cache_key] = {"df": df, "timestamp": now}
        df.attrs["is_stale"] = False
        df.attrs["as_of"] = _iso_utc(now)

        # 5. Save to DB cache asynchronously if available
        if db:
            try:
                export_df = df.copy()
                export_df["Date"] = export_df["Date"].dt.strftime("%Y-%m-%d %H:%M:%S")
                json_data = export_df.to_dict(orient="records")

                stmt = select(CachedPriceData).where(
                    and_(
                        CachedPriceData.ticker == ticker.upper(),
                        CachedPriceData.range_param == range_val.lower(),
                        CachedPriceData.interval_param == interval.lower(),
                    )
                )
                res = await db.execute(stmt)
                cached_row = res.scalars().first()
                if cached_row:
                    cached_row.data = json_data
                    cached_row.updated_at = now
                else:
                    db.add(
                        CachedPriceData(
                            ticker=ticker.upper(),
                            range_param=range_val.lower(),
                            interval_param=interval.lower(),
                            data=json_data,
                            updated_at=now,
                        )
                    )
                await db.commit()
            except Exception as e:
                logger.warning("Failed to persist cache in DB: %s", e)

        return df

    async def get_ticker_info(self, ticker: str) -> Dict[str, Any]:
        key = ticker.strip().upper()
        now = datetime.utcnow()
        cached = self._info_cache.get(key)
        if cached and (now - cached["timestamp"]) < timedelta(seconds=180):
            self.cache_hits += 1
            res = dict(cached["data"])
            res["is_stale"] = False
            res["as_of"] = _iso_utc(cached["timestamp"])
            return res

        self.cache_misses += 1
        inflight = self._inflight_info.get(key)
        if inflight is not None and not inflight.done():
            data = await asyncio.shield(inflight)
            res = dict(data)
            res["is_stale"] = False
            res["as_of"] = _iso_utc(datetime.utcnow())
            return res

        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        fut.add_done_callback(lambda f: f.exception() if not f.cancelled() else None)
        self._inflight_info[key] = fut

        try:
            if settings.ENVIRONMENT.lower() != "production" and os.getenv("MARKETLENS_TEST_FORCE_PROVIDER_ERROR") == "1":
                raise RuntimeError("Simulated provider failure (test hook)")
            data = await asyncio.wait_for(self.provider.get_ticker_info(ticker), timeout=15.0)
            self._record_success()
            if not fut.done():
                fut.set_result(data)
            self._info_cache[key] = {"data": dict(data), "timestamp": now}
            res = dict(data)
            res["is_stale"] = False
            res["as_of"] = _iso_utc(now)
            return res
        except Exception as exc:
            if not fut.done():
                fut.set_exception(exc)
            self._record_error(exc)
            logger.warning("Provider get_ticker_info failed for %s (%s); checking stale cache", ticker, exc)
            if cached is not None:
                res = dict(cached["data"])
                res["is_stale"] = True
                res["as_of"] = _iso_utc(cached["timestamp"])
                return res
            raise
        finally:
            if self._inflight_info.get(key) is fut:
                self._inflight_info.pop(key, None)

    async def search_tickers(self, query: str) -> List[Dict[str, Any]]:
        try:
            res = await self.provider.search_tickers(query)
            self._record_success()
            return res
        except Exception as exc:
            self._record_error(exc)
            raise

    async def get_news(self, ticker: str, limit: int = 10) -> List[Dict[str, Any]]:
        try:
            res = await self.provider.get_news(ticker, limit)
            self._record_success()
            return res
        except Exception as exc:
            self._record_error(exc)
            raise

    async def get_financial_statements(self, ticker: str) -> Dict[str, Any]:
        cache_key = f"FUNDAMENTALS:{ticker.strip().upper()}"
        now = datetime.utcnow()
        ttl_seconds = 86400  # 24 hours

        if cache_key in self._memory_cache:
            entry = self._memory_cache[cache_key]
            if now - entry["timestamp"] < timedelta(seconds=ttl_seconds):
                self.cache_hits += 1
                cached_res = entry["data"].copy()
                ts_iso = _iso_utc(entry["timestamp"])
                cached_res["last_refreshed"] = ts_iso
                cached_res["as_of"] = ts_iso
                cached_res["is_stale"] = False
                return cached_res

        self.cache_misses += 1
        try:
            data = await self.provider.get_financial_statements(ticker)
            self._record_success()
            self._memory_cache[cache_key] = {"data": data, "timestamp": now}
            ts_iso = _iso_utc(now)
            res = data.copy()
            res["last_refreshed"] = ts_iso
            res["as_of"] = ts_iso
            res["is_stale"] = False
            return res
        except Exception as exc:
            self._record_error(exc)
            logger.error("Error fetching financial statements for %s: %s", ticker, exc)
            if cache_key in self._memory_cache:
                entry = self._memory_cache[cache_key]
                cached_res = entry["data"].copy()
                ts_iso = _iso_utc(entry["timestamp"])
                cached_res["last_refreshed"] = ts_iso
                cached_res["as_of"] = ts_iso
                cached_res["is_stale"] = True
                return cached_res
            ts_iso = _iso_utc(now)
            return {
                "ticker": ticker.upper(),
                "info": {},
                "financials": {},
                "quarterly_financials": {},
                "balance_sheet": {},
                "quarterly_balance_sheet": {},
                "cashflow": {},
                "quarterly_cashflow": {},
                "last_refreshed": ts_iso,
                "as_of": ts_iso,
                "is_stale": True,
            }


data_service = DataService()
