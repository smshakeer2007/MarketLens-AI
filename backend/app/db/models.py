import datetime
from sqlalchemy import Column, Integer, String, Float, DateTime, Date, Text, JSON, Boolean, UniqueConstraint, ForeignKey
from backend.app.db.database import Base

class CachedPriceData(Base):
    __tablename__ = "cached_prices"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(32), index=True, nullable=False)
    range_param = Column(String(16), nullable=False)
    interval_param = Column(String(16), nullable=False)
    data = Column(JSON, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

class WatchlistItem(Base):
    __tablename__ = "watchlist"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(32), unique=True, index=True, nullable=False)
    company_name = Column(String(255), nullable=True)
    exchange = Column(String(32), nullable=True)
    added_at = Column(DateTime, default=datetime.datetime.utcnow)
    notes = Column(Text, nullable=True)

class ModelMetadata(Base):
    __tablename__ = "model_metadata"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(32), index=True, nullable=False)
    model_name = Column(String(64), nullable=False)
    horizon_days = Column(Integer, nullable=False)
    metrics = Column(JSON, nullable=False)  # MAE, RMSE, MAPE, Directional Accuracy
    beats_baseline = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

class SavedInsight(Base):
    __tablename__ = "saved_insights"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(32), index=True, nullable=False)
    summary = Column(Text, nullable=False)
    bullish_factors = Column(JSON, nullable=True)
    bearish_factors = Column(JSON, nullable=True)
    sentiment_score = Column(Float, nullable=True)
    raw_metrics = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class ScreenerSnapshot(Base):
    __tablename__ = "screener_snapshots"
    __table_args__ = (UniqueConstraint("universe_id", "ticker", name="uq_screener_universe_ticker"),)

    id = Column(Integer, primary_key=True, index=True)
    universe_id = Column(String(64), index=True, nullable=False)
    ticker = Column(String(32), index=True, nullable=False)
    company_name = Column(String(255), nullable=True)
    sector = Column(String(128), nullable=True)
    industry = Column(String(128), nullable=True)
    market = Column(String(8), nullable=False, default="US")
    currency = Column(String(12), nullable=False, default="USD")
    is_financial_sector = Column(Boolean, nullable=False, default=False)

    # Price & technicals
    price = Column(Float, nullable=True)
    change_pct_1d = Column(Float, nullable=True)
    signal_score = Column(Float, nullable=True)  # Default: completed daily bars basis
    live_signal_score = Column(Float, nullable=True)  # Optional provisional live score when refreshed intraday
    score_basis = Column(String(24), nullable=False, default="completed")
    rsi_14 = Column(Float, nullable=True)
    price_vs_sma50_pct = Column(Float, nullable=True)
    price_vs_sma200_pct = Column(Float, nullable=True)
    cross_signal = Column(String(32), nullable=True)  # "golden_cross" | "death_cross" | "none"
    cross_days_ago = Column(Integer, nullable=True)
    pct_from_52w_high = Column(Float, nullable=True)
    pct_from_52w_low = Column(Float, nullable=True)
    volume_spike_ratio = Column(Float, nullable=True)

    # Fundamentals
    pe_ratio = Column(Float, nullable=True)
    pb_ratio = Column(Float, nullable=True)
    roe = Column(Float, nullable=True)
    debt_to_equity = Column(Float, nullable=True)
    market_cap = Column(Float, nullable=True)
    dividend_yield = Column(Float, nullable=True)
    revenue_growth = Column(Float, nullable=True)
    profit_growth = Column(Float, nullable=True)
    fundamental_score = Column(Float, nullable=True)
    earnings_quality_warning = Column(Boolean, nullable=False, default=False)
    earnings_quality_note = Column(String(512), nullable=True)

    updated_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class ScreenerRefreshRun(Base):
    __tablename__ = "screener_refresh_runs"

    id = Column(Integer, primary_key=True, index=True)
    universe_id = Column(String(64), unique=True, index=True, nullable=False)
    status = Column(String(32), nullable=False, default="idle")  # idle | running | completed | failed
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    total_tickers = Column(Integer, nullable=False, default=0)
    processed_tickers = Column(Integer, nullable=False, default=0)
    succeeded_tickers = Column(Integer, nullable=False, default=0)
    failed_tickers = Column(Integer, nullable=False, default=0)
    failures = Column(JSON, nullable=False, default=list)
    duration_seconds = Column(Float, nullable=True)


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(32), index=True, nullable=False)
    alert_type = Column(String(64), nullable=False)
    params = Column(JSON, nullable=False, default=dict)
    status = Column(String(24), index=True, nullable=False, default="active")  # active | paused | triggered
    cooldown_minutes = Column(Integer, nullable=False, default=60)
    one_shot = Column(Boolean, nullable=False, default=True)
    last_state = Column(JSON, nullable=True)  # stores previous observed value / condition for crossing logic
    note = Column(String(512), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    last_checked_at = Column(DateTime, nullable=True)
    last_triggered_at = Column(DateTime, nullable=True)


class AlertEvent(Base):
    __tablename__ = "alert_events"

    id = Column(Integer, primary_key=True, index=True)
    alert_id = Column(Integer, index=True, nullable=False)
    ticker = Column(String(32), index=True, nullable=False)
    alert_type = Column(String(64), nullable=False)
    triggered_at = Column(DateTime, default=datetime.datetime.utcnow, index=True, nullable=False)
    message = Column(Text, nullable=False)
    trigger_values = Column(JSON, nullable=False, default=dict)
    read = Column(Boolean, index=True, nullable=False, default=False)
    delivery_status = Column(JSON, nullable=False, default=dict)


class PortfolioHolding(Base):
    __tablename__ = "portfolio_holdings"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(32), unique=True, index=True, nullable=False)
    currency = Column(String(12), nullable=False, default="USD")
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class PortfolioTransaction(Base):
    __tablename__ = "portfolio_transactions"

    id = Column(Integer, primary_key=True, index=True)
    holding_id = Column(Integer, ForeignKey("portfolio_holdings.id", ondelete="CASCADE"), index=True, nullable=False)
    tx_type = Column(String(16), nullable=False)  # "buy" | "sell"
    tx_date = Column(Date, index=True, nullable=False)
    quantity = Column(Float, nullable=False)
    price = Column(Float, nullable=False)
    fees = Column(Float, nullable=False, default=0.0)
    note = Column(String(512), nullable=True)
    source = Column(String(32), nullable=False, default="manual")  # "manual" | "csv_import" | "backup_import"
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class NewsSentimentSnapshot(Base):
    __tablename__ = "news_sentiment_snapshots"
    __table_args__ = (
        UniqueConstraint("ticker", "snapshot_date", name="uq_news_sentiment_ticker_date"),
    )

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(32), index=True, nullable=False)
    snapshot_date = Column(Date, index=True, nullable=False)
    positive_count = Column(Integer, nullable=False, default=0)
    neutral_count = Column(Integer, nullable=False, default=0)
    negative_count = Column(Integer, nullable=False, default=0)
    avg_compound = Column(Float, nullable=False, default=0.0)
    headline_count = Column(Integer, nullable=False, default=0)
    company_specific_count = Column(Integer, nullable=False, default=0)
    market_wide_count = Column(Integer, nullable=False, default=0)
    company_avg_compound = Column(Float, nullable=True)
    market_avg_compound = Column(Float, nullable=True)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)




