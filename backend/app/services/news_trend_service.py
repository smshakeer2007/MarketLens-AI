"""
Phase 8 News Sentiment Trend Over Time Service.

- Never fabricates historical sentiment or backfills missing days.
- Classifies headlines as 'company' (company-specific) vs 'market' (market-wide) using a
  simple, documented token/alias heuristic (explicitly labeled as a heuristic).
- Upserts ONE `NewsSentimentSnapshot` row per (ticker, snapshot_date) whenever real news
  is fetched, plus runs a daily background snapshot across Watchlist & Portfolio tickers.
"""
from __future__ import annotations

import datetime
import logging
import re
from typing import Any, Dict, List, Literal, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.db.models import NewsSentimentSnapshot, PortfolioHolding, WatchlistItem
from backend.app.schemas.ai_layer import NewsSentimentPoint, NewsSentimentTrendResponse
from backend.app.services.data_service import data_service
from backend.app.services.sentiment_service import sentiment_service

logger = logging.getLogger(__name__)

CLASSIFICATION_HEURISTIC_NOTE = (
    "Heuristic classification: headlines mentioning the ticker symbol, core company name words, "
    "or known brand aliases are tagged 'company-specific'; all other headlines returned for the "
    "ticker are tagged 'market-wide'."
)

EMPTY_STATE_NOTE = (
    "History starts from the first time this stock was viewed or tracked. "
    "Yahoo Finance only returns recent headlines, so past days cannot be backfilled."
)

# Common corporate aliases for accurate company-specific vs market-wide tagging
KNOWN_ALIASES: Dict[str, List[str]] = {
    "AAPL": ["apple", "iphone", "ipad", "macbook", "tim cook", "cupertino"],
    "MSFT": ["microsoft", "azure", "satya nadella", "windows", "copilot"],
    "GOOGL": ["alphabet", "google", "youtube", "waymo", "sundar pichai"],
    "GOOG": ["alphabet", "google", "youtube", "waymo"],
    "AMZN": ["amazon", "aws", "prime video", "andy jassy"],
    "META": ["meta", "facebook", "instagram", "whatsapp", "zuckerberg"],
    "NVDA": ["nvidia", "jensen huang", "blackwell", "geforce", "cuda"],
    "TSLA": ["tesla", "elon musk", "cybertruck", "model y", "model 3"],
    "HDFCBANK": ["hdfc bank", "hdfc", "hdfcbank"],
    "ICICIBANK": ["icici bank", "icici", "icicibank"],
    "SBIN": ["sbi", "state bank of india", "state bank"],
    "TCS": ["tcs", "tata consultancy", "tata consultancy services"],
    "INFY": ["infosys", "infy"],
    "RELIANCE": ["reliance", "ril", "jio", "mukesh ambani"],
    "NRBBEARING": ["nrb bearing", "nrb bearings", "nrb"],
    "TATAMOTORS": ["tata motors", "jaguar land rover", "jlr"],
    "BHARTIARTL": ["airtel", "bharti airtel", "bharti"],
    "M&M": ["mahindra", "m&m"],
    "LT": ["larsen", "toubro", "l&t"],
    "ITC": ["itc"],
    "KOTAKBANK": ["kotak", "kotak mahindra"],
    "AXISBANK": ["axis bank"],
    "BAJFINANCE": ["bajaj finance"],
    "MARUTI": ["maruti", "suzuki"],
    "SUNPHARMA": ["sun pharma", "sun pharmaceutical"],
    "WIPRO": ["wipro"],
    "HCLTECH": ["hcl tech", "hcl technologies", "hcltech"],
}

_STOP_WORDS = {
    "limited", "ltd", "inc", "corp", "corporation", "company", "co", "plc",
    "group", "holdings", "holding", "india", "indian", "the", "and", "of",
    "services", "technologies", "industries", "enterprises", "international",
    "motors", "bank", "financial", "global", "systems", "solutions",
}


def classify_headline_scope(
    title: str,
    ticker: str,
    company_name: Optional[str] = None,
    aliases: Optional[Sequence[str]] = None,
) -> Literal["company", "market"]:
    """
    Documented heuristic classifying a headline as 'company' (company-specific) or 'market'.
    """
    if not title:
        return "market"
    low = title.lower()
    clean_ticker = ticker.strip().upper()
    base_sym = clean_ticker.split(".")[0].lstrip("^")

    candidates: List[str] = []
    if len(base_sym) >= 2:
        candidates.append(base_sym.lower())
    candidates.extend(KNOWN_ALIASES.get(base_sym, []))
    if aliases:
        candidates.extend(a.lower() for a in aliases if a)

    if company_name:
        clean_name = re.sub(r"[^a-z0-9\s]", " ", company_name.lower())
        tokens = [tok for tok in clean_name.split() if len(tok) >= 3 and tok not in _STOP_WORDS]
        if tokens:
            candidates.append(tokens[0])
            if len(tokens) >= 2:
                candidates.append(f"{tokens[0]} {tokens[1]}")

    for term in dict.fromkeys(candidates):
        if not term:
            continue
        # Word-boundary match so e.g. "lt" doesn't match "result"
        if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", low):
            return "company"

    return "market"


async def analyze_real_news_with_scope(
    ticker: str,
    company_name: Optional[str] = None,
    limit: int = 12,
) -> List[Dict[str, Any]]:
    """
    Fetches REAL headlines from data_service (never fabricates placeholder articles),
    scores them with VADER+finance lexicon, and classifies company vs market scope.
    """
    raw_news = await data_service.get_news(ticker, limit=limit)
    if not raw_news:
        return []

    out: List[Dict[str, Any]] = []
    for item in raw_news:
        title = (item.get("title") or "").strip()
        if not title:
            continue
        scores = sentiment_service.analyzer.polarity_scores(title)
        compound = float(scores.get("compound", 0.0))
        if compound >= 0.10:
            label = "Bullish"
        elif compound <= -0.10:
            label = "Bearish"
        else:
            label = "Neutral"
        pub_time = item.get("publish_time", 0) or 0
        date_str = (
            datetime.datetime.fromtimestamp(pub_time, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")
            if pub_time > 0
            else "Recent"
        )
        scope = classify_headline_scope(title, ticker, company_name=company_name)
        out.append({
            "title": title,
            "link": item.get("link", "#"),
            "publisher": item.get("publisher", "Financial Press"),
            "date": date_str,
            "score": round(compound, 3),
            "sentiment": label,
            "scope": scope,
        })
    return out


async def upsert_daily_sentiment_snapshot(
    db: AsyncSession,
    ticker: str,
    articles: Sequence[Dict[str, Any]],
    company_name: Optional[str] = None,
    snapshot_date: Optional[datetime.date] = None,
) -> Optional[NewsSentimentSnapshot]:
    """
    Upserts ONE daily sentiment snapshot row for (ticker, snapshot_date) from real headlines.
    Returns None if `articles` is empty (never writes fabricated zero/fake rows).
    """
    if not articles:
        return None

    clean_ticker = ticker.strip().upper()
    snap_date = snapshot_date or datetime.datetime.now(datetime.timezone.utc).date()

    pos = 0
    neu = 0
    neg = 0
    all_scores: List[float] = []
    comp_scores: List[float] = []
    mkt_scores: List[float] = []

    for art in articles:
        sc = float(art.get("score", 0.0))
        all_scores.append(sc)
        if sc >= 0.10:
            pos += 1
        elif sc <= -0.10:
            neg += 1
        else:
            neu += 1

        scope = art.get("scope") or classify_headline_scope(
            str(art.get("title", "")), clean_ticker, company_name=company_name
        )
        if scope == "company":
            comp_scores.append(sc)
        else:
            mkt_scores.append(sc)

    avg_all = round(sum(all_scores) / len(all_scores), 3) if all_scores else 0.0
    avg_comp = round(sum(comp_scores) / len(comp_scores), 3) if comp_scores else None
    avg_mkt = round(sum(mkt_scores) / len(mkt_scores), 3) if mkt_scores else None
    now_utc = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    res = await db.execute(
        select(NewsSentimentSnapshot).where(
            NewsSentimentSnapshot.ticker == clean_ticker,
            NewsSentimentSnapshot.snapshot_date == snap_date,
        )
    )
    existing = res.scalar_one_or_none()
    if existing:
        existing.positive_count = pos
        existing.neutral_count = neu
        existing.negative_count = neg
        existing.avg_compound = avg_all
        existing.headline_count = len(all_scores)
        existing.company_specific_count = len(comp_scores)
        existing.market_wide_count = len(mkt_scores)
        existing.company_avg_compound = avg_comp
        existing.market_avg_compound = avg_mkt
        existing.updated_at = now_utc
        row = existing
    else:
        row = NewsSentimentSnapshot(
            ticker=clean_ticker,
            snapshot_date=snap_date,
            positive_count=pos,
            neutral_count=neu,
            negative_count=neg,
            avg_compound=avg_all,
            headline_count=len(all_scores),
            company_specific_count=len(comp_scores),
            market_wide_count=len(mkt_scores),
            company_avg_compound=avg_comp,
            market_avg_compound=avg_mkt,
            updated_at=now_utc,
        )
        db.add(row)

    await db.commit()
    await db.refresh(row)
    return row


async def get_sentiment_trend(
    db: AsyncSession,
    ticker: str,
    limit_days: int = 90,
    record_today_if_missing: bool = True,
) -> NewsSentimentTrendResponse:
    """
    Returns chronological stored daily sentiment snapshots for `ticker`.
    When `record_today_if_missing=True`, fetches today's real headlines once and upserts
    today's snapshot if not already recorded today. Never fabricates prior days.
    """
    clean_ticker = ticker.strip().upper()
    today_utc = datetime.datetime.now(datetime.timezone.utc).date()

    if record_today_if_missing:
        res_today = await db.execute(
            select(NewsSentimentSnapshot).where(
                NewsSentimentSnapshot.ticker == clean_ticker,
                NewsSentimentSnapshot.snapshot_date == today_utc,
            )
        )
        if res_today.scalar_one_or_none() is None:
            try:
                info = await data_service.get_ticker_info(clean_ticker)
                cname = info.get("name")
            except Exception:
                cname = None
            try:
                real_articles = await analyze_real_news_with_scope(clean_ticker, company_name=cname, limit=12)
                if real_articles:
                    await upsert_daily_sentiment_snapshot(
                        db, clean_ticker, real_articles, company_name=cname, snapshot_date=today_utc
                    )
            except Exception as exc:
                logger.warning("Could not record today's sentiment snapshot for %s: %s", clean_ticker, exc)

    stmt = (
        select(NewsSentimentSnapshot)
        .where(NewsSentimentSnapshot.ticker == clean_ticker)
        .order_by(NewsSentimentSnapshot.snapshot_date.asc())
        .limit(limit_days)
    )
    res = await db.execute(stmt)
    rows = list(res.scalars().all())

    points = [
        NewsSentimentPoint(
            date=r.snapshot_date.isoformat(),
            headline_count=r.headline_count,
            positive_count=r.positive_count,
            neutral_count=r.neutral_count,
            negative_count=r.negative_count,
            avg_compound=round(float(r.avg_compound), 3),
            company_specific_count=r.company_specific_count,
            market_wide_count=r.market_wide_count,
            company_avg_compound=round(float(r.company_avg_compound), 3) if r.company_avg_compound is not None else None,
            market_avg_compound=round(float(r.market_avg_compound), 3) if r.market_avg_compound is not None else None,
        )
        for r in rows
    ]

    return NewsSentimentTrendResponse(
        ticker=clean_ticker,
        days_collected=len(points),
        history=points,
        classification_heuristic_note=CLASSIFICATION_HEURISTIC_NOTE,
        empty_state_note=EMPTY_STATE_NOTE,
        disclaimer=settings.LEGAL_DISCLAIMER,
    )


async def snapshot_tracked_tickers_daily(db: AsyncSession) -> Dict[str, Any]:
    """
    Daily background snapshot job for all tickers in the Watchlist and Portfolio.
    Failure-isolated per ticker. Never fabricates headlines.
    """
    wl_res = await db.execute(select(WatchlistItem.ticker))
    pf_res = await db.execute(select(PortfolioHolding.ticker))
    tickers = sorted({str(r[0]).strip().upper() for r in list(wl_res.all()) + list(pf_res.all()) if r[0]})

    succeeded = 0
    failed = 0
    for t in tickers:
        try:
            try:
                info = await data_service.get_ticker_info(t)
                cname = info.get("name")
            except Exception:
                cname = None
            articles = await analyze_real_news_with_scope(t, company_name=cname, limit=12)
            if articles:
                await upsert_daily_sentiment_snapshot(db, t, articles, company_name=cname)
            succeeded += 1
        except Exception as exc:
            failed += 1
            logger.warning("Daily news sentiment snapshot failed for %s: %s", t, exc)

    return {"tracked_tickers": len(tickers), "succeeded": succeeded, "failed": failed}
