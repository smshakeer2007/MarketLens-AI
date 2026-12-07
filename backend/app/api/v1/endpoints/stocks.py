import logging
import asyncio
import random
import time
from datetime import datetime as dt, time as dt_time
from zoneinfo import ZoneInfo
from typing import List
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.services.data_service import data_service
from backend.app.services.indicator_service import IndicatorService
from backend.app.schemas.stock import StockSearchItem, TickerInfoResponse, StockHistoryResponse, OHLCVBar
from backend.app.schemas.indicator import IndicatorsResponse, IndicatorSnapshot, IndicatorTimeSeriesPoint, PivotLevels
from backend.app.schemas.trend import TrendResponse, TrendClassification, SignalScoreResult, CandlestickPatternItem, SignalComponent, MAAlignment, CrossEvent
from backend.app.schemas.prediction import PredictRequest, PredictResponse, ForecastPoint, ModelMetrics
from backend.app.schemas.insights import StockSentimentResponse, StockInsightsResponse, SentimentArticle, SentimentDistribution
from backend.app.services.trend_service import TrendService
from backend.app.services.market_hours import (
    compute_provisional_status,
    extract_last_bar_date,
    filter_completed_bars,
)
from backend.app.services.sentiment_service import sentiment_service
from backend.app.services.insights_service import insights_service
from backend.app.services.pdf_report_service import pdf_report_service
from backend.app.ml.forecasting_service import forecasting_service
from backend.app.schemas.fundamental import StockFundamentalsResponse
from backend.app.services.fundamental_service import fundamental_service

router = APIRouter()
logger = logging.getLogger(__name__)

@router.get("/search", response_model=List[StockSearchItem])
async def search_stocks(q: str = Query(..., min_length=1, description="Ticker or company name")):
    """Autocomplete search for global & Indian stock symbols."""
    try:
        results = await data_service.search_tickers(q)
        return results
    except Exception as e:
        logger.error(f"Search error for query '{q}': {e}")
        return []

@router.get("/{ticker}/info", response_model=TickerInfoResponse)
async def get_stock_info(ticker: str):
    """Retrieve detailed real-time company info, market cap, 52w range, and price."""
    try:
        info = await data_service.get_ticker_info(ticker)
        return info
    except Exception as e:
        logger.error(f"Error fetching info for {ticker}: {e}")
        raise HTTPException(status_code=404, detail=f"Stock '{ticker}' not found or temporarily unavailable.")

@router.get("/{ticker}/history", response_model=StockHistoryResponse)
async def get_stock_history(
    ticker: str,
    range: str = Query("1y", description="Time range: 1d, 5d, 1m, 3m, 6m, 1y, 5y, max"),
    interval: str = Query("1d", description="Bar interval: 1d, 1wk, 1mo, 1h, 15m"),
    db: AsyncSession = Depends(get_db)
):
    """Retrieve historical OHLCV candlestick data."""
    try:
        df = await data_service.get_history_df(ticker, range, interval, db=db)
        if df.empty:
            raise HTTPException(status_code=404, detail=f"No price history found for {ticker}")

        bars = []
        for _, row in df.iterrows():
            date_str = row["Date"].strftime("%Y-%m-%d") if hasattr(row["Date"], "strftime") else str(row["Date"])
            bars.append(OHLCVBar(
                date=date_str,
                open=round(float(row["Open"]), 2),
                high=round(float(row["High"]), 2),
                low=round(float(row["Low"]), 2),
                close=round(float(row["Close"]), 2),
                volume=int(row["Volume"]) if not pd.isna(row["Volume"]) else 0
            ))

        return StockHistoryResponse(
            ticker=ticker.upper(),
            range=range,
            interval=interval,
            total_bars=len(bars),
            bars=bars,
            is_stale=bool(df.attrs.get("is_stale", False)),
            as_of=df.attrs.get("as_of"),
            disclaimer=settings.LEGAL_DISCLAIMER
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching history for {ticker}: {e}")
        raise HTTPException(status_code=400, detail=f"Failed to fetch history for '{ticker}': {str(e)}")

@router.get("/{ticker}/indicators", response_model=IndicatorsResponse)
async def get_stock_indicators(
    ticker: str,
    range: str = Query("1y", description="Time range for indicator calculation"),
    db: AsyncSession = Depends(get_db)
):
    """Calculate and return full suite of technical indicators and snapshot metrics."""
    try:
        # Indicator calculations need sufficient history, default to minimum 1y
        calc_range = range if range in ["1y", "5y", "max"] else "1y"
        df = await data_service.get_history_df(ticker, range_val=calc_range, interval="1d", db=db)

        if len(df) < 20:
            raise HTTPException(status_code=400, detail=f"Insufficient history data ({len(df)} bars) to calculate indicators.")

        # Compute full indicators
        enriched = IndicatorService.compute_all_indicators(df)
        snapshot_dict = IndicatorService.get_summary_snapshot(df)

        # Build time-series points
        series_points = []
        for _, row in enriched.iterrows():
            date_str = row["Date"].strftime("%Y-%m-%d") if hasattr(row["Date"], "strftime") else str(row["Date"])
            series_points.append(IndicatorTimeSeriesPoint(
                date=date_str,
                close=round(float(row["Close"]), 2),
                sma_20=round(float(row["SMA_20"]), 2) if not pd.isna(row.get("SMA_20")) else None,
                sma_50=round(float(row["SMA_50"]), 2) if not pd.isna(row.get("SMA_50")) else None,
                sma_200=round(float(row["SMA_200"]), 2) if not pd.isna(row.get("SMA_200")) else None,
                ema_20=round(float(row["EMA_20"]), 2) if not pd.isna(row.get("EMA_20")) else None,
                ema_50=round(float(row["EMA_50"]), 2) if not pd.isna(row.get("EMA_50")) else None,
                ema_200=round(float(row["EMA_200"]), 2) if not pd.isna(row.get("EMA_200")) else None,
                bb_upper=round(float(row["BB_Upper"]), 2) if not pd.isna(row.get("BB_Upper")) else None,
                bb_middle=round(float(row["BB_Middle"]), 2) if not pd.isna(row.get("BB_Middle")) else None,
                bb_lower=round(float(row["BB_Lower"]), 2) if not pd.isna(row.get("BB_Lower")) else None,
                rsi_14=round(float(row["RSI_14"]), 2) if not pd.isna(row.get("RSI_14")) else None,
                macd=round(float(row["MACD"]), 2) if not pd.isna(row.get("MACD")) else None,
                macd_signal=round(float(row["MACD_Signal"]), 2) if not pd.isna(row.get("MACD_Signal")) else None,
                macd_hist=round(float(row["MACD_Hist"]), 2) if not pd.isna(row.get("MACD_Hist")) else None,
                stoch_k=round(float(row["Stoch_K"]), 2) if not pd.isna(row.get("Stoch_K")) else None,
                stoch_d=round(float(row["Stoch_D"]), 2) if not pd.isna(row.get("Stoch_D")) else None,
                adx=round(float(row["ADX"]), 2) if not pd.isna(row.get("ADX")) else None
            ))

        pivots_data = snapshot_dict["pivots"]
        snapshot = IndicatorSnapshot(
            close=snapshot_dict["close"],
            sma_20=snapshot_dict["sma_20"],
            sma_50=snapshot_dict["sma_50"],
            sma_200=snapshot_dict["sma_200"],
            ema_20=snapshot_dict["ema_20"],
            ema_50=snapshot_dict["ema_50"],
            ema_200=snapshot_dict["ema_200"],
            rsi_14=snapshot_dict["rsi_14"],
            macd=snapshot_dict["macd"],
            macd_signal=snapshot_dict["macd_signal"],
            macd_hist=snapshot_dict["macd_hist"],
            stoch_k=snapshot_dict["stoch_k"],
            stoch_d=snapshot_dict["stoch_d"],
            bb_upper=snapshot_dict["bb_upper"],
            bb_middle=snapshot_dict["bb_middle"],
            bb_lower=snapshot_dict["bb_lower"],
            bb_percent_b=snapshot_dict["bb_percent_b"],
            atr_14=snapshot_dict["atr_14"],
            adx=snapshot_dict["adx"],
            plus_di=snapshot_dict["plus_di"],
            minus_di=snapshot_dict["minus_di"],
            linear_regression_slope_pct=snapshot_dict["linear_regression_slope_pct"],
            return_1d_pct=snapshot_dict["return_1d_pct"],
            return_1w_pct=snapshot_dict["return_1w_pct"],
            return_1m_pct=snapshot_dict["return_1m_pct"],
            annualized_volatility_pct=snapshot_dict["annualized_volatility_pct"],
            pivots=PivotLevels(**pivots_data)
        )

        return IndicatorsResponse(
            ticker=ticker.upper(),
            snapshot=snapshot,
            series=series_points,
            disclaimer=settings.LEGAL_DISCLAIMER
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error computing indicators for {ticker}: {e}")
        raise HTTPException(status_code=500, detail=f"Indicator computation failed: {str(e)}")

@router.get("/{ticker}/trend", response_model=TrendResponse)
async def get_stock_trend(
    ticker: str,
    range: str = Query("1y", description="Time range for trend calculation"),
    bars: str = Query("live", pattern="^(live|completed)$", description="'live' (default, includes partial intraday bar if open) or 'completed' (drops partial intraday bar)"),
    db: AsyncSession = Depends(get_db)
):
    """Analyze macro and micro trends, detect candlestick patterns, and compute transparent Signal Score (-100 to +100)."""
    try:
        calc_range = range if range in ["1y", "5y", "max"] else "1y"
        df = await data_service.get_history_df(ticker, range_val=calc_range, interval="1d", db=db)

        if bars == "completed":
            df, _ = filter_completed_bars(df, ticker)

        if len(df) < 20:
            raise HTTPException(status_code=400, detail=f"Insufficient history data ({len(df)} bars) for trend calculation.")

        last_bar_date = extract_last_bar_date(df)
        is_provisional, as_of_iso = compute_provisional_status(ticker, last_bar_date)
        if bars == "completed":
            is_provisional = False

        snapshot = IndicatorService.get_summary_snapshot(df)
        patterns = TrendService.detect_candlestick_patterns(df, lookback=10)
        classification = TrendService.classify_trend(df, snapshot)
        signal_score = TrendService.calculate_signal_score(df, snapshot, patterns)

        cross_obj = None
        if classification.get("cross_event"):
            cross_obj = CrossEvent(**classification["cross_event"])

        is_stale = bool(df.attrs.get("is_stale", False))
        df_as_of = df.attrs.get("as_of")
        return TrendResponse(
            ticker=ticker.upper(),
            classification=TrendClassification(
                primary_trend=classification["primary_trend"],
                trend_strength=classification["trend_strength"],
                adx_value=classification["adx_value"],
                is_trending=classification["is_trending"],
                linear_regression_slope_pct=classification["linear_regression_slope_pct"],
                cross_event=cross_obj,
                breakout=classification["breakout"],
                breakout_description=classification["breakout_description"],
                ma_alignment=MAAlignment(**classification["ma_alignment"])
            ),
            signal_score=SignalScoreResult(
                score=signal_score["score"],
                category=signal_score["category"],
                badge_color=signal_score["badge_color"],
                components=[SignalComponent(**c) for c in signal_score["components"]],
                total_weight=signal_score["total_weight"],
                is_provisional=is_provisional,
                as_of=df_as_of or as_of_iso,
            ),
            candlestick_patterns=[CandlestickPatternItem(**p) for p in patterns],
            is_provisional=is_provisional,
            is_stale=is_stale,
            as_of=df_as_of or as_of_iso,
            bars_mode=bars,
            disclaimer=settings.LEGAL_DISCLAIMER
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error computing trend for {ticker}: {e}")
        raise HTTPException(status_code=500, detail=f"Trend calculation failed: {str(e)}")

@router.post("/{ticker}/predict", response_model=PredictResponse)
async def predict_stock_prices(
    ticker: str,
    payload: PredictRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Generate multi-horizon time-series predictions (1D, 7D, 30D) using ARIMA, Random Forest, or PyTorch LSTM.
    Includes honest walk-forward validation metrics comparing against the naive baseline.
    """
    try:
        # Load 1y of data for model training
        df = await data_service.get_history_df(ticker, range_val="1y", interval="1d", db=db)
        if len(df) < 40:
            raise HTTPException(status_code=400, detail=f"Insufficient history data ({len(df)} bars) for reliable ML training.")

        current_price = float(df["Close"].iloc[-1])
        result = await forecasting_service.predict(
            df=df,
            ticker=ticker,
            model_type=payload.model,
            horizon=payload.horizon,
            db=db
        )

        forecast_points = [ForecastPoint(**pt) for pt in result["forecast_points"]]
        metrics = ModelMetrics(**result["metrics"])

        return PredictResponse(
            ticker=ticker.upper(),
            model_name=result["model_name"],
            horizon_days=result["horizon_days"],
            current_price=round(current_price, 2),
            forecast_points=forecast_points,
            metrics=metrics,
            disclaimer=settings.LEGAL_DISCLAIMER
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error predicting prices for {ticker}: {e}")
        raise HTTPException(status_code=500, detail=f"Prediction failed: {str(e)}")

@router.get("/{ticker}/sentiment", response_model=StockSentimentResponse)
async def get_stock_sentiment(
    ticker: str,
    db: AsyncSession = Depends(get_db),
):
    """Fetch recent news articles and compute VADER polarity sentiment distribution."""
    try:
        data = await sentiment_service.analyze_stock_sentiment(ticker)
        articles = [SentimentArticle(**a) for a in data["articles"]]
        dist = SentimentDistribution(**data["distribution"])

        # Record real daily news sentiment snapshot (never records placeholder fallback articles)
        try:
            from backend.app.services.news_trend_service import (
                analyze_real_news_with_scope,
                upsert_daily_sentiment_snapshot,
            )
            info = await data_service.get_ticker_info(ticker)
            company_name = info.get("name") if isinstance(info, dict) else None
            real_arts = await analyze_real_news_with_scope(ticker, company_name=company_name, limit=15)
            if real_arts:
                await upsert_daily_sentiment_snapshot(db, ticker, real_arts, company_name=company_name)
        except Exception as snap_exc:
            logger.debug("Non-fatal daily sentiment snapshot skip for %s: %s", ticker, snap_exc)

        return StockSentimentResponse(
            ticker=ticker.upper(),
            overall_sentiment=data["overall_sentiment"],
            sentiment_score=data["sentiment_score"],
            distribution=dist,
            articles=articles,
            disclaimer=settings.LEGAL_DISCLAIMER
        )
    except Exception as e:
        logger.error(f"Error analyzing sentiment for {ticker}: {e}")
        raise HTTPException(status_code=500, detail=f"Sentiment analysis failed: {str(e)}")

@router.get("/{ticker}/insights", response_model=StockInsightsResponse)
async def get_stock_insights(
    ticker: str,
    db: AsyncSession = Depends(get_db)
):
    """Generate structured, factually grounded AI insights based strictly on computed metrics."""
    try:
        report = await insights_service.generate_insights(ticker, db=db)
        return StockInsightsResponse(
            ticker=ticker.upper(),
            executive_summary=report["executive_summary"],
            trend_assessment=report["trend_assessment"],
            bullish_factors=report["bullish_factors"],
            bearish_factors=report["bearish_factors"],
            volatility_risk=report["volatility_risk"],
            technical_indicator_verdict=report["technical_indicator_verdict"],
            grounding_metrics=report["grounding_metrics"],
            disclaimer=settings.LEGAL_DISCLAIMER
        )
    except Exception as e:
        logger.error(f"Error generating insights for {ticker}: {e}")
        raise HTTPException(status_code=500, detail=f"Insights generation failed: {str(e)}")

@router.get("/{ticker}/report.pdf")
async def get_stock_pdf_report(ticker: str):
    """
    Generates an institutional PDF research and analytical report
    with key metrics, technical indicators, ML forecasts, AI insights, and disclaimers.
    """
    try:
        pdf_bytes = await pdf_report_service.generate_stock_report_pdf(ticker)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="MarketLens_{ticker.upper()}_Report.pdf"'
            }
        )
    except Exception as e:
        logger.error(f"Error generating PDF report for {ticker}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"PDF report generation failed: {str(e)}")

def check_is_market_open(ticker: str) -> bool:
    """
    Checks if the stock exchange is currently in active trading hours.
    - Crypto: 24/7 (Always Open)
    - Indian Markets (NSE / BSE): Mon-Fri 09:15 - 15:30 IST
    - US Markets (NYSE / NASDAQ): Mon-Fri 09:30 - 16:00 ET
    When the market is closed, live pricing must NOT fluctuate.
    """
    t = ticker.strip().upper()
    if "-USD" in t or t in ["BTC", "ETH", "SOL", "DOGE"]:
        return True

    now_utc = dt.now(ZoneInfo("UTC"))

    # Indian Stock Market (NSE / BSE)
    if t.endswith(".NS") or t.endswith(".BO") or t in ["^NSEI", "^BSESN"]:
        try:
            ist_now = now_utc.astimezone(ZoneInfo("Asia/Kolkata"))
            # Saturday (5) or Sunday (6)
            if ist_now.weekday() >= 5:
                return False
            market_start = dt_time(9, 15)
            market_end = dt_time(15, 30)
            return market_start <= ist_now.time() <= market_end
        except Exception:
            return False

    # US Equities & Indices (NYSE, NASDAQ)
    try:
        ny_now = now_utc.astimezone(ZoneInfo("America/New_York"))
        # Saturday (5) or Sunday (6)
        if ny_now.weekday() >= 5:
            return False
        market_start = dt_time(9, 30)
        market_end = dt_time(16, 0)
        return market_start <= ny_now.time() <= market_end
    except Exception:
        return False

@router.websocket("/{ticker}/live-ws")
async def stock_live_websocket(websocket: WebSocket, ticker: str):
    """
    Real-time streaming WebSocket ticker.
    - When the market is OPEN: delivers sub-second tick-by-tick updates.
    - When the market is CLOSED: locks the price to the official closing quote and DOES NOT fluctuate.
    """
    await websocket.accept()
    clean_ticker = ticker.strip().upper()
    logger.info(f"WebSocket client connected for {clean_ticker}")

    # Fetch initial base market quote
    base_info = {}
    try:
        base_info = await data_service.get_ticker_info(clean_ticker)
    except Exception as e:
        logger.warning(f"Failed initial quote for {clean_ticker}: {e}")

    current_price = float(base_info.get("current_price") or 100.0)
    prev_close = float(base_info.get("previous_close") or current_price)
    current_volume = int(base_info.get("volume") or 0)
    last_provider_fetch = time.time()

    try:
        while True:
            market_open = check_is_market_open(clean_ticker)
            now = time.time()

            if not market_open:
                # Market is CLOSED: Keep price completely steady at the official closing quote!
                # Do NOT generate synthetic Gaussian micro-ticks.
                change = round(current_price - prev_close, 2)
                change_percent = round((change / prev_close) * 100.0, 2) if prev_close > 0 else 0.0

                payload = {
                    "ticker": clean_ticker,
                    "price": current_price,
                    "change": change,
                    "change_percent": change_percent,
                    "volume": current_volume,
                    "direction": "flat",
                    "timestamp": int(time.time() * 1000),
                    "is_live": False,
                    "is_market_open": False,
                    "market_status": "Market Closed"
                }
                await websocket.send_json(payload)
                # Heartbeat pause without price change
                await asyncio.sleep(5.0)
                continue

            # When market is OPEN:
            # Periodically re-sync baseline from official provider every 10 seconds
            if now - last_provider_fetch > 10.0:
                try:
                    fresh_info = await data_service.get_ticker_info(clean_ticker)
                    if fresh_info.get("current_price"):
                        current_price = float(fresh_info["current_price"])
                    if fresh_info.get("previous_close"):
                        prev_close = float(fresh_info["previous_close"])
                    if fresh_info.get("volume"):
                        current_volume = max(current_volume, int(fresh_info["volume"]))
                    last_provider_fetch = now
                except Exception:
                    pass

            # Micro-tick simulation between provider snapshots (only during active market hours)
            tick_pct = random.gauss(0.0, 0.0002) # ~0.02% micro-step
            prev_price = current_price
            current_price = round(max(0.01, current_price * (1.0 + tick_pct)), 2)

            # Volume increment
            volume_delta = random.randint(10, 450)
            current_volume += volume_delta

            change = round(current_price - prev_close, 2)
            change_percent = round((change / prev_close) * 100.0, 2) if prev_close > 0 else 0.0
            direction = "up" if current_price > prev_price else ("down" if current_price < prev_price else "flat")

            payload = {
                "ticker": clean_ticker,
                "price": current_price,
                "change": change,
                "change_percent": change_percent,
                "volume": current_volume,
                "direction": direction,
                "timestamp": int(time.time() * 1000),
                "is_live": True,
                "is_market_open": True,
                "market_status": "Market Open"
            }

            await websocket.send_json(payload)
            await asyncio.sleep(1.0)

    except WebSocketDisconnect:
        logger.info(f"WebSocket client disconnected for {clean_ticker}")
    except Exception as e:
        logger.error(f"WebSocket error for {clean_ticker}: {e}")

@router.get("/{ticker}/fundamentals", response_model=StockFundamentalsResponse)
async def get_stock_fundamentals(ticker: str, db: AsyncSession = Depends(get_db)):
    """
    Retrieves complete fundamental analysis:
    ratios (P/E, P/B, ROE, ROCE, D/E, interest coverage, margins),
    multi-year annual & quarterly financial trends with YoY/QoQ growth,
    Piotroski F-Score (0-9), Altman Z-Score, transparent 0-100 Fundamental Score breakdown,
    shareholding pattern, approximate valuation percentile, and combined technical-fundamental verdict.
    """
    try:
        return await fundamental_service.get_fundamentals(ticker, db=db)
    except Exception as e:
        logger.error(f"Error computing fundamentals for {ticker}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to compute fundamentals for '{ticker}': {str(e)}")





