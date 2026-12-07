"""
Phase 5 Portfolio Tracker Service.

- Persists holdings & transactions in SQLite (`portfolio_holdings`, `portfolio_transactions`).
- Fetches live quotes and USD/INR FX rate (`INR=X`) in a single batched `yf.download` call
  with a brief in-memory cache (60s TTL for quotes, 5m TTL for FX).
- Delegates all FIFO lot accounting, XIRR, risk, concentration, CSV parsing, and
  mean-variance optimization to pure functions in `portfolio_math.py`.
"""
from __future__ import annotations

import asyncio
import datetime
import logging
import math
import time
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import yfinance as yf
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.db.models import PortfolioHolding, PortfolioTransaction
from backend.app.schemas.portfolio_tracker import (
    BackupHolding,
    BackupTransaction,
    CombinedCurrencySummary,
    ConcentrationWarning,
    CsvCommitRequest,
    CsvCommitResponse,
    CsvPreviewRequest,
    CsvPreviewResponse,
    CsvPreviewRow,
    CurrencySummary,
    ExcludedHoldingItem,
    FrontierPoint,
    HoldingAllocationItem,
    LookbackSensitivityItem,
    OptimizerPortfolioPoint,
    PortfolioAllocationResponse,
    PortfolioExportPayload,
    PortfolioHoldingResponse,
    PortfolioImportRequest,
    PortfolioImportResponse,
    PortfolioLotResponse,
    PortfolioOptimizeResponse,
    PortfolioRiskResponse,
    PortfolioSummaryResponse,
    PortfolioTransactionResponse,
    SectorAllocationItem,
    TransactionCreateRequest,
)
from backend.app.services.data_service import data_service
from backend.app.services.portfolio_math import (
    compute_allocation_and_concentration,
    compute_fifo_lots,
    compute_portfolio_risk,
    compute_xirr,
    convert_price_series_to_base,
    lookup_fx_on_date,
    optimize_portfolio_weights,
    parse_broker_csv,
)

logger = logging.getLogger(__name__)

_QUOTE_CACHE_TTL = 60.0  # seconds
_FX_CACHE_TTL = 300.0  # 5 minutes
_HIST_FX_CACHE_TTL = 3600.0  # 1 hour
_SECTOR_CACHE_TTL = 86400.0  # 24 hours

PORTFOLIO_DISCLAIMER = (
    "MarketLens AI Portfolio Tracker is strictly an educational and analytical tool — NOT financial, "
    "tax, or investment advice. Quotes, FX rates, and risk metrics are derived from third-party historical "
    "feeds (yfinance) and may differ from official broker or tax statements."
)

XIRR_IMPORT_WARNING = (
    "Imported broker holdings lack real purchase dates and are recorded on your chosen import date; "
    "XIRR for imported rows is unreliable and should not be treated as actual time-weighted return."
)

OPTIMIZER_WARNING = (
    "EDUCATIONAL ILLUSTRATION ONLY — NOT INVESTMENT ADVICE. Minimum-Variance and Maximum-Sharpe weights "
    "are purely IN-SAMPLE fits to the chosen historical lookback window and change substantially when the "
    "lookback changes (see the 6M / 1Y / 3Y sensitivity table below). Past return and covariance estimates "
    "do not predict future performance."
)


def infer_ticker_currency(ticker: str) -> str:
    clean = ticker.strip().upper()
    if clean.endswith((".NS", ".BO")) or clean in ("^NSEI", "^BSESN"):
        return "INR"
    return "USD"


def _batch_fetch_quotes_sync(tickers: List[str]) -> Dict[str, Tuple[Optional[float], Optional[float]]]:
    """
    Fetches latest close and previous close for all tickers in ONE batched yfinance call.
    Returns {ticker: (latest_close, prev_close)}.
    """
    out: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    if not tickers:
        return out
    try:
        raw = yf.download(
            tickers,
            period="5d",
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
                closes = closes.to_frame(name=tickers[0])
        else:
            col = "Close" if "Close" in raw.columns else raw.columns[0]
            closes = raw[[col]].rename(columns={col: tickers[0]})

        for t in tickers:
            if t in closes.columns:
                s = closes[t].dropna().astype(float)
                if len(s) >= 2:
                    out[t] = (round(float(s.iloc[-1]), 4), round(float(s.iloc[-2]), 4))
                elif len(s) == 1:
                    out[t] = (round(float(s.iloc[-1]), 4), None)
    except Exception as exc:
        logger.warning("Portfolio batch quote fetch failed: %s", exc)
    return out


def _batch_fetch_history_sync(tickers: List[str], period: str) -> Dict[str, pd.Series]:
    """Fetches daily Close series for all tickers in ONE batched yfinance call."""
    out: Dict[str, pd.Series] = {}
    if not tickers:
        return out
    try:
        raw = yf.download(
            tickers,
            period=period,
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
                closes = closes.to_frame(name=tickers[0])
        else:
            col = "Close" if "Close" in raw.columns else raw.columns[0]
            closes = raw[[col]].rename(columns={col: tickers[0]})

        for t in tickers:
            if t in closes.columns:
                s = closes[t].dropna().astype(float)
                if not s.empty:
                    out[t] = s
    except Exception as exc:
        logger.warning("Portfolio batch history fetch failed (%s): %s", period, exc)
    return out


class PortfolioTrackerService:
    def __init__(self) -> None:
        # {ticker: (timestamp_monotonic, (latest_close, prev_close))}
        self._quote_cache: Dict[str, Tuple[float, Tuple[Optional[float], Optional[float]]]] = {}
        # (timestamp_monotonic, rate_float, iso_timestamp)
        self._fx_cache: Optional[Tuple[float, float, str]] = None
        # {period: (timestamp_monotonic, pd.Series)}
        self._hist_fx_cache: Dict[str, Tuple[float, pd.Series]] = {}
        # {ticker: (timestamp_monotonic, sector_str)}
        self._sector_cache: Dict[str, Tuple[float, str]] = {}

    async def get_live_quotes(
        self, tickers: List[str]
    ) -> Dict[str, Tuple[Optional[float], Optional[float]]]:
        now = time.monotonic()
        result: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
        to_fetch: List[str] = []

        for t in dict.fromkeys(tickers):
            cached = self._quote_cache.get(t)
            if cached and (now - cached[0]) < _QUOTE_CACHE_TTL:
                result[t] = cached[1]
            else:
                to_fetch.append(t)

        if to_fetch:
            loop = asyncio.get_event_loop()
            fetched = await loop.run_in_executor(None, _batch_fetch_quotes_sync, to_fetch)
            ts = time.monotonic()
            for t in to_fetch:
                pair = fetched.get(t, (None, None))
                if pair[0] is not None:
                    self._quote_cache[t] = (ts, pair)
                result[t] = pair

        return result

    async def get_usd_inr_rate(self) -> Optional[Tuple[float, str]]:
        """Returns (usd_to_inr_rate, iso_timestamp) using yfinance INR=X, or None if unavailable."""
        now = time.monotonic()
        if self._fx_cache and (now - self._fx_cache[0]) < _FX_CACHE_TTL:
            return self._fx_cache[1], self._fx_cache[2]

        loop = asyncio.get_event_loop()
        fetched = await loop.run_in_executor(None, _batch_fetch_quotes_sync, ["INR=X"])
        pair = fetched.get("INR=X")
        if pair and pair[0] and math.isfinite(pair[0]) and pair[0] > 0:
            iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            rate = round(float(pair[0]), 4)
            self._fx_cache = (time.monotonic(), rate, iso)
            return rate, iso
        return None

    async def get_historical_usd_inr(self, period: str = "max") -> Optional[pd.Series]:
        """Returns historical daily USD/INR Close series (`INR=X`), cached for 1 hour."""
        now = time.monotonic()
        cached = self._hist_fx_cache.get(period)
        if cached and (now - cached[0]) < _HIST_FX_CACHE_TTL:
            return cached[1]

        loop = asyncio.get_event_loop()
        fetched = await loop.run_in_executor(None, _batch_fetch_history_sync, ["INR=X"], period)
        series = fetched.get("INR=X")
        if series is not None and not series.dropna().empty:
            clean = series.dropna().astype(float)
            self._hist_fx_cache[period] = (time.monotonic(), clean)
            return clean
        return None

    async def _resolve_base_currency(
        self,
        db: AsyncSession,
        requested: Optional[str],
    ) -> Tuple[str, Dict[str, str]]:
        """
        Resolves base currency ("INR" or "USD"):
        - Uses `requested` if explicitly specified.
        - Otherwise chooses the currency with the largest current portfolio value
          (converting USD to INR via live FX so the comparison is apples-to-apples).
        Also returns {ticker: currency} for all active holdings.
        """
        summary = await self.get_summary(db)
        active = [h for h in summary.holdings if h.quantity > 0]
        holding_currencies = {h.ticker: h.currency for h in active}

        if requested in ("INR", "USD"):
            return requested, holding_currencies

        if not active:
            return "INR", holding_currencies

        totals: Dict[str, float] = {}
        for h in active:
            val = h.current_value if h.current_value is not None else h.invested_amount
            totals[h.currency] = totals.get(h.currency, 0.0) + max(0.0, float(val or 0.0))

        currencies = list(totals.keys())
        if len(currencies) == 1:
            return currencies[0], holding_currencies

        inr_val = totals.get("INR", 0.0)
        usd_val = totals.get("USD", 0.0)
        fx_res = await self.get_usd_inr_rate()
        usd_in_inr = usd_val * (fx_res[0] if fx_res else 85.0)
        return ("INR" if inr_val >= usd_in_inr else "USD"), holding_currencies

    async def get_sectors(self, tickers: List[str]) -> Dict[str, str]:
        now = time.monotonic()
        sectors: Dict[str, str] = {}
        missing: List[str] = []
        for t in dict.fromkeys(tickers):
            cached = self._sector_cache.get(t)
            if cached and (now - cached[0]) < _SECTOR_CACHE_TTL:
                sectors[t] = cached[1]
            else:
                missing.append(t)

        if missing:
            sem = asyncio.Semaphore(5)

            async def _fetch_sec(ticker: str) -> Tuple[str, str]:
                async with sem:
                    try:
                        raw = await data_service.get_financial_statements(ticker)
                        sec = (raw.get("info") or {}).get("sector") or "Unknown"
                        return ticker, str(sec)
                    except Exception:
                        return ticker, "Unknown"

            results = await asyncio.gather(*[_fetch_sec(t) for t in missing])
            ts = time.monotonic()
            for t, sec in results:
                self._sector_cache[t] = (ts, sec)
                sectors[t] = sec

        return sectors

    # ── DB Helpers ────────────────────────────────────────────────────────────

    async def _load_holdings_and_txs(
        self, db: AsyncSession
    ) -> List[Tuple[PortfolioHolding, List[PortfolioTransaction]]]:
        h_res = await db.execute(select(PortfolioHolding).order_by(PortfolioHolding.ticker.asc()))
        holdings = list(h_res.scalars().all())
        if not holdings:
            return []
        tx_res = await db.execute(
            select(PortfolioTransaction).order_by(
                PortfolioTransaction.tx_date.asc(), PortfolioTransaction.id.asc()
            )
        )
        all_txs = list(tx_res.scalars().all())
        by_hid: Dict[int, List[PortfolioTransaction]] = {}
        for tx in all_txs:
            by_hid.setdefault(tx.holding_id, []).append(tx)
        return [(h, by_hid.get(h.id, [])) for h in holdings]

    @staticmethod
    def _tx_to_dict(tx: PortfolioTransaction) -> Dict[str, Any]:
        return {
            "id": tx.id,
            "tx_type": tx.tx_type,
            "tx_date": tx.tx_date,
            "quantity": tx.quantity,
            "price": tx.price,
            "fees": tx.fees,
            "source": tx.source,
        }

    # ── CRUD: Holdings & Transactions ─────────────────────────────────────────

    async def add_transaction(
        self, req: TransactionCreateRequest, db: AsyncSession
    ) -> PortfolioTransactionResponse:
        res = await db.execute(
            select(PortfolioHolding).where(PortfolioHolding.ticker == req.ticker)
        )
        holding = res.scalar_one_or_none()

        existing_txs: List[PortfolioTransaction] = []
        if holding:
            tx_res = await db.execute(
                select(PortfolioTransaction).where(PortfolioTransaction.holding_id == holding.id)
            )
            existing_txs = list(tx_res.scalars().all())
            if req.holding_notes is not None:
                holding.notes = req.holding_notes
        else:
            if req.tx_type == "sell":
                raise ValueError(
                    f"Cannot sell {req.quantity:g} shares of {req.ticker}: you hold 0 shares."
                )
            holding = PortfolioHolding(
                ticker=req.ticker,
                currency=req.currency or infer_ticker_currency(req.ticker),
                notes=req.holding_notes,
            )
            db.add(holding)
            await db.flush()

        # Validate full chronological FIFO sequence with the candidate transaction included
        candidate_dicts = [self._tx_to_dict(t) for t in existing_txs] + [{
            "id": 999_999_999,
            "tx_type": req.tx_type,
            "tx_date": req.tx_date,
            "quantity": req.quantity,
            "price": req.price,
            "fees": req.fees,
            "source": "manual",
        }]
        compute_fifo_lots(candidate_dicts)  # Raises ValueError if selling more than held

        tx = PortfolioTransaction(
            holding_id=holding.id,
            tx_type=req.tx_type,
            tx_date=req.tx_date,
            quantity=req.quantity,
            price=req.price,
            fees=req.fees,
            note=req.note,
            source="manual",
        )
        db.add(tx)
        await db.commit()
        await db.refresh(tx)
        return PortfolioTransactionResponse(
            id=tx.id,
            holding_id=tx.holding_id,
            tx_type=tx.tx_type,
            tx_date=tx.tx_date.isoformat(),
            quantity=tx.quantity,
            price=tx.price,
            fees=tx.fees,
            note=tx.note,
            source=tx.source,
        )

    async def delete_transaction(self, tx_id: int, db: AsyncSession) -> bool:
        res = await db.execute(
            select(PortfolioTransaction).where(PortfolioTransaction.id == tx_id)
        )
        tx = res.scalar_one_or_none()
        if not tx:
            return False

        # Ensure remaining transactions still satisfy FIFO (cannot delete a buy that leaves a sell uncovered)
        siblings_res = await db.execute(
            select(PortfolioTransaction).where(
                PortfolioTransaction.holding_id == tx.holding_id,
                PortfolioTransaction.id != tx_id,
            )
        )
        remaining = list(siblings_res.scalars().all())
        if remaining:
            compute_fifo_lots([self._tx_to_dict(t) for t in remaining])

        await db.delete(tx)
        await db.commit()
        return True

    async def delete_holding(self, holding_id: int, db: AsyncSession) -> bool:
        res = await db.execute(
            select(PortfolioHolding).where(PortfolioHolding.id == holding_id)
        )
        holding = res.scalar_one_or_none()
        if not holding:
            return False
        await db.execute(
            delete(PortfolioTransaction).where(PortfolioTransaction.holding_id == holding_id)
        )
        await db.delete(holding)
        await db.commit()
        return True

    # ── Portfolio Summary (Per-Currency + Optional Combined FX View) ──────────

    async def get_summary(
        self,
        db: AsyncSession,
        base_currency: Optional[str] = None,
        include_sectors: bool = False,
    ) -> PortfolioSummaryResponse:
        now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        today = datetime.date.today()
        pairs = await self._load_holdings_and_txs(db)

        if not pairs:
            return PortfolioSummaryResponse(
                as_of=now_iso,
                totals_by_currency=[],
                combined=None,
                fx_note="",
                holdings=[],
                disclaimer=PORTFOLIO_DISCLAIMER,
            )

        tickers = [h.ticker for h, _ in pairs]
        quotes = await self.get_live_quotes(tickers)
        sectors = await self.get_sectors(tickers) if include_sectors else {t: "Unknown" for t in tickers}

        # Build per-holding FIFO + live valuation + XIRR
        holding_rows: List[PortfolioHoldingResponse] = []
        # Collect per-currency aggregates & cashflows
        by_curr_cashflows: Dict[str, List[Tuple[datetime.date, float]]] = {}
        by_curr_tx_cashflows: Dict[str, List[Tuple[datetime.date, float]]] = {}
        by_curr_terminal_value: Dict[str, float] = {}
        by_curr_acc: Dict[str, Dict[str, Any]] = {}

        for h, txs in pairs:
            tx_dicts = [self._tx_to_dict(t) for t in txs]
            fifo = compute_fifo_lots(tx_dicts) if tx_dicts else compute_fifo_lots([])
            curr_price, prev_close = quotes.get(h.ticker, (None, None))

            current_value = round(fifo.quantity * curr_price, 2) if (curr_price is not None and fifo.quantity > 0) else (0.0 if fifo.quantity == 0 else None)
            unrealized_pnl = round(current_value - fifo.invested_amount, 2) if current_value is not None else None
            unrealized_pnl_pct = (
                round((unrealized_pnl / fifo.invested_amount) * 100.0, 2)
                if (unrealized_pnl is not None and fifo.invested_amount > 0) else None
            )

            day_change: Optional[float] = None
            day_change_pct: Optional[float] = None
            if curr_price is not None and prev_close is not None and prev_close > 0 and fifo.quantity > 0:
                day_change = round((curr_price - prev_close) * fifo.quantity, 2)
                day_change_pct = round(((curr_price - prev_close) / prev_close) * 100.0, 2)

            # Cash flows for holding XIRR
            h_tx_cfs: List[Tuple[datetime.date, float]] = []
            for t in txs:
                if t.tx_type == "buy":
                    h_tx_cfs.append((t.tx_date, -(t.quantity * t.price + t.fees)))
                else:
                    h_tx_cfs.append((t.tx_date, +(t.quantity * t.price - t.fees)))
            h_cfs = list(h_tx_cfs)
            if current_value is not None and current_value > 0:
                h_cfs.append((today, current_value))

            xirr_pct, xirr_note = compute_xirr(h_cfs)
            if fifo.has_estimated_dates:
                extra = "Includes CSV-imported rows with user-supplied dates; XIRR is approximate/unreliable."
                xirr_note = f"{xirr_note} {extra}".strip() if xirr_note else extra

            holding_rows.append(
                PortfolioHoldingResponse(
                    id=h.id,
                    ticker=h.ticker,
                    currency=h.currency,
                    sector=sectors.get(h.ticker, "Unknown"),
                    notes=h.notes,
                    quantity=fifo.quantity,
                    average_cost=fifo.average_cost,
                    invested_amount=fifo.invested_amount,
                    current_price=curr_price,
                    previous_close=prev_close,
                    current_value=current_value,
                    unrealized_pnl=unrealized_pnl,
                    unrealized_pnl_pct=unrealized_pnl_pct,
                    realized_pnl=fifo.realized_pnl,
                    day_change=day_change,
                    day_change_pct=day_change_pct,
                    weight_pct=None,  # Filled below within each currency
                    xirr_pct=xirr_pct,
                    xirr_note=xirr_note,
                    has_estimated_dates=fifo.has_estimated_dates,
                    open_lots=[
                        PortfolioLotResponse(
                            tx_id=l.tx_id,
                            tx_date=l.tx_date.isoformat(),
                            original_quantity=l.original_quantity,
                            remaining_quantity=round(l.remaining_quantity, 6),
                            buy_price=l.buy_price,
                            fees=l.fees,
                            unit_cost=round(l.unit_cost, 4),
                            source=l.source,
                        )
                        for l in fifo.open_lots
                    ],
                    transactions=[
                        PortfolioTransactionResponse(
                            id=t.id,
                            holding_id=t.holding_id,
                            tx_type=t.tx_type,
                            tx_date=t.tx_date.isoformat(),
                            quantity=t.quantity,
                            price=t.price,
                            fees=t.fees,
                            note=t.note,
                            source=t.source,
                        )
                        for t in txs
                    ],
                )
            )

            # Accumulate per-currency totals (never mix INR and USD silently!)
            acc = by_curr_acc.setdefault(h.currency, {
                "holdings_count": 0,
                "invested": 0.0,
                "current_value": 0.0,
                "missing_quote": False,
                "realized_pnl": 0.0,
                "day_change": 0.0,
                "prev_value_for_day": 0.0,
                "has_day": False,
                "has_estimated_dates": False,
            })
            if fifo.quantity > 0:
                acc["holdings_count"] += 1
            acc["invested"] += fifo.invested_amount
            acc["realized_pnl"] += fifo.realized_pnl
            if fifo.has_estimated_dates:
                acc["has_estimated_dates"] = True
            if current_value is not None:
                acc["current_value"] += current_value
            else:
                acc["missing_quote"] = True
            if day_change is not None and prev_close is not None:
                acc["day_change"] += day_change
                acc["prev_value_for_day"] += prev_close * fifo.quantity
                acc["has_day"] = True

            by_curr_cashflows.setdefault(h.currency, []).extend(h_cfs)
            by_curr_tx_cashflows.setdefault(h.currency, []).extend(h_tx_cfs)
            if current_value is not None and current_value > 0:
                by_curr_terminal_value[h.currency] = by_curr_terminal_value.get(h.currency, 0.0) + current_value

        # Compute per-currency weights & summaries
        totals_by_currency: List[CurrencySummary] = []
        for curr, acc in sorted(by_curr_acc.items()):
            curr_val = None if acc["missing_quote"] else round(acc["current_value"], 2)
            inv = round(acc["invested"], 2)
            unr = round(curr_val - inv, 2) if curr_val is not None else None
            unr_pct = round((unr / inv) * 100.0, 2) if (unr is not None and inv > 0) else None
            d_chg = round(acc["day_change"], 2) if acc["has_day"] else None
            d_pct = (
                round((acc["day_change"] / acc["prev_value_for_day"]) * 100.0, 2)
                if (acc["has_day"] and acc["prev_value_for_day"] > 0) else None
            )
            c_xirr, c_xirr_note = compute_xirr(by_curr_cashflows.get(curr, []))
            if acc["has_estimated_dates"]:
                extra = "Includes CSV-imported rows without real purchase dates; XIRR is unreliable."
                c_xirr_note = f"{c_xirr_note} {extra}".strip() if c_xirr_note else extra

            totals_by_currency.append(
                CurrencySummary(
                    currency=curr,
                    holdings_count=acc["holdings_count"],
                    invested_amount=inv,
                    current_value=curr_val,
                    unrealized_pnl=unr,
                    unrealized_pnl_pct=unr_pct,
                    realized_pnl=round(acc["realized_pnl"], 2),
                    day_change=d_chg,
                    day_change_pct=d_pct,
                    xirr_pct=c_xirr,
                    xirr_note=c_xirr_note,
                    has_estimated_dates=acc["has_estimated_dates"],
                )
            )

            # Weight within this currency group
            denom = acc["current_value"] if acc["current_value"] > 0 else acc["invested"]
            for row in holding_rows:
                if row.currency == curr and denom > 0:
                    basis = row.current_value if row.current_value is not None else row.invested_amount
                    row.weight_pct = round((basis / denom) * 100.0, 2)

        # Optional combined FX-converted view (ONLY when user requests base_currency)
        combined: Optional[CombinedCurrencySummary] = None
        fx_note = ""
        if base_currency in ("INR", "USD"):
            currencies_present = set(by_curr_acc.keys())
            need_fx = len(currencies_present) > 1 or (
                len(currencies_present) == 1 and next(iter(currencies_present)) != base_currency
            )
            fx_res = await self.get_usd_inr_rate() if need_fx else (1.0, now_iso)
            if fx_res is None:
                fx_note = (
                    "Live USD/INR exchange rate (INR=X) is currently unavailable; "
                    "showing separate per-currency totals only."
                )
            else:
                usd_to_inr, fx_ts = fx_res

                def _convert_with_rate(amount: float, from_curr: str, rate: float) -> float:
                    if from_curr == base_currency:
                        return amount
                    if from_curr == "USD" and base_currency == "INR":
                        return amount * rate
                    if from_curr == "INR" and base_currency == "USD":
                        return amount / rate
                    return amount

                def _convert(amount: float, from_curr: str) -> float:
                    return _convert_with_rate(amount, from_curr, usd_to_inr)

                hist_fx: Optional[pd.Series] = None
                if need_fx:
                    hist_fx = await self.get_historical_usd_inr(period="max")

                comb_inv = 0.0
                comb_val = 0.0
                comb_missing = False
                comb_realized = 0.0
                comb_day = 0.0
                comb_prev = 0.0
                comb_has_day = False
                comb_est = False
                comb_count = 0
                comb_cfs: List[Tuple[datetime.date, float]] = []
                xirr_is_approximate = False

                for curr, acc in by_curr_acc.items():
                    comb_count += acc["holdings_count"]
                    comb_inv += _convert(acc["invested"], curr)
                    comb_realized += _convert(acc["realized_pnl"], curr)
                    if acc["has_estimated_dates"]:
                        comb_est = True
                    if acc["missing_quote"]:
                        comb_missing = True
                    else:
                        comb_val += _convert(acc["current_value"], curr)
                    if acc["has_day"]:
                        comb_day += _convert(acc["day_change"], curr)
                        comb_prev += _convert(acc["prev_value_for_day"], curr)
                        comb_has_day = True

                    # Convert each dated past cash flow at the historical USD/INR rate of that date
                    for d, cf in by_curr_tx_cashflows.get(curr, []):
                        if curr == base_currency:
                            comb_cfs.append((d, cf))
                        else:
                            fx_on_date = lookup_fx_on_date(hist_fx, d)
                            if fx_on_date is not None:
                                comb_cfs.append((d, _convert_with_rate(cf, curr, fx_on_date)))
                            else:
                                comb_cfs.append((d, _convert(cf, curr)))
                                xirr_is_approximate = True

                    # Final terminal value uses today's live FX rate
                    term_val = by_curr_terminal_value.get(curr, 0.0)
                    if term_val > 0:
                        comb_cfs.append((today, _convert(term_val, curr)))

                # Update holding weights relative to combined portfolio when combined view requested
                if not comb_missing and comb_val > 0:
                    for row in holding_rows:
                        if row.current_value is not None:
                            row.weight_pct = round((_convert(row.current_value, row.currency) / comb_val) * 100.0, 2)

                c_val_out = None if comb_missing else round(comb_val, 2)
                c_inv_out = round(comb_inv, 2)
                c_unr = round(c_val_out - c_inv_out, 2) if c_val_out is not None else None
                c_unr_pct = round((c_unr / c_inv_out) * 100.0, 2) if (c_unr is not None and c_inv_out > 0) else None
                c_xirr, c_xirr_note = compute_xirr(comb_cfs)
                if xirr_is_approximate:
                    approx_msg = "Approximate (uses current FX for past flows)."
                    c_xirr_note = f"{c_xirr_note} {approx_msg}".strip() if c_xirr_note else approx_msg
                if comb_est:
                    extra = "Includes CSV-imported rows without real purchase dates; XIRR is unreliable."
                    c_xirr_note = f"{c_xirr_note} {extra}".strip() if c_xirr_note else extra

                # Always report actual USD/INR rate if fetched, else fetch once for transparency
                display_rate = usd_to_inr
                if not need_fx:
                    live_fx = await self.get_usd_inr_rate()
                    if live_fx:
                        display_rate, fx_ts = live_fx

                combined = CombinedCurrencySummary(
                    currency=base_currency,
                    holdings_count=comb_count,
                    invested_amount=c_inv_out,
                    current_value=c_val_out,
                    unrealized_pnl=c_unr,
                    unrealized_pnl_pct=c_unr_pct,
                    realized_pnl=round(comb_realized, 2),
                    day_change=round(comb_day, 2) if comb_has_day else None,
                    day_change_pct=round((comb_day / comb_prev) * 100.0, 2) if (comb_has_day and comb_prev > 0) else None,
                    xirr_pct=c_xirr,
                    xirr_note=c_xirr_note,
                    xirr_is_approximate=xirr_is_approximate,
                    has_estimated_dates=comb_est,
                    fx_pair="USD/INR",
                    fx_rate=display_rate,
                    fx_timestamp=fx_ts,
                )

        return PortfolioSummaryResponse(
            as_of=now_iso,
            totals_by_currency=totals_by_currency,
            combined=combined,
            fx_note=fx_note,
            holdings=holding_rows,
            disclaimer=PORTFOLIO_DISCLAIMER,
        )

    # ── Allocation & Concentration ────────────────────────────────────────────

    async def get_allocation(
        self,
        db: AsyncSession,
        stock_threshold_pct: float = 25.0,
        sector_threshold_pct: float = 40.0,
        base_currency: Optional[str] = None,
    ) -> PortfolioAllocationResponse:
        summary = await self.get_summary(db, base_currency=base_currency, include_sectors=True)
        active_holdings = [h for h in summary.holdings if h.quantity > 0]
        if not active_holdings:
            return PortfolioAllocationResponse(
                valuation_currency=base_currency or "INR",
                stock_threshold_pct=stock_threshold_pct,
                sector_threshold_pct=sector_threshold_pct,
                by_holding=[],
                by_sector=[],
                warnings=[],
                disclaimer=PORTFOLIO_DISCLAIMER,
            )

        currencies = {h.currency for h in active_holdings}
        target_curr = base_currency or ("INR" if "INR" in currencies else next(iter(currencies)))
        fx_rate_used: Optional[float] = None
        fx_note = ""

        if len(currencies) > 1 or (len(currencies) == 1 and next(iter(currencies)) != target_curr):
            fx_res = await self.get_usd_inr_rate()
            if fx_res:
                fx_rate_used = fx_res[0]
                fx_note = f"Converted to {target_curr} using live USD/INR = {fx_rate_used:.2f} ({fx_res[1]})."
            else:
                # Fall back to dominant currency only rather than mixing raw INR + USD!
                target_curr = "INR" if "INR" in currencies else "USD"
                active_holdings = [h for h in active_holdings if h.currency == target_curr]
                fx_note = f"Live USD/INR rate unavailable; showing {target_curr} holdings only."

        alloc_inputs = []
        for h in active_holdings:
            val = h.current_value if h.current_value is not None else h.invested_amount
            if val <= 0:
                continue
            if h.currency != target_curr and fx_rate_used:
                val = val * fx_rate_used if (h.currency == "USD" and target_curr == "INR") else val / fx_rate_used
            alloc_inputs.append({"ticker": h.ticker, "sector": h.sector, "value": val})

        calc = compute_allocation_and_concentration(
            alloc_inputs,
            stock_threshold_pct=stock_threshold_pct,
            sector_threshold_pct=sector_threshold_pct,
        )

        return PortfolioAllocationResponse(
            valuation_currency=target_curr,
            fx_rate_used=fx_rate_used,
            fx_note=fx_note,
            stock_threshold_pct=stock_threshold_pct,
            sector_threshold_pct=sector_threshold_pct,
            by_holding=[HoldingAllocationItem(**x) for x in calc["by_holding"]],
            by_sector=[SectorAllocationItem(**x) for x in calc["by_sector"]],
            warnings=[ConcentrationWarning(**w) for w in calc["warnings"]],
            disclaimer=PORTFOLIO_DISCLAIMER,
        )

    # ── Portfolio Risk ────────────────────────────────────────────────────────

    async def get_risk(
        self,
        db: AsyncSession,
        lookback: str = "1y",
        base_currency: Optional[str] = None,
    ) -> PortfolioRiskResponse:
        if lookback not in ("6mo", "1y", "3y"):
            raise ValueError("lookback must be one of '6mo', '1y', '3y'.")
        if base_currency is not None and base_currency not in ("INR", "USD"):
            raise ValueError("base_currency must be 'INR' or 'USD'.")

        resolved_base, holding_currencies = await self._resolve_base_currency(db, base_currency)
        benchmark = "^NSEI" if resolved_base == "INR" else "SPY"
        rf = settings.RISK_FREE_RATE_INDIA if resolved_base == "INR" else settings.RISK_FREE_RATE_US

        alloc = await self.get_allocation(db, base_currency=resolved_base)
        if not alloc.by_holding:
            return PortfolioRiskResponse(
                lookback=lookback,
                base_currency=resolved_base,
                fx_applied=False,
                fx_note="",
                benchmark=benchmark,
                risk_free_rate_pct=round(rf * 100.0, 2),
                included_tickers=[],
                excluded_holdings=[],
                data_points=0,
                methodology_note="Uses current portfolio weights applied to historical prices — not actual historical transaction performance.",
                note="No active holdings in portfolio.",
                disclaimer=PORTFOLIO_DISCLAIMER,
            )

        weights = {item.ticker: item.weight_pct / 100.0 for item in alloc.by_holding}
        eff_currencies = {
            t: holding_currencies.get(t, infer_ticker_currency(t)) for t in weights
        }
        needs_fx = any(c != resolved_base for c in eff_currencies.values())

        download_tickers = list(weights.keys()) + [benchmark]
        if needs_fx and "INR=X" not in download_tickers:
            download_tickers.append("INR=X")

        loop = asyncio.get_event_loop()
        series_map = await loop.run_in_executor(None, _batch_fetch_history_sync, download_tickers, lookback)
        bench_series = series_map.get(benchmark)
        fx_series = series_map.get("INR=X") if needs_fx else None

        holding_raw = {t: series_map[t] for t in weights if t in series_map}
        converted_map, fx_applied, fx_note = convert_price_series_to_base(
            price_series_map=holding_raw,
            holding_currencies=eff_currencies,
            fx_series_usd_inr=fx_series,
            base_currency=resolved_base,
        )

        risk = compute_portfolio_risk(
            price_series_map=converted_map,
            weights=weights,
            benchmark_series=bench_series,
            risk_free_rate=rf,
            min_days=30,
        )

        return PortfolioRiskResponse(
            lookback=lookback,
            base_currency=resolved_base,
            fx_applied=fx_applied,
            fx_note=fx_note,
            benchmark=benchmark,
            risk_free_rate_pct=round(rf * 100.0, 2),
            included_tickers=risk["included_tickers"],
            excluded_holdings=[ExcludedHoldingItem(**e) for e in risk["excluded_holdings"]],
            data_points=risk["data_points"],
            annualized_return_pct=risk["annualized_return_pct"],
            annualized_volatility_pct=risk["annualized_volatility_pct"],
            max_drawdown_pct=risk["max_drawdown_pct"],
            sharpe_ratio=risk["sharpe_ratio"],
            beta=risk["beta"],
            var_95_1d_pct=risk["var_95_1d_pct"],
            var_99_1d_pct=risk["var_99_1d_pct"],
            correlation_matrix=risk["correlation_matrix"],
            methodology_note=(
                f"Risk metrics and correlations apply your CURRENT portfolio weights to historical daily prices "
                f"converted into {resolved_base} over the selected {lookback} lookback (benchmark: {benchmark}, "
                f"risk-free rate: {rf * 100.0:.2f}%) — NOT your portfolio's actual past transaction-weighted performance."
            ),
            note=risk["note"],
            disclaimer=PORTFOLIO_DISCLAIMER,
        )

    # ── Educational Optimizer ─────────────────────────────────────────────────

    @staticmethod
    def _slice_price_df_for_lookback(df: pd.DataFrame, window: str) -> pd.DataFrame:
        if df.empty:
            return df
        max_dt = df.index.max()
        if window == "6mo":
            cutoff = max_dt - pd.DateOffset(months=6)
            return df.loc[df.index >= cutoff]
        if window == "1y":
            cutoff = max_dt - pd.DateOffset(years=1)
            return df.loc[df.index >= cutoff]
        return df

    async def get_optimization(
        self,
        db: AsyncSession,
        lookback: str = "1y",
        max_weight: float = 0.30,
        base_currency: Optional[str] = None,
    ) -> PortfolioOptimizeResponse:
        if lookback not in ("6mo", "1y", "3y"):
            raise ValueError("lookback must be one of '6mo', '1y', '3y'.")
        if not (0.05 <= max_weight <= 1.0):
            raise ValueError("max_weight must be between 0.05 (5%) and 1.0 (100%).")
        if base_currency is not None and base_currency not in ("INR", "USD"):
            raise ValueError("base_currency must be 'INR' or 'USD'.")

        resolved_base, holding_currencies = await self._resolve_base_currency(db, base_currency)
        rf = settings.RISK_FREE_RATE_INDIA if resolved_base == "INR" else settings.RISK_FREE_RATE_US

        alloc = await self.get_allocation(db, base_currency=resolved_base)
        weights = {item.ticker: item.weight_pct / 100.0 for item in alloc.by_holding}
        if len(weights) < 3:
            raise ValueError(
                f"Portfolio optimizer requires at least 3 active holdings (currently {len(weights)})."
            )

        eff_currencies = {
            t: holding_currencies.get(t, infer_ticker_currency(t)) for t in weights
        }
        needs_fx = any(c != resolved_base for c in eff_currencies.values())
        download_tickers = list(weights.keys()) + (["INR=X"] if needs_fx else [])

        # Fetch 3y once so we can compute the selected lookback AND 6M/1Y/3Y sensitivity side by side
        loop = asyncio.get_event_loop()
        series_map = await loop.run_in_executor(None, _batch_fetch_history_sync, download_tickers, "3y")
        fx_series = series_map.get("INR=X") if needs_fx else None

        holding_raw = {t: series_map[t] for t in weights if t in series_map}
        converted_map, fx_applied, fx_note = convert_price_series_to_base(
            price_series_map=holding_raw,
            holding_currencies=eff_currencies,
            fx_series_usd_inr=fx_series,
            base_currency=resolved_base,
        )

        excluded: List[ExcludedHoldingItem] = []
        valid_series: Dict[str, pd.Series] = {}
        min_days = 60
        for t in weights:
            s = converted_map.get(t)
            if s is None or len(s.dropna()) < min_days:
                cnt = 0 if s is None else len(s.dropna())
                reason = (
                    f"Historical USD/INR (INR=X) unavailable to convert {t} to {resolved_base}"
                    if (t in holding_raw and s is None and needs_fx)
                    else f"Only {cnt} trading days available (minimum {min_days} required for optimization)"
                )
                excluded.append(ExcludedHoldingItem(ticker=t, reason=reason))
            else:
                valid_series[t] = s.dropna()

        full_price_df = pd.DataFrame(valid_series).dropna()
        target_df = self._slice_price_df_for_lookback(full_price_df, lookback)
        opt = optimize_portfolio_weights(
            price_df=target_df,
            current_weights=weights,
            risk_free_rate=rf,
            max_weight=max_weight,
            min_days=min_days,
        )

        # Compute side-by-side 6M / 1Y / 3Y lookback sensitivity
        sensitivity: List[LookbackSensitivityItem] = []
        for win in ("6mo", "1y", "3y"):
            if win == lookback:
                sensitivity.append(
                    LookbackSensitivityItem(
                        lookback=win,
                        available=True,
                        data_points=opt["data_points"],
                        min_variance_weights=opt["min_variance"]["weights"],
                        max_sharpe_weights=opt["max_sharpe"]["weights"],
                        note="",
                    )
                )
            else:
                win_df = self._slice_price_df_for_lookback(full_price_df, win)
                try:
                    w_opt = optimize_portfolio_weights(
                        price_df=win_df,
                        current_weights=weights,
                        risk_free_rate=rf,
                        max_weight=max_weight,
                        min_days=min_days,
                        frontier_points=2,
                    )
                    sensitivity.append(
                        LookbackSensitivityItem(
                            lookback=win,
                            available=True,
                            data_points=w_opt["data_points"],
                            min_variance_weights=w_opt["min_variance"]["weights"],
                            max_sharpe_weights=w_opt["max_sharpe"]["weights"],
                            note="",
                        )
                    )
                except ValueError as exc:
                    sensitivity.append(
                        LookbackSensitivityItem(
                            lookback=win,
                            available=False,
                            data_points=max(0, len(win_df) - 1),
                            note=str(exc),
                        )
                    )

        return PortfolioOptimizeResponse(
            lookback=lookback,
            base_currency=resolved_base,
            fx_applied=fx_applied,
            fx_note=fx_note,
            tickers=opt["tickers"],
            excluded_holdings=excluded,
            data_points=opt["data_points"],
            risk_free_rate_pct=opt["risk_free_rate_pct"],
            max_weight_pct=opt["max_weight_pct"],
            cap_adjusted_note=opt["cap_adjusted_note"],
            current_portfolio=OptimizerPortfolioPoint(**opt["current_portfolio"]),
            min_variance=OptimizerPortfolioPoint(**opt["min_variance"]),
            max_sharpe=OptimizerPortfolioPoint(**opt["max_sharpe"]),
            efficient_frontier=[FrontierPoint(**p) for p in opt["efficient_frontier"]],
            lookback_sensitivity=sensitivity,
            warning=OPTIMIZER_WARNING,
            disclaimer=PORTFOLIO_DISCLAIMER,
        )

    # ── Broker CSV Import (Preview & Commit — Zero Disk Storage) ──────────────

    async def _existing_buy_signatures(self, db: AsyncSession) -> set:
        pairs = await self._load_holdings_and_txs(db)
        sigs = set()
        for h, txs in pairs:
            for t in txs:
                if t.tx_type == "buy":
                    sigs.add((h.ticker.upper(), round(float(t.quantity), 4), round(float(t.price), 2)))
        return sigs

    async def preview_csv(self, req: CsvPreviewRequest, db: AsyncSession) -> CsvPreviewResponse:
        existing_sigs = await self._existing_buy_signatures(db)
        parsed = parse_broker_csv(
            csv_text=req.csv_text,
            column_mapping=req.column_mapping,
            default_exchange=req.default_exchange,
            existing_signatures=existing_sigs,
        )
        return CsvPreviewResponse(
            detected_format=parsed["detected_format"],
            headers=parsed["headers"],
            column_mapping=parsed["column_mapping"],
            total_rows=parsed["total_rows"],
            valid_rows=parsed["valid_rows"],
            invalid_rows=parsed["invalid_rows"],
            duplicate_rows=parsed["duplicate_rows"],
            rows=[CsvPreviewRow(**r) for r in parsed["rows"]],
            xirr_warning=XIRR_IMPORT_WARNING,
        )

    async def commit_csv(self, req: CsvCommitRequest, db: AsyncSession) -> CsvCommitResponse:
        existing_sigs = await self._existing_buy_signatures(db)
        imported = 0
        skipped = 0
        created_holdings = 0

        for row in req.rows:
            sig = (row.ticker.upper(), round(float(row.quantity), 4), round(float(row.avg_cost), 2))
            if req.skip_duplicates and sig in existing_sigs:
                skipped += 1
                continue

            h_res = await db.execute(
                select(PortfolioHolding).where(PortfolioHolding.ticker == row.ticker)
            )
            holding = h_res.scalar_one_or_none()
            if holding is None:
                holding = PortfolioHolding(
                    ticker=row.ticker,
                    currency=row.currency,
                    notes="Imported via broker CSV (date estimated)",
                )
                db.add(holding)
                await db.flush()
                created_holdings += 1

            tx = PortfolioTransaction(
                holding_id=holding.id,
                tx_type="buy",
                tx_date=req.import_date,
                quantity=row.quantity,
                price=row.avg_cost,
                fees=row.fees,
                note=row.note or "CSV holdings import (estimated purchase date)",
                source="csv_import",
            )
            db.add(tx)
            existing_sigs.add(sig)
            imported += 1

        await db.commit()
        return CsvCommitResponse(
            imported_count=imported,
            skipped_duplicates=skipped,
            created_holdings=created_holdings,
            xirr_warning=XIRR_IMPORT_WARNING,
        )

    # ── Backup Export & Import (JSON) ─────────────────────────────────────────

    async def export_backup(self, db: AsyncSession) -> PortfolioExportPayload:
        pairs = await self._load_holdings_and_txs(db)
        out_holdings: List[BackupHolding] = []
        for h, txs in pairs:
            out_holdings.append(
                BackupHolding(
                    ticker=h.ticker,
                    currency=h.currency if h.currency in ("INR", "USD") else infer_ticker_currency(h.ticker),
                    notes=h.notes,
                    transactions=[
                        BackupTransaction(
                            tx_type=t.tx_type,
                            tx_date=t.tx_date,
                            quantity=t.quantity,
                            price=t.price,
                            fees=t.fees,
                            note=t.note,
                            source=t.source,
                        )
                        for t in txs
                    ],
                )
            )
        return PortfolioExportPayload(
            schema_version="1.0",
            exported_at=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            holdings=out_holdings,
        )

    async def import_backup(
        self, req: PortfolioImportRequest, db: AsyncSession
    ) -> PortfolioImportResponse:
        # Validate every holding's transaction sequence before mutating DB
        for bh in req.holdings:
            if bh.transactions:
                compute_fifo_lots([
                    {
                        "id": idx,
                        "tx_type": t.tx_type,
                        "tx_date": t.tx_date,
                        "quantity": t.quantity,
                        "price": t.price,
                        "fees": t.fees,
                        "source": t.source,
                    }
                    for idx, t in enumerate(bh.transactions, start=1)
                ])

        if req.mode == "replace":
            if not req.confirm_replace:
                raise ValueError(
                    "Replace mode permanently deletes all existing holdings and transactions. "
                    "Set confirm_replace=true after backing up your portfolio."
                )
            await db.execute(delete(PortfolioTransaction))
            await db.execute(delete(PortfolioHolding))
            await db.flush()

        holdings_processed = 0
        txs_imported = 0
        dups_skipped = 0

        for bh in req.holdings:
            h_res = await db.execute(
                select(PortfolioHolding).where(PortfolioHolding.ticker == bh.ticker)
            )
            holding = h_res.scalar_one_or_none()
            if holding is None:
                holding = PortfolioHolding(
                    ticker=bh.ticker,
                    currency=bh.currency,
                    notes=bh.notes,
                )
                db.add(holding)
                await db.flush()
            elif bh.notes is not None:
                holding.notes = bh.notes

            existing_res = await db.execute(
                select(PortfolioTransaction).where(PortfolioTransaction.holding_id == holding.id)
            )
            existing_txs = list(existing_res.scalars().all())
            existing_sigs = {
                (t.tx_type, t.tx_date.isoformat(), round(t.quantity, 6), round(t.price, 4), round(t.fees, 2))
                for t in existing_txs
            }

            new_txs_for_holding = []
            for t in bh.transactions:
                sig = (t.tx_type, t.tx_date.isoformat(), round(t.quantity, 6), round(t.price, 4), round(t.fees, 2))
                if req.mode == "merge" and sig in existing_sigs:
                    dups_skipped += 1
                    continue
                new_txs_for_holding.append(t)
                existing_sigs.add(sig)

            # Re-verify merged FIFO integrity before committing
            if req.mode == "merge" and existing_txs and new_txs_for_holding:
                combined_dicts = [self._tx_to_dict(t) for t in existing_txs] + [
                    {
                        "id": 900_000 + idx,
                        "tx_type": t.tx_type,
                        "tx_date": t.tx_date,
                        "quantity": t.quantity,
                        "price": t.price,
                        "fees": t.fees,
                        "source": t.source,
                    }
                    for idx, t in enumerate(new_txs_for_holding)
                ]
                compute_fifo_lots(combined_dicts)

            for t in new_txs_for_holding:
                db.add(PortfolioTransaction(
                    holding_id=holding.id,
                    tx_type=t.tx_type,
                    tx_date=t.tx_date,
                    quantity=t.quantity,
                    price=t.price,
                    fees=t.fees,
                    note=t.note,
                    source=t.source or "backup_import",
                ))
                txs_imported += 1

            holdings_processed += 1

        await db.commit()
        return PortfolioImportResponse(
            mode=req.mode,
            holdings_processed=holdings_processed,
            transactions_imported=txs_imported,
            duplicates_skipped=dups_skipped,
        )


portfolio_tracker_service = PortfolioTrackerService()
