import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import List, Dict, Any
import pandas as pd
import yfinance as yf
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from backend.app.providers.base import BaseDataProvider

logger = logging.getLogger(__name__)

# Pre-seeded popular tickers for instantaneous search response & autocomplete
POPULAR_TICKERS = [
    # US Equities & Indices
    {"ticker": "AAPL", "name": "Apple Inc.", "exchange": "NASDAQ", "category": "US"},
    {"ticker": "MSFT", "name": "Microsoft Corporation", "exchange": "NASDAQ", "category": "US"},
    {"ticker": "GOOGL", "name": "Alphabet Inc.", "exchange": "NASDAQ", "category": "US"},
    {"ticker": "AMZN", "name": "Amazon.com Inc.", "exchange": "NASDAQ", "category": "US"},
    {"ticker": "NVDA", "name": "NVIDIA Corporation", "exchange": "NASDAQ", "category": "US"},
    {"ticker": "TSLA", "name": "Tesla, Inc.", "exchange": "NASDAQ", "category": "US"},
    {"ticker": "META", "name": "Meta Platforms, Inc.", "exchange": "NASDAQ", "category": "US"},
    {"ticker": "SPY", "name": "SPDR S&P 500 ETF Trust", "exchange": "NYSE", "category": "Index ETF"},
    {"ticker": "QQQ", "name": "Invesco QQQ Trust", "exchange": "NASDAQ", "category": "Index ETF"},

    # Indian Equities & Indices
    {"ticker": "RELIANCE.NS", "name": "Reliance Industries Limited", "exchange": "NSE", "category": "India"},
    {"ticker": "TCS.NS", "name": "Tata Consultancy Services", "exchange": "NSE", "category": "India"},
    {"ticker": "INFY.NS", "name": "Infosys Limited", "exchange": "NSE", "category": "India"},
    {"ticker": "HDFCBANK.NS", "name": "HDFC Bank Limited", "exchange": "NSE", "category": "India"},
    {"ticker": "ICICIBANK.NS", "name": "ICICI Bank Limited", "exchange": "NSE", "category": "India"},
    {"ticker": "TATAMOTORS.NS", "name": "Tata Motors Limited", "exchange": "NSE", "category": "India"},
    {"ticker": "SBIN.NS", "name": "State Bank of India", "exchange": "NSE", "category": "India"},
    {"ticker": "^NSEI", "name": "NIFTY 50", "exchange": "NSE", "category": "Index"},
    {"ticker": "^BSESN", "name": "S&P BSE SENSEX", "exchange": "BSE", "category": "Index"},

    # Crypto / Commodities
    {"ticker": "BTC-USD", "name": "Bitcoin USD", "exchange": "Crypto", "category": "Crypto"},
    {"ticker": "ETH-USD", "name": "Ethereum USD", "exchange": "Crypto", "category": "Crypto"},
]

RANGE_MAPPING = {
    "1d": "1d",
    "5d": "5d",
    "1m": "1mo",
    "1mo": "1mo",
    "3m": "3mo",
    "3mo": "3mo",
    "6m": "6mo",
    "6mo": "6mo",
    "1y": "1y",
    "2y": "2y",
    "3y": "3y",
    "5y": "5y",
    "max": "max",
    "ytd": "ytd"
}

class YFinanceProvider(BaseDataProvider):
    """Yahoo Finance API Data Provider implementation with resilience and backoff."""

    @staticmethod
    def _normalize_ticker(ticker: str) -> str:
        t = ticker.strip().upper()
        # Common aliases
        if t == "NIFTY" or t == "NIFTY50":
            return "^NSEI"
        if t == "SENSEX":
            return "^BSESN"
        return t

    @classmethod
    def _get_fallback_candidates(cls, ticker: str) -> List[str]:
        """
        Generate candidate alternate tickers for exchange fallback.
        E.g., Indian BSE (.BO) symbols frequently have incomplete bars on Yahoo Finance,
        whereas the NSE (.NS) counterpart has complete historical data.
        """
        t = ticker.strip().upper()
        candidates = []
        if t.endswith(".BO"):
            base = t[:-3]
            candidates.append(f"{base}.NS")
            candidates.append(base)
        elif t.endswith(".NS"):
            base = t[:-3]
            candidates.append(f"{base}.BO")
            candidates.append(base)
        elif not t.startswith("^") and "-" not in t and "." not in t:
            # Default lookup for bare Indian/US tickers: prefer NSE, then BSE
            candidates.append(f"{t}.NS")
            candidates.append(f"{t}.BO")
        return candidates

    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=2),
        retry=retry_if_exception_type(Exception),
        reraise=True
    )
    def _fetch_history_sync(self, ticker: str, range_val: str, interval: str) -> pd.DataFrame:
        clean_ticker = self._normalize_ticker(ticker)
        mapped_period = RANGE_MAPPING.get(range_val.lower(), "1y")

        # Check if intraday interval needs constrained range
        if interval in ["1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h"] and mapped_period in ["1y", "5y", "max"]:
            mapped_period = "1mo"

        df = pd.DataFrame()
        try:
            ticker_obj = yf.Ticker(clean_ticker)
            df = ticker_obj.history(period=mapped_period, interval=interval, auto_adjust=True)
        except Exception as e:
            logger.warning(f"Initial history fetch failed for {clean_ticker}: {e}")

        # Fallback if empty OR if insufficient bars for technical indicators (< 20 bars)
        # Indian BSE (.BO) tickers frequently return only 1 bar or 0 bars on Yahoo Finance
        if df.empty or len(df) < 20:
            for alt_ticker in self._get_fallback_candidates(clean_ticker):
                try:
                    alt_obj = yf.Ticker(alt_ticker)
                    alt_df = alt_obj.history(period=mapped_period, interval=interval, auto_adjust=True)
                    if not alt_df.empty and len(alt_df) > len(df):
                        df = alt_df
                        clean_ticker = alt_ticker
                        logger.info(f"Fell back from {ticker} to {alt_ticker} ({len(df)} bars)")
                        if len(df) >= 20:
                            break
                except Exception as e:
                    logger.debug(f"Candidate {alt_ticker} fallback failed: {e}")

        if df.empty:
            raise ValueError(f"No price history found for ticker '{ticker}'")

        df = df.reset_index()
        # Standardize date column
        date_col = "Date" if "Date" in df.columns else "Datetime"
        if date_col in df.columns:
            df["Date"] = pd.to_datetime(df[date_col]).dt.tz_localize(None)
            if date_col != "Date":
                df.drop(columns=[date_col], inplace=True)

        # Ensure required columns
        for col in ["Open", "High", "Low", "Close", "Volume"]:
            if col not in df.columns:
                raise ValueError(f"Missing required price column: {col}")

        # Drop any remaining unneeded columns like Dividends, Stock Splits
        cols_to_keep = ["Date", "Open", "High", "Low", "Close", "Volume"]
        df = df[cols_to_keep].dropna().sort_values("Date").reset_index(drop=True)
        return df

    async def get_history(
        self,
        ticker: str,
        range_val: str = "1y",
        interval: str = "1d"
    ) -> pd.DataFrame:
        return await asyncio.to_thread(self._fetch_history_sync, ticker, range_val, interval)

    def _fetch_ticker_info_sync(self, ticker: str) -> Dict[str, Any]:
        clean_ticker = self._normalize_ticker(ticker)
        t = yf.Ticker(clean_ticker)

        # Fast info provides reliable, lightweight price & range stats
        fast = getattr(t, "fast_info", None)
        info: Dict[str, Any] = {}

        # t.info calls Yahoo quoteSummary which can hang/rate-limit on cloud IPs; cap at 4s
        def _load_extended_info() -> Dict[str, Any]:
            return t.info or {}

        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(_load_extended_info)
            try:
                info = fut.result(timeout=4.0)
            except FuturesTimeoutError:
                logger.warning(f"Timed out loading extended info for {clean_ticker}; using fast_info")
            except Exception as e:
                logger.warning(f"Could not load extended info for {clean_ticker}: {e}")

        # Aggregate reliable metrics
        last_price = None
        prev_close = None
        market_cap = None
        year_high = None
        year_low = None
        currency = "USD"

        if fast:
            try:
                last_price = getattr(fast, "last_price", None)
                prev_close = getattr(fast, "previous_close", None)
                market_cap = getattr(fast, "market_cap", None)
                year_high = getattr(fast, "year_high", None)
                year_low = getattr(fast, "year_low", None)
                currency = getattr(fast, "currency", "USD")
            except Exception as e:
                logger.debug(f"fast_info lookup failed for {clean_ticker}: {e}")

        # Fallback to info dict
        if last_price is None:
            last_price = info.get("currentPrice") or info.get("regularMarketPrice")
        if prev_close is None:
            prev_close = info.get("regularMarketPreviousClose") or info.get("previousClose")
        if market_cap is None:
            market_cap = info.get("marketCap")
        if year_high is None:
            year_high = info.get("fiftyTwoWeekHigh")
        if year_low is None:
            year_low = info.get("fiftyTwoWeekLow")
        if not currency or currency == "USD":
            currency = info.get("currency", "USD")

        # Fallback to alternative exchange ONLY if price is missing (do not retry just because extended info timed out)
        if last_price is None:
            for alt_ticker in self._get_fallback_candidates(clean_ticker):
                try:
                    alt_t = yf.Ticker(alt_ticker)
                    alt_fast = getattr(alt_t, "fast_info", None)
                    alt_price = getattr(alt_fast, "last_price", None) if alt_fast else None
                    alt_info: Dict[str, Any] = {}
                    if alt_price is None:
                        alt_info = alt_t.info or {}
                        alt_price = alt_info.get("currentPrice") or alt_info.get("regularMarketPrice")
                    if alt_price is not None:
                        last_price = alt_price
                        clean_ticker = alt_ticker
                        if prev_close is None:
                            prev_close = getattr(alt_fast, "previous_close", None) if alt_fast else (alt_info.get("regularMarketPreviousClose") or alt_info.get("previousClose"))
                        if market_cap is None:
                            market_cap = getattr(alt_fast, "market_cap", None) if alt_fast else alt_info.get("marketCap")
                        if year_high is None:
                            year_high = getattr(alt_fast, "year_high", None) if alt_fast else alt_info.get("fiftyTwoWeekHigh")
                        if year_low is None:
                            year_low = getattr(alt_fast, "year_low", None) if alt_fast else alt_info.get("fiftyTwoWeekLow")
                        if not currency or currency == "USD":
                            currency = getattr(alt_fast, "currency", None) if alt_fast else alt_info.get("currency", "INR")
                        if alt_info:
                            info = alt_info
                        break
                except Exception:
                    pass

        # Change & Change %
        change = 0.0
        change_percent = 0.0
        if last_price and prev_close and prev_close > 0:
            change = last_price - prev_close
            change_percent = (change / prev_close) * 100

        name = info.get("shortName") or info.get("longName") or clean_ticker

        # Proper exchange assignment
        if clean_ticker.endswith(".NS"):
            exchange = "NSE"
            currency = "INR"
        elif clean_ticker.endswith(".BO"):
            exchange = "BSE"
            currency = "INR"
        else:
            exchange = info.get("exchange") or "US"

        return {
            "ticker": clean_ticker,
            "name": name,
            "exchange": exchange,
            "currency": currency,
            "current_price": round(float(last_price), 2) if last_price is not None else None,
            "previous_close": round(float(prev_close), 2) if prev_close is not None else None,
            "change": round(float(change), 2),
            "change_percent": round(float(change_percent), 2),
            "market_cap": market_cap,
            "fifty_two_week_high": round(float(year_high), 2) if year_high is not None else None,
            "fifty_two_week_low": round(float(year_low), 2) if year_low is not None else None,
            "volume": info.get("regularMarketVolume") or info.get("volume"),
            "average_volume": info.get("averageVolume") or info.get("averageDailyVolume10Day"),
            "sector": info.get("sector", "N/A"),
            "industry": info.get("industry", "N/A"),
            "description": info.get("longBusinessSummary", ""),
        }

    async def get_ticker_info(self, ticker: str) -> Dict[str, Any]:
        return await asyncio.to_thread(self._fetch_ticker_info_sync, ticker)

    def _search_tickers_sync(self, query: str) -> List[Dict[str, Any]]:
        q = query.strip().upper()
        results = []

        # 1. Match from our curated popular list first
        for item in POPULAR_TICKERS:
            if q in item["ticker"].upper() or q in item["name"].upper():
                results.append(item.copy())

        # 2. Query yf.Search if query length >= 2
        if len(q) >= 2:
            try:
                search_obj = yf.Search(query, max_results=6)
                if hasattr(search_obj, "quotes") and search_obj.quotes:
                    for quote in search_obj.quotes:
                        symbol = quote.get("symbol", "")
                        if not any(r["ticker"] == symbol for r in results):
                            exch = quote.get("exchange", "Unknown")
                            if symbol.endswith(".NS"):
                                exch = "NSE"
                            elif symbol.endswith(".BO"):
                                exch = "BSE"

                            results.append({
                                "ticker": symbol,
                                "name": quote.get("shortname") or quote.get("longname") or symbol,
                                "exchange": exch,
                                "category": quote.get("quoteType", "EQUITY")
                            })
            except Exception as e:
                logger.warning(f"Yahoo Search query failed: {e}")

        # Prioritize .NS (NSE) above .BO (BSE) because NSE has complete historical bar data on Yahoo Finance
        def _sort_key(item: Dict[str, Any]) -> int:
            sym = item.get("ticker", "").upper()
            if sym.endswith(".NS"):
                return 0
            if sym.startswith("^"):
                return 1
            if not sym.endswith(".BO"):
                return 2
            return 3  # .BO ranked last among matches

        results.sort(key=_sort_key)

        # Limit to top 10 unique suggestions
        seen = set()
        deduped = []
        for r in results:
            if r["ticker"] not in seen:
                seen.add(r["ticker"])
                deduped.append(r)
        return deduped[:10]

    async def search_tickers(self, query: str) -> List[Dict[str, Any]]:
        return await asyncio.to_thread(self._search_tickers_sync, query)

    def _get_news_sync(self, ticker: str, limit: int = 10) -> List[Dict[str, Any]]:
        clean_ticker = self._normalize_ticker(ticker)
        t = yf.Ticker(clean_ticker)
        articles = []
        try:
            news_items = t.news or []
            for item in news_items[:limit]:
                # yfinance news schema can vary: 'content' or direct keys
                title = item.get("title", "")
                link = item.get("link", "")
                pub_time = item.get("providerPublishTime", 0)
                publisher = item.get("publisher", "Financial News")
                if not title and "content" in item:
                    c = item["content"]
                    title = c.get("title", "")
                    link = c.get("canonicalUrl", {}).get("url", "")
                    publisher = c.get("provider", {}).get("displayName", "Financial News")

                if title:
                    articles.append({
                        "title": title,
                        "link": link,
                        "publisher": publisher,
                        "publish_time": pub_time
                    })
        except Exception as e:
            logger.warning(f"Failed to fetch news for {clean_ticker}: {e}")
        return articles

    async def get_news(self, ticker: str, limit: int = 10) -> List[Dict[str, Any]]:
        return await asyncio.to_thread(self._get_news_sync, ticker, limit)

    def _fetch_financial_statements_sync(self, ticker: str) -> Dict[str, Any]:
        clean_ticker = self._normalize_ticker(ticker)
        candidates = [clean_ticker] + self._get_fallback_candidates(clean_ticker)

        t = None
        info = {}
        for sym in candidates:
            try:
                candidate_t = yf.Ticker(sym)
                c_info = candidate_t.info or {}
                if c_info.get("symbol") or c_info.get("shortName"):
                    t = candidate_t
                    clean_ticker = sym
                    info = c_info
                    break
            except Exception:
                continue

        if t is None:
            t = yf.Ticker(clean_ticker)
            info = t.info or {}

        def _safe_df_to_dict(df):
            if df is None or not isinstance(df, pd.DataFrame) or df.empty:
                return {}
            try:
                formatted_cols = [c.strftime("%Y-%m-%d") if hasattr(c, "strftime") else str(c)[:10] for c in df.columns]
                res = {}
                for idx, row in df.iterrows():
                    metric_name = str(idx)
                    row_vals = {}
                    for col_name, val in zip(formatted_cols, row.values):
                        if pd.notna(val):
                            try:
                                row_vals[col_name] = float(val)
                            except (ValueError, TypeError):
                                row_vals[col_name] = str(val)
                        else:
                            row_vals[col_name] = None
                    res[metric_name] = row_vals
                return res
            except Exception as e:
                logger.warning(f"Error converting financial DataFrame to dict for {clean_ticker}: {e}")
                return {}

        try:
            financials = _safe_df_to_dict(t.financials)
        except Exception:
            financials = {}

        try:
            quarterly_financials = _safe_df_to_dict(t.quarterly_financials)
        except Exception:
            quarterly_financials = {}

        try:
            balance_sheet = _safe_df_to_dict(t.balance_sheet)
        except Exception:
            balance_sheet = {}

        try:
            quarterly_balance_sheet = _safe_df_to_dict(t.quarterly_balance_sheet)
        except Exception:
            quarterly_balance_sheet = {}

        try:
            cashflow = _safe_df_to_dict(t.cashflow)
        except Exception:
            cashflow = {}

        try:
            quarterly_cashflow = _safe_df_to_dict(t.quarterly_cashflow)
        except Exception:
            quarterly_cashflow = {}

        return {
            "ticker": clean_ticker,
            "info": info,
            "financials": financials,
            "quarterly_financials": quarterly_financials,
            "balance_sheet": balance_sheet,
            "quarterly_balance_sheet": quarterly_balance_sheet,
            "cashflow": cashflow,
            "quarterly_cashflow": quarterly_cashflow,
        }

    async def get_financial_statements(self, ticker: str) -> Dict[str, Any]:
        return await asyncio.to_thread(self._fetch_financial_statements_sync, ticker)

