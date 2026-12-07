"""
Pure, deterministic quantitative & accounting functions for Phase 5 Portfolio Tracker:
  - FIFO lot accounting (partial sells across multiple lots, fees, realized & unrealized P&L)
  - Robust bracketed XIRR solver (scipy.optimize.brentq)
  - Portfolio risk engine (volatility, max DD, Sharpe, Beta, 95% & 99% VaR, correlation heatmap)
  - Allocation & descriptive concentration checks
  - Broker CSV parser (Zerodha, Groww, Generic) with normalization, validation & duplicate detection
  - Educational mean-variance optimizer (min-variance, max-Sharpe, efficient frontier via scipy)

Zero database or network I/O in this module — 100% pure & unit-testable.
"""
from __future__ import annotations

import csv
import datetime
import io
import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.optimize import brentq, minimize

_TICKER_RE = re.compile(r"^[A-Z0-9^][A-Z0-9&.\-]{0,19}$")


# ── 1. FIFO Lot Accounting ────────────────────────────────────────────────────

@dataclass
class FifoLot:
    tx_id: Optional[int]
    tx_date: datetime.date
    original_quantity: float
    remaining_quantity: float
    buy_price: float
    fees: float
    unit_cost: float  # (qty * buy_price + fees) / qty
    source: str = "manual"


@dataclass
class FifoHoldingResult:
    quantity: float
    average_cost: float
    invested_amount: float
    realized_pnl: float
    open_lots: List[FifoLot] = field(default_factory=list)
    has_estimated_dates: bool = False


def compute_fifo_lots(transactions: Sequence[Dict[str, Any]]) -> FifoHoldingResult:
    """
    Computes FIFO open lots, average cost, invested amount, and realized P&L
    from a sequence of buy/sell transaction dicts:
      {id, tx_type ('buy'|'sell'), tx_date (date or ISO str), quantity, price, fees, source}

    Raises ValueError if any sell exceeds currently held quantity.
    """
    def _parse_date(d: Any) -> datetime.date:
        if isinstance(d, datetime.datetime):
            return d.date()
        if isinstance(d, datetime.date):
            return d
        return datetime.date.fromisoformat(str(d)[:10])

    ordered = sorted(
        transactions,
        key=lambda t: (
            _parse_date(t["tx_date"]),
            0 if str(t["tx_type"]).lower() == "buy" else 1,
            int(t.get("id") or 0),
        ),
    )

    lots: List[FifoLot] = []
    realized_pnl = 0.0
    has_estimated = False

    for tx in ordered:
        tx_type = str(tx["tx_type"]).lower()
        qty = float(tx["quantity"])
        price = float(tx["price"])
        fees = float(tx.get("fees") or 0.0)
        tx_date = _parse_date(tx["tx_date"])
        source = str(tx.get("source") or "manual")
        if source == "csv_import":
            has_estimated = True

        if qty <= 0 or price <= 0 or fees < 0:
            raise ValueError("Transaction quantity and price must be positive, and fees >= 0.")

        if tx_type == "buy":
            unit_cost = (qty * price + fees) / qty
            lots.append(
                FifoLot(
                    tx_id=tx.get("id"),
                    tx_date=tx_date,
                    original_quantity=qty,
                    remaining_quantity=qty,
                    buy_price=price,
                    fees=fees,
                    unit_cost=unit_cost,
                    source=source,
                )
            )
        elif tx_type == "sell":
            available = sum(l.remaining_quantity for l in lots)
            if qty > available + 1e-9:
                raise ValueError(
                    f"Cannot sell {qty:g} shares on {tx_date.isoformat()}: only {available:g} shares held."
                )
            remaining_to_sell = qty
            cost_of_sold = 0.0
            for lot in lots:
                if remaining_to_sell <= 1e-12:
                    break
                if lot.remaining_quantity <= 1e-12:
                    continue
                take = min(lot.remaining_quantity, remaining_to_sell)
                cost_of_sold += take * lot.unit_cost
                lot.remaining_quantity -= take
                remaining_to_sell -= take

            net_proceeds = qty * price - fees
            realized_pnl += net_proceeds - cost_of_sold
            # Drop fully consumed lots
            lots = [l for l in lots if l.remaining_quantity > 1e-9]
        else:
            raise ValueError(f"Unsupported tx_type '{tx_type}'. Must be 'buy' or 'sell'.")

    total_qty = sum(l.remaining_quantity for l in lots)
    invested = sum(l.remaining_quantity * l.unit_cost for l in lots)
    avg_cost = (invested / total_qty) if total_qty > 1e-9 else 0.0

    return FifoHoldingResult(
        quantity=round(total_qty, 6),
        average_cost=round(avg_cost, 4),
        invested_amount=round(invested, 2),
        realized_pnl=round(realized_pnl, 2),
        open_lots=lots,
        has_estimated_dates=has_estimated,
    )


# ── 2. Robust Bracketed XIRR Solver ───────────────────────────────────────────

def compute_xirr(
    cashflows: Sequence[Tuple[datetime.date, float]],
    min_days: int = 30,
) -> Tuple[Optional[float], str]:
    """
    Computes annualized XIRR (%) from dated cash flows (buys negative, sells & current value positive).

    Returns (xirr_pct, note_or_reason):
      - Returns (None, reason) whenever XIRR cannot be reliably computed:
        * fewer than 2 cash flows
        * no sign change (missing either outflows or inflows)
        * total holding span < min_days (default 30 days — annualizing short periods is misleading)
        * root does not converge within [-99.9%, +5000%]
    """
    valid = [(d, float(cf)) for d, cf in cashflows if cf is not None and math.isfinite(float(cf)) and abs(float(cf)) > 1e-9]
    if len(valid) < 2:
        return None, "At least 2 non-zero cash flows are required for XIRR."

    has_neg = any(cf < 0 for _, cf in valid)
    has_pos = any(cf > 0 for _, cf in valid)
    if not (has_neg and has_pos):
        return None, "XIRR requires both negative (invested) and positive (proceeds/value) cash flows."

    valid.sort(key=lambda x: x[0])
    d0 = valid[0][0]
    d_last = valid[-1][0]
    span_days = (d_last - d0).days
    if span_days < min_days:
        return None, f"Holding period is {span_days} day(s) (< {min_days} days); annualized XIRR is not reliable."

    years = [((d - d0).days / 365.0) for d, _ in valid]
    amounts = [cf for _, cf in valid]

    def _npv(rate: float) -> float:
        base = 1.0 + rate
        if base <= 0:
            return float("inf")
        total = 0.0
        for a, y in zip(amounts, years):
            try:
                total += a / (base ** y)
            except OverflowError:
                return float("inf") if a > 0 else float("-inf")
        return total

    # Scan ordered grid for a sign-changing bracket and solve with Brent's method
    grid = [
        -0.999, -0.99, -0.95, -0.9, -0.75, -0.5, -0.25, -0.1,
        0.0, 0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0, 1.5, 2.0,
        3.0, 5.0, 10.0, 20.0, 50.0,
    ]
    prev_r = grid[0]
    prev_v = _npv(prev_r)
    for curr_r in grid[1:]:
        curr_v = _npv(curr_r)
        if not math.isfinite(prev_v) or not math.isfinite(curr_v):
            prev_r, prev_v = curr_r, curr_v
            continue
        if abs(curr_v) < 1e-9:
            return round(curr_r * 100.0, 2), ""
        if (prev_v > 0 and curr_v < 0) or (prev_v < 0 and curr_v > 0):
            try:
                root = brentq(_npv, prev_r, curr_r, xtol=1e-9, maxiter=200)
                if math.isfinite(root):
                    return round(float(root) * 100.0, 2), ""
            except Exception:
                pass
        prev_r, prev_v = curr_r, curr_v

    return None, "XIRR solver did not converge to a valid annualized rate."


# ── 2b. Historical FX Conversion Helpers ──────────────────────────────────────

def lookup_fx_on_date(
    fx_series_usd_inr: Optional[pd.Series],
    target_date: datetime.date,
) -> Optional[float]:
    """
    Looks up the USD/INR exchange rate on or immediately before `target_date`
    (forward-filling across weekends and market holidays).
    Returns None if the historical FX series is unavailable.
    """
    if fx_series_usd_inr is None or fx_series_usd_inr.dropna().empty:
        return None
    s = fx_series_usd_inr.dropna().astype(float).sort_index()
    idx_dates = pd.to_datetime(s.index).tz_localize(None)
    s_norm = pd.Series(s.values, index=idx_dates)
    ts = pd.Timestamp(target_date)
    prior = s_norm.loc[:ts]
    if not prior.empty:
        val = float(prior.iloc[-1])
        return val if (math.isfinite(val) and val > 0) else None
    # If target_date predates earliest FX bar, return earliest known FX rate
    first = float(s_norm.iloc[0])
    return first if (math.isfinite(first) and first > 0) else None


def convert_price_series_to_base(
    price_series_map: Dict[str, pd.Series],
    holding_currencies: Dict[str, str],
    fx_series_usd_inr: Optional[pd.Series],
    base_currency: str,
) -> Tuple[Dict[str, pd.Series], bool, str]:
    """
    Converts every holding's price series to ONE `base_currency` ("INR" or "USD")
    using the historical USD/INR series aligned on dates (forward-filled across holidays).

    Returns (converted_map, fx_applied, fx_note).
    If a holding requires FX conversion and historical FX is missing, that holding
    is omitted from `converted_map` with an explanatory note rather than mixing currencies.
    """
    converted: Dict[str, pd.Series] = {}
    fx_applied = False
    fx_missing_tickers: List[str] = []

    fx_norm: Optional[pd.Series] = None
    if fx_series_usd_inr is not None and not fx_series_usd_inr.dropna().empty:
        f = fx_series_usd_inr.dropna().astype(float).sort_index()
        fx_norm = pd.Series(f.values, index=pd.to_datetime(f.index).tz_localize(None))
        fx_norm = fx_norm[~fx_norm.index.duplicated(keep="last")]

    for ticker, series in price_series_map.items():
        if series is None or series.dropna().empty:
            continue
        s = series.dropna().astype(float).sort_index()
        s_norm = pd.Series(s.values, index=pd.to_datetime(s.index).tz_localize(None))
        s_norm = s_norm[~s_norm.index.duplicated(keep="last")]
        curr = holding_currencies.get(ticker, "USD")

        if curr == base_currency:
            converted[ticker] = s_norm
            continue

        if fx_norm is None:
            fx_missing_tickers.append(ticker)
            continue

        # Align FX to holding dates with forward-fill across holidays (and bfill for leading holiday)
        union_idx = s_norm.index.union(fx_norm.index).sort_values()
        fx_aligned = fx_norm.reindex(union_idx).ffill().bfill().reindex(s_norm.index)
        if fx_aligned.isna().all():
            fx_missing_tickers.append(ticker)
            continue

        if curr == "USD" and base_currency == "INR":
            converted[ticker] = (s_norm * fx_aligned).dropna()
            fx_applied = True
        elif curr == "INR" and base_currency == "USD":
            converted[ticker] = (s_norm / fx_aligned).dropna()
            fx_applied = True
        else:
            converted[ticker] = s_norm

    note = ""
    if fx_applied:
        note = f"All holding prices converted to {base_currency} using historical daily USD/INR (INR=X), forward-filled across holidays; currency moves are included in returns."
    if fx_missing_tickers:
        miss_note = f"Historical USD/INR (INR=X) unavailable for {', '.join(fx_missing_tickers)}; excluded to avoid mixing currencies."
        note = f"{note} {miss_note}".strip()
    return converted, fx_applied, note


# ── 3. Portfolio Risk Metrics & Correlation Heatmap ───────────────────────────

def compute_portfolio_risk(
    price_series_map: Dict[str, pd.Series],
    weights: Dict[str, float],
    benchmark_series: Optional[pd.Series],
    risk_free_rate: float,
    min_days: int = 30,
) -> Dict[str, Any]:
    """
    Computes weights-based portfolio risk metrics by applying current weights to
    historical daily prices. Excludes holdings with fewer than `min_days` bars
    and reports them explicitly.
    """
    excluded: List[Dict[str, str]] = []
    valid_series: Dict[str, pd.Series] = {}

    for ticker, w in weights.items():
        if w <= 0:
            continue
        s = price_series_map.get(ticker)
        if s is None or s.dropna().empty:
            excluded.append({"ticker": ticker, "reason": "No historical price data returned"})
            continue
        clean_s = s.dropna().astype(float)
        if len(clean_s) < min_days:
            excluded.append({
                "ticker": ticker,
                "reason": f"Only {len(clean_s)} trading days available (minimum {min_days} required)",
            })
            continue
        valid_series[ticker] = clean_s

    if not valid_series:
        return {
            "included_tickers": [],
            "excluded_holdings": excluded,
            "data_points": 0,
            "annualized_return_pct": None,
            "annualized_volatility_pct": None,
            "max_drawdown_pct": None,
            "sharpe_ratio": None,
            "beta": None,
            "var_95_1d_pct": None,
            "var_99_1d_pct": None,
            "correlation_matrix": {},
            "note": "Insufficient historical price data across holdings to compute portfolio risk.",
        }

    # Align on common dates across included holdings
    price_df = pd.DataFrame(valid_series).dropna()
    if len(price_df) < min_days:
        return {
            "included_tickers": list(valid_series.keys()),
            "excluded_holdings": excluded,
            "data_points": len(price_df),
            "annualized_return_pct": None,
            "annualized_volatility_pct": None,
            "max_drawdown_pct": None,
            "sharpe_ratio": None,
            "beta": None,
            "var_95_1d_pct": None,
            "var_99_1d_pct": None,
            "correlation_matrix": {},
            "note": f"Only {len(price_df)} overlapping trading days across included holdings (minimum {min_days} required).",
        }

    returns_df = price_df.pct_change().dropna()
    included = list(returns_df.columns)

    # Re-normalize weights over included holdings
    raw_w = np.array([weights[t] for t in included], dtype=float)
    w_sum = float(raw_w.sum())
    norm_w = raw_w / w_sum if w_sum > 0 else np.ones(len(included)) / len(included)

    port_ret = returns_df.values @ norm_w
    port_series = pd.Series(port_ret, index=returns_df.index)

    ann_ret = float(port_series.mean() * 252)
    ann_vol = float(port_series.std(ddof=1) * math.sqrt(252)) if len(port_series) > 1 else 0.0
    sharpe = (ann_ret - risk_free_rate) / ann_vol if ann_vol > 1e-9 else 0.0

    # Max drawdown from cumulative wealth curve
    cum = (1.0 + port_series).cumprod()
    running_max = cum.cummax()
    dd = (cum - running_max) / running_max
    max_dd_pct = float(dd.min() * 100.0) if not dd.empty else 0.0

    # Historical 1-day 95% and 99% VaR (reported as positive loss %)
    var_95 = float(abs(min(0.0, np.percentile(port_ret, 5))) * 100.0)
    var_99 = float(abs(min(0.0, np.percentile(port_ret, 1))) * 100.0)

    # Beta vs benchmark
    beta: Optional[float] = None
    if benchmark_series is not None and not benchmark_series.dropna().empty:
        bench_ret = benchmark_series.dropna().astype(float).pct_change().dropna()
        aligned = pd.concat([port_series.rename("port"), bench_ret.rename("bench")], axis=1).dropna()
        if len(aligned) >= 20:
            cov_m = np.cov(aligned["port"].values, aligned["bench"].values)
            bench_var = float(cov_m[1, 1])
            if bench_var > 1e-12:
                beta = round(float(cov_m[0, 1] / bench_var), 2)

    # Pairwise Pearson correlation matrix
    corr_df = returns_df.corr().fillna(0.0)
    corr_matrix: Dict[str, Dict[str, float]] = {
        t1: {t2: round(float(corr_df.loc[t1, t2]), 3) for t2 in included}
        for t1 in included
    }

    return {
        "included_tickers": included,
        "excluded_holdings": excluded,
        "data_points": len(returns_df),
        "annualized_return_pct": round(ann_ret * 100.0, 2),
        "annualized_volatility_pct": round(ann_vol * 100.0, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "sharpe_ratio": round(sharpe, 2),
        "beta": beta,
        "var_95_1d_pct": round(var_95, 2),
        "var_99_1d_pct": round(var_99, 2),
        "correlation_matrix": corr_matrix,
        "note": "",
    }


# ── 4. Allocation & Concentration Warnings ────────────────────────────────────

def compute_allocation_and_concentration(
    holdings: Sequence[Dict[str, Any]],
    stock_threshold_pct: float = 25.0,
    sector_threshold_pct: float = 40.0,
) -> Dict[str, Any]:
    """
    Computes holding-level and sector-level percentage weights and emits purely
    descriptive concentration notices when thresholds are exceeded.

    Each holding dict must provide: {ticker, sector, value_in_common_currency}.
    """
    total_val = sum(float(h.get("value", 0.0) or 0.0) for h in holdings)
    if total_val <= 0:
        return {"by_holding": [], "by_sector": [], "warnings": []}

    by_holding = []
    sector_totals: Dict[str, float] = {}
    for h in holdings:
        val = float(h.get("value", 0.0) or 0.0)
        weight_pct = round((val / total_val) * 100.0, 2)
        sec = (h.get("sector") or "").strip() or "Unknown"
        by_holding.append({
            "ticker": h["ticker"],
            "sector": sec,
            "value": round(val, 2),
            "weight_pct": weight_pct,
        })
        sector_totals[sec] = sector_totals.get(sec, 0.0) + val

    by_holding.sort(key=lambda x: x["weight_pct"], reverse=True)
    by_sector = sorted(
        [
            {
                "sector": sec,
                "value": round(v, 2),
                "weight_pct": round((v / total_val) * 100.0, 2),
            }
            for sec, v in sector_totals.items()
        ],
        key=lambda x: x["weight_pct"],
        reverse=True,
    )

    warnings: List[Dict[str, Any]] = []
    for item in by_holding:
        if item["weight_pct"] > stock_threshold_pct:
            warnings.append({
                "kind": "single_stock",
                "target": item["ticker"],
                "weight_pct": item["weight_pct"],
                "threshold_pct": stock_threshold_pct,
                "message": (
                    f"{item['ticker']} accounts for {item['weight_pct']:.1f}% of valued holdings, "
                    f"exceeding the {stock_threshold_pct:.1f}% single-stock concentration threshold."
                ),
            })

    for item in by_sector:
        if item["weight_pct"] > sector_threshold_pct:
            warnings.append({
                "kind": "sector",
                "target": item["sector"],
                "weight_pct": item["weight_pct"],
                "threshold_pct": sector_threshold_pct,
                "message": (
                    f"Sector '{item['sector']}' accounts for {item['weight_pct']:.1f}% of valued holdings, "
                    f"exceeding the {sector_threshold_pct:.1f}% sector concentration threshold."
                ),
            })

    return {
        "by_holding": by_holding,
        "by_sector": by_sector,
        "warnings": warnings,
    }


# ── 5. Broker CSV Parser (Zerodha, Groww, Generic) ────────────────────────────

_ZERODHA_ALIASES = {
    "ticker": ["instrument", "symbol", "trading symbol", "tradingsymbol"],
    "quantity": ["qty.", "qty", "quantity", "net qty"],
    "avg_cost": ["avg. cost", "avg cost", "average cost", "buy avg"],
}

_GROWW_ALIASES = {
    "ticker": ["symbol", "trading symbol", "stock symbol", "stock name", "company", "ticker"],
    "quantity": ["quantity", "qty", "shares", "units"],
    "avg_cost": ["average buy price", "avg buy price", "avg price", "buy avg", "avg. price", "average price"],
}

_GENERIC_ALIASES = {
    "ticker": ["ticker", "symbol", "instrument", "stock", "code"],
    "quantity": ["quantity", "qty", "qty.", "shares", "units"],
    "avg_cost": ["avg_cost", "avg cost", "avg. cost", "average_cost", "price", "buy_price", "average buy price"],
    "fees": ["fees", "brokerage", "commission"],
    "currency": ["currency", "curr"],
    "note": ["note", "notes"],
}


def detect_csv_format_and_mapping(headers: List[str]) -> Tuple[str, Dict[str, Optional[str]]]:
    """Auto-detects broker CSV format (zerodha, groww, generic) and best-fit column mapping."""
    lower_map = {h.strip().lower(): h for h in headers if h and h.strip()}

    def _find(candidates: List[str]) -> Optional[str]:
        for c in candidates:
            if c in lower_map:
                return lower_map[c]
        return None

    # Check Zerodha signature ("Instrument", "Qty.", "Avg. cost")
    if "instrument" in lower_map and ("qty." in lower_map or "avg. cost" in lower_map):
        fmt = "zerodha"
        mapping = {
            "ticker": _find(_ZERODHA_ALIASES["ticker"]),
            "quantity": _find(_ZERODHA_ALIASES["quantity"]),
            "avg_cost": _find(_ZERODHA_ALIASES["avg_cost"]),
            "fees": _find(_GENERIC_ALIASES["fees"]),
            "currency": _find(_GENERIC_ALIASES["currency"]),
            "note": _find(_GENERIC_ALIASES["note"]),
        }
        return fmt, mapping

    # Check Groww signature
    if "average buy price" in lower_map or "stock name" in lower_map or "avg buy price" in lower_map:
        fmt = "groww"
        mapping = {
            "ticker": _find(_GROWW_ALIASES["ticker"]),
            "quantity": _find(_GROWW_ALIASES["quantity"]),
            "avg_cost": _find(_GROWW_ALIASES["avg_cost"]),
            "fees": _find(_GENERIC_ALIASES["fees"]),
            "currency": _find(_GENERIC_ALIASES["currency"]),
            "note": _find(_GENERIC_ALIASES["note"]),
        }
        return fmt, mapping

    # Generic fallback
    mapping = {
        "ticker": _find(_GENERIC_ALIASES["ticker"]),
        "quantity": _find(_GENERIC_ALIASES["quantity"]),
        "avg_cost": _find(_GENERIC_ALIASES["avg_cost"]),
        "fees": _find(_GENERIC_ALIASES["fees"]),
        "currency": _find(_GENERIC_ALIASES["currency"]),
        "note": _find(_GENERIC_ALIASES["note"]),
    }
    return "generic", mapping


def normalize_broker_ticker(raw_symbol: str, default_exchange: str = "NS") -> Tuple[str, str]:
    """
    Normalizes a broker symbol to a Yahoo Finance ticker and inferred currency.
    default_exchange: "NS" (append .NS to bare symbols), "BO" (append .BO), or "NONE" (leave bare for US).
    """
    clean = raw_symbol.strip().upper().replace(" ", "")
    # Strip Zerodha series suffix like "-EQ"
    if clean.endswith("-EQ"):
        clean = clean[:-3]
    if clean.endswith(".NS") or clean.endswith(".BO"):
        return clean, "INR"
    if default_exchange == "NS":
        return f"{clean}.NS", "INR"
    if default_exchange == "BO":
        return f"{clean}.BO", "INR"
    return clean, "USD"


def parse_broker_csv(
    csv_text: str,
    column_mapping: Optional[Dict[str, Optional[str]]] = None,
    default_exchange: str = "NS",
    existing_signatures: Optional[set] = None,
) -> Dict[str, Any]:
    """
    Parses a broker holdings CSV entirely in memory (never stores file on disk).
    Returns detected format, headers, effective mapping, and preview rows with
    row-level validation errors and duplicate detection.
    """
    text = (csv_text or "").lstrip("\ufeff").strip()
    if not text:
        raise ValueError("CSV content is empty.")

    reader = csv.DictReader(io.StringIO(text))
    headers = [h for h in (reader.fieldnames or []) if h is not None]
    if not headers:
        raise ValueError("CSV header row could not be parsed.")

    detected_format, auto_mapping = detect_csv_format_and_mapping(headers)
    eff_mapping = dict(auto_mapping)
    if column_mapping:
        for k, v in column_mapping.items():
            if k in eff_mapping and v:
                eff_mapping[k] = v

    existing_sigs = set(existing_signatures or set())
    seen_in_csv: set = set()
    rows: List[Dict[str, Any]] = []

    def _clean_num(val: Any) -> Optional[float]:
        if val is None:
            return None
        s = str(val).strip().replace(",", "").replace("₹", "").replace("$", "")
        if not s:
            return None
        try:
            fv = float(s)
            return fv if math.isfinite(fv) else None
        except ValueError:
            return None

    for idx, raw_row in enumerate(reader, start=1):
        # Skip completely blank lines
        if not any((v or "").strip() for v in raw_row.values()):
            continue

        row_errors: List[str] = []
        raw_sym = (raw_row.get(eff_mapping["ticker"]) or "").strip() if eff_mapping.get("ticker") else ""
        qty_raw = raw_row.get(eff_mapping["quantity"]) if eff_mapping.get("quantity") else None
        cost_raw = raw_row.get(eff_mapping["avg_cost"]) if eff_mapping.get("avg_cost") else None
        fees_raw = raw_row.get(eff_mapping["fees"]) if eff_mapping.get("fees") else None
        curr_raw = (raw_row.get(eff_mapping["currency"]) or "").strip().upper() if eff_mapping.get("currency") else ""
        note_raw = (raw_row.get(eff_mapping["note"]) or "").strip() if eff_mapping.get("note") else ""

        if not raw_sym:
            row_errors.append("Missing ticker/instrument symbol")
            norm_ticker, inferred_curr = "", "INR" if default_exchange in ("NS", "BO") else "USD"
        else:
            norm_ticker, inferred_curr = normalize_broker_ticker(raw_sym, default_exchange=default_exchange)
            if not _TICKER_RE.match(norm_ticker):
                row_errors.append(f"Invalid normalized ticker '{norm_ticker}'")

        currency = curr_raw if curr_raw in ("INR", "USD") else inferred_curr

        qty = _clean_num(qty_raw)
        if qty is None or qty <= 0:
            row_errors.append(f"Quantity must be positive (got {qty_raw!r})")

        avg_cost = _clean_num(cost_raw)
        if avg_cost is None or avg_cost <= 0:
            row_errors.append(f"Average cost must be positive (got {cost_raw!r})")

        fees = _clean_num(fees_raw)
        if fees is None:
            fees = 0.0
        elif fees < 0:
            row_errors.append("Fees cannot be negative")

        is_dup = False
        dup_reason = ""
        if norm_ticker and qty and avg_cost:
            sig = (norm_ticker, round(qty, 4), round(avg_cost, 2))
            if sig in existing_sigs:
                is_dup = True
                dup_reason = "Matches an existing holding transaction (possible re-import duplicate)"
            elif sig in seen_in_csv:
                is_dup = True
                dup_reason = "Duplicate row inside this CSV file"
            seen_in_csv.add(sig)

        rows.append({
            "row_number": idx,
            "raw_symbol": raw_sym,
            "ticker": norm_ticker,
            "currency": currency,
            "quantity": qty,
            "avg_cost": avg_cost,
            "fees": fees,
            "note": note_raw,
            "is_valid": len(row_errors) == 0,
            "errors": row_errors,
            "is_duplicate": is_dup,
            "duplicate_reason": dup_reason,
        })

    return {
        "detected_format": detected_format,
        "headers": headers,
        "column_mapping": eff_mapping,
        "total_rows": len(rows),
        "valid_rows": sum(1 for r in rows if r["is_valid"]),
        "invalid_rows": sum(1 for r in rows if not r["is_valid"]),
        "duplicate_rows": sum(1 for r in rows if r["is_duplicate"]),
        "rows": rows,
    }


# ── 6. Educational Mean-Variance Optimizer (SciPy SLSQP) ─────────────────────

def optimize_portfolio_weights(
    price_df: pd.DataFrame,
    current_weights: Dict[str, float],
    risk_free_rate: float = 0.05,
    max_weight: float = 0.30,
    min_days: int = 60,
    frontier_points: int = 18,
) -> Dict[str, Any]:
    """
    Educational long-only Markowitz optimizer computing:
      - Current portfolio stats
      - Minimum-variance weights (capped at max_weight)
      - Maximum-Sharpe weights (capped at max_weight)
      - Efficient frontier curve

    Requires >= 3 assets, >= min_days aligned daily returns, and max_weight * n >= 1.0.
    """
    clean_df = price_df.dropna()
    tickers = list(clean_df.columns)
    n = len(tickers)

    if n < 3:
        raise ValueError(f"Portfolio optimizer requires at least 3 holdings with price history (found {n}).")
    if len(clean_df) < min_days:
        raise ValueError(f"Optimizer requires at least {min_days} aligned trading days (found {len(clean_df)}).")

    effective_cap = max_weight
    cap_adjusted_note = ""
    if effective_cap * n < 1.0 - 1e-9:
        effective_cap = round(min(1.0, (1.0 / n) + 0.05), 4)
        cap_adjusted_note = (
            f"Requested max weight {max_weight*100:.0f}% is infeasible for {n} holdings "
            f"(minimum feasible cap is {100.0/n:.1f}%); cap adjusted to {effective_cap*100:.1f}%."
        )

    returns = clean_df.pct_change().dropna()
    mean_ret = returns.mean().values * 252.0
    cov_mat = returns.cov().values * 252.0
    # Tiny ridge for numerical stability on near-collinear synthetic/real series
    cov_mat = cov_mat + np.eye(n) * 1e-8

    def _stats(w: np.ndarray) -> Tuple[float, float, float]:
        ret = float(w @ mean_ret)
        vol = float(math.sqrt(max(0.0, float(w @ cov_mat @ w))))
        sharpe = (ret - risk_free_rate) / vol if vol > 1e-9 else 0.0
        return ret, vol, sharpe

    bounds = tuple((0.0, effective_cap) for _ in range(n))
    sum_constraint = {"type": "eq", "fun": lambda w: np.sum(w) - 1.0}
    w0 = np.ones(n) / n

    # 1. Current portfolio stats
    curr_w_raw = np.array([max(0.0, float(current_weights.get(t, 0.0))) for t in tickers], dtype=float)
    curr_w = curr_w_raw / curr_w_raw.sum() if curr_w_raw.sum() > 0 else w0
    c_ret, c_vol, c_sharpe = _stats(curr_w)

    # 2. Minimum-Variance portfolio
    res_mv = minimize(
        lambda w: float(w @ cov_mat @ w),
        w0,
        method="SLSQP",
        bounds=bounds,
        constraints=[sum_constraint],
        options={"ftol": 1e-10, "maxiter": 500},
    )
    w_mv = res_mv.x if res_mv.success else w0
    w_mv = np.clip(w_mv, 0.0, effective_cap)
    w_mv = w_mv / w_mv.sum()
    mv_ret, mv_vol, mv_sharpe = _stats(w_mv)

    # 3. Maximum-Sharpe portfolio (minimize negative Sharpe)
    res_ms = minimize(
        lambda w: -_stats(w)[2],
        w0,
        method="SLSQP",
        bounds=bounds,
        constraints=[sum_constraint],
        options={"ftol": 1e-10, "maxiter": 500},
    )
    w_ms = res_ms.x if res_ms.success else w_mv
    w_ms = np.clip(w_ms, 0.0, effective_cap)
    w_ms = w_ms / w_ms.sum()
    ms_ret, ms_vol, ms_sharpe = _stats(w_ms)

    # 4. Maximum feasible return under weight cap (for frontier upper bound)
    res_maxret = minimize(
        lambda w: -float(w @ mean_ret),
        w0,
        method="SLSQP",
        bounds=bounds,
        constraints=[sum_constraint],
        options={"ftol": 1e-10, "maxiter": 300},
    )
    max_feasible_ret = float(res_maxret.x @ mean_ret) if res_maxret.success else max(mv_ret, ms_ret)

    # 5. Efficient Frontier
    frontier: List[Dict[str, float]] = []
    lo_r = mv_ret
    hi_r = max(lo_r + 1e-4, max_feasible_ret)
    for target_r in np.linspace(lo_r, hi_r, frontier_points):
        res_f = minimize(
            lambda w: float(w @ cov_mat @ w),
            w_mv,
            method="SLSQP",
            bounds=bounds,
            constraints=[
                sum_constraint,
                {"type": "eq", "fun": lambda w, tr=target_r: float(w @ mean_ret) - tr},
            ],
            options={"ftol": 1e-9, "maxiter": 300},
        )
        if res_f.success:
            fr_ret, fr_vol, fr_sharpe = _stats(res_f.x)
            frontier.append({
                "expected_return_pct": round(fr_ret * 100.0, 2),
                "volatility_pct": round(fr_vol * 100.0, 2),
                "sharpe_ratio": round(fr_sharpe, 2),
            })

    def _pack(w: np.ndarray, ret: float, vol: float, sharpe: float) -> Dict[str, Any]:
        return {
            "expected_return_pct": round(ret * 100.0, 2),
            "volatility_pct": round(vol * 100.0, 2),
            "sharpe_ratio": round(sharpe, 2),
            "weights": {t: round(float(wt) * 100.0, 2) for t, wt in zip(tickers, w)},
        }

    return {
        "tickers": tickers,
        "data_points": len(returns),
        "risk_free_rate_pct": round(risk_free_rate * 100.0, 2),
        "max_weight_pct": round(effective_cap * 100.0, 2),
        "cap_adjusted_note": cap_adjusted_note,
        "current_portfolio": _pack(curr_w, c_ret, c_vol, c_sharpe),
        "min_variance": _pack(w_mv, mv_ret, mv_vol, mv_sharpe),
        "max_sharpe": _pack(w_ms, ms_ret, ms_vol, ms_sharpe),
        "efficient_frontier": frontier,
    }
