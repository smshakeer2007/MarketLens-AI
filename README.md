# MarketLens AI 📈🤖
### Quantitative Stock Market Analytics, Machine Learning Forecasting & Risk Intelligence Engine

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.0+-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.1+-EE4C2C?logo=pytorch&logoColor=white)](https://pytorch.org/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind-3.4-38B2AC?logo=tailwind-css&logoColor=white)](https://tailwindcss.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> **IMPORTANT DISCLAIMER**: **MarketLens AI is strictly an educational and analytical research platform. It is NOT financial advice, an investment recommendation, or a solicitation to buy or sell securities.** All forecasts and scores represent probabilistic mathematical evaluations based on historical price data. Financial markets involve substantial risk of capital loss.

---

## 🏛️ System Architecture

```mermaid
flowchart TD
    subgraph Data_Layer ["Data Ingestion & Persistence"]
        YF["yfinance Provider<br/>(Global & Indian Tickers)"]
        CACHE["In-Memory & SQLite Cache<br/>(TTL Backoff & Resilience)"]
        DB[("SQLite Database<br/>(SQLAlchemy Async)")]
        YF --> CACHE --> DB
    end

    subgraph Analytics_Layer ["Quantitative Analytics & ML Engine"]
        IND["Indicator Service<br/>(SMA, EMA, BB, RSI, MACD, ADX, ATR, Pivots)"]
        FUND["Fundamental Service<br/>(Ratios, Trends, Piotroski, Altman Z, 4 Pillars)"]
        TREND["Trend & Candlestick Service<br/>(Classification & Transparent Signal Score)"]
        RISK["Risk Engine<br/>(Vol, Max DD, Sharpe, Beta, VaR 95%)"]
        VALID["TimeSeriesSplit Validator<br/>(Walk-Forward, Zero Lookahead Bias)"]
        MODELS["ML Forecasters<br/>(Naive Baseline, ARIMA, Random Forest, PyTorch LSTM)"]
        SENT["Sentiment & Grounded Insights<br/>(VADER + Lexicon, Grounded LLM Provider)"]
        BACKTEST["Strategy Backtester<br/>(Signal Score Rules vs Buy & Hold)"]
    end

    subgraph API_Layer ["FastAPI Async REST API (/api/v1)"]
        EP_STOCKS["/stocks/*<br/>(Search, Info, History, Indicators, Trend, Fundamentals, Insights)"]
        EP_PREDICT["/stocks/{ticker}/predict"]
        EP_PDF["/stocks/{ticker}/report.pdf"]
        EP_COMPARE["/compare"]
        EP_BACKTEST["/backtest"]
        EP_WATCHLIST["/watchlist"]
    end

    subgraph Frontend_Layer ["Modern React + TypeScript UI"]
        DASH["Interactive Charting<br/>(TradingView Lightweight Charts v5)"]
        TECH_TAB["Technicals & Signal Score Gauge"]
        FUND_TAB["Fundamentals & Valuation Tab (4 Pillars & Trends)"]
        FC_TAB["Forecast Fan Charts (80% & 95% CI)"]
        AI_TAB["Grounded Insights & Sentiment Cards"]
        COMP_PAGE["Multi-Asset Comparison & Correlation Heatmap"]
        BT_PAGE["Backtest Simulation & Trade Log"]
        WL_PAGE["Live Portfolio Watchlist"]
    end

    DB --> IND
    DB --> FUND
    IND --> TREND
    IND --> RISK
    IND --> VALID --> MODELS
    IND --> BACKTEST
    TREND --> BACKTEST
    TREND --> SENT
    FUND --> EP_STOCKS
    
    IND --> API_Layer
    TREND --> API_Layer
    MODELS --> API_Layer
    RISK --> API_Layer
    SENT --> API_Layer
    BACKTEST --> API_Layer

    API_Layer --> Frontend_Layer
```

---

## ✨ Core Features & Capabilities

### 1. Interactive Technical Dashboard
- **TradingView Lightweight Charts v5**: High-performance interactive candlestick chart with volume histogram and timeframe selectors (1M, 3M, 6M, 1Y, 5Y, Max).
- **Overlays on Demand**: SMA (20, 50, 200), EMA (20, 50, 200), Bollinger Bands ($\pm 2\sigma$), and Support/Resistance Pivot Levels (Standard Classic).
- **Oscillator Sub-Charts**: Tabbed indicators for Wilder's 14-period RSI, MACD (12, 26, 9) with histogram momentum, and Stochastic Oscillator (%K, %D).
- **Global & Indian Market Support**: Seamless lookups for US equities (`AAPL`, `TSLA`, `NVDA`), Indian equities (`RELIANCE.NS`, `TCS.NS`, `INFY.NS`), and indices (`^NSEI`, `SPY`).

### 2. Quantitative Trend Engine & Transparent Signal Score
- **Multi-Factor Trend Classification**: Identifies primary trends (Strong Uptrend, Uptrend, Sideways/Consolidation, Downtrend, Strong Downtrend) utilizing MA alignment, ADX trend strength, and 30-day linear regression slope.
- **Pattern Recognition**: Automated detection of Doji, Hammer, Inverted Hammer, Bullish/Bearish Engulfing, and Morning/Evening Stars.
- **100% Transparent Signal Score (-100 to +100)**: Unlike "black-box" trading scores, every point is completely decomposed across 6 weighted categories:
  - Moving Average Alignment ($\pm 25\%$)
  - RSI Momentum ($\pm 20\%$)
  - MACD Acceleration ($\pm 20\%$)
  - ADX Trend Strength & Direction ($\pm 15\%$)
  - Bollinger Bands Position ($\pm 10\%$)
  - Candlestick Patterns ($\pm 10\%$)

### 3. Machine Learning Prediction & Zero-Leakage Validation
- **Engineered Lag Features**: Strictly backward-looking technical lags (returns, rolling volatility, RSI, MACD hist, BB %B).
- **Walk-Forward TimeSeriesSplit**: Zero future lookahead bias, zero random shuffling, and strict chronological training splits.
- **Ensemble of Forecasters**:
  - **Naive Persistence Baseline**: $y_{t+h} = y_t$ (the benchmark every ML model must beat).
  - **ARIMA**: Statistical autoregressive integrated moving average with confidence intervals.
  - **Random Forest**: Non-linear ensemble with bootstrap prediction variance.
  - **PyTorch LSTM**: Deep 2-layer recurrent neural network with dropout and PyTorch CPU optimization.
- **Honest Model Reliability Rating**: Computes MAE, RMSE, MAPE, and Directional Accuracy %. If a model fails to beat the Naive baseline, the UI prominently displays an **"Underperforming Baseline"** warning with full transparency.

### 4. Grounded AI Market Insights & News Sentiment
- **Strictly Grounded Analytical Reports**: Insights are generated using computed metrics (RSI, ADX, moving averages, Sharpe, forecast price) passed directly into the reasoning engine. No hallucinated prices.
- **Financial News Sentiment**: VADER NLP engine augmented with a specialized financial lexicon (`surge`, `slump`, `rally`, `plummet`, `headwinds`, `stellar`) to score recent news articles and display a visual sentiment breakdown gauge.

### 5. Multi-Asset Comparison & Risk Engine
- **Normalized Relative Return Chart**: Rebases 2 to 5 equities to 0% at common inception to directly compare trajectories over time.
- **Institutional Risk Table**: Side-by-side Annualized Volatility, Maximum Drawdown (MDD), Sharpe Ratio ($R_f = 4.5\%$), Beta vs benchmark index (`SPY` or `^NSEI`), and 1-Day 95% Historical Value at Risk (VaR).
- **Pearson Return Correlation Heatmap**: 2D pairwise correlation matrix highlighting portfolio diversification opportunities.

### 6. Quantitative Strategy Backtester (Phase 7 Upgraded)
- **Execution Realism & Zero Look-Ahead**: Signals computed from day *T* close default to filling at **day *T+1* open** (`fill_rule="next_open"`), using split- and dividend-adjusted daily OHLCV prices (`yfinance auto_adjust=True`). Legacy `same_close` mode remains opt-in solely for reproducing earlier runs and is explicitly labeled optimistic.
- **Risk Exits with Honest Daily-Bar Gap & Same-Bar Handling**: Optional Stop-Loss (% or ATR), Take-Profit (% or ATR), and monotonically ratcheting Trailing Stop (% or ATR). Overnight gaps through stops fill at the bar Open (`GAP`), and same-bar stop+target touches conservatively assume the stop hits first.
- **Position Sizing & Cost Impact**: All-In, Fixed Fraction of Equity, and Volatility-Targeted (ATR Risk %) sizing with whole-share rounding, minimum 1 share, and a strict 100% cash cap (zero leverage). Standard and India Realistic Delivery costs apply to every fill (including stops/targets), with gross-vs-net cost drag reported.
- **Out-of-Sample Split & Rolling Walk-Forward**: Chronological 70/30 split and stepping rolling walk-forward validation (`POST /api/v1/backtest/walk-forward`) that optimize thresholds strictly on training windows and apply them unchanged to test windows, reporting side-by-side IS/OOS metrics and degradation diagnostics.
- **Parameter Sweep Heatmap**: Sweeps entry/exit/stop grids (server-side hard cap: **150 combinations**) reusing precomputed Signal Scores with 15-minute caching, neighbourhood stability, greyed `<10`-trade cells, and an explicit multiple-testing overfitting warning with the IS-vs-OOS gap.
- **Monte Carlo Trade Bootstrap**: Resamples realized trade returns with replacement (default 1,000 runs, optional fixed seed, minimum 20 trades guard) to show 5th/50th/95th final equity and max drawdown percentiles and loss probability — clearly labeled as sequence-risk reshuffling assuming trade independence, not a prediction.
- **Reporting & Basket Backtests**: Underwater drawdown chart, Year × Month color-coded returns table, extended trade statistics (avg win/loss, expectancy, profit factor, max losing streak, avg hold, exposure %, `<10` trades warning), and an equal-weight **Basket Backtest** tab (up to 50 tickers from Screener Universes like NIFTY 50, Watchlist, or Custom lists) with batched download, per-ticker failure isolation, dispersion stats, progress polling, and explicit survivorship-bias warnings.

### 7. Institutional PDF Export
- Generates publication-grade research reports (`GET /api/v1/stocks/{ticker}/report.pdf`) built with ReportLab, featuring price tables, technical indicators, ML forecast cones, AI insights, and mandatory educational disclaimers.

### 8. Portfolio Watchlist
- SQLite-backed watchlist tracking real-time prices, 24-hour deltas, and live Signal Score conviction badges.

### 9. Fundamental Analysis & Valuation Intelligence (Phase 1)
- **Key Financial Ratios**: Trailing & Forward P/E, P/B, ROE, ROCE, Debt-to-Equity, Interest Coverage, Operating & Net Margins, EV/EBITDA, EPS, Dividend Yield, and Current Ratio.
- **Multi-Year Financial Trends**:
  - **Annual (4-Year Trend)**: Interactive Recharts bar visualization comparing Revenue, Net Income, and Operating Cash Flow, supported by an audited accounting table.
  - **Quarterly (YoY & QoQ Growth)**: 5-quarter financial statement table with automatic YoY and QoQ growth computations.
  - Multi-currency: Formatted dynamically in ₹ Crores / Lakhs for Indian equities and $ Billions / Millions for US equities.
- **Transparent 0-100 Fundamental Score**: Fully decomposed score across 4 pillars: Profitability (30%), Solvency (25%), Growth (25%), and Valuation (20%), with visible point allocations.
- **Piotroski F-Score (0-9 Signals)**: Complete 9-point decomposition across Profitability, Leverage/Liquidity, and Operating Efficiency.
- **Altman Z''-Score**: Non-manufacturing and Emerging Markets 4-variable model with Safe Zone ($>2.60$), Grey Zone ($1.10 - 2.60$), and Distress Zone ($<1.10$).
- **Adaptive Financial Sector Intelligence**:
  - Automatically identifies banks, NBFCs, and insurance firms where deposits are customer liabilities.
  - Marks industrial solvency metrics (D/E, ROCE, Current Ratio, Piotroski, Altman Z) as **Not Applicable**.
  - Adaptively re-weights the composite Fundamental Score to banking profitability (ROE, ROA), growth, and valuation, displaying a prominent sector profile tag.
- **Approximate Historical Valuation Percentile**: Evaluates current P/E against the stock's 1-2 year history with min, median, max bounds, and an explicit methodological approximation caveat.
- **Shareholding Pattern & Provider Transparency**: Displays Insider, Institutional, and Public ownership. For FII, DII, and Promoter Pledging (which yfinance does not supply for Indian stocks), displays a clean `"Not available from current data source"` state without faking data.
- **Combined Verdict (Technical + Fundamental)**: Non-prescriptive 2D quadrant classification (Quality Compounder, Quality on Pullback, Speculative Momentum, Fundamental & Technical Distress, Neutral / Mixed Quality) with visible mathematical thresholds and educational disclaimers.
- **Extended PDF Research Reports**: Automatically generates Section 5 ("Fundamental Analysis & Valuation Intelligence") in the exported institutional PDF report.

### 10. Peers, Sector Heatmap & Relative Strength (Phase 2)
- **Curated Peer Selection (`backend/app/data/peer_map.json`)**: Editable sector/industry peer map covering Indian NSE and US equities (e.g., Indian bearings/auto-parts, private & PSU banks, IT services, autos, pharma, US mega-cap tech/semis). Auto-selects peers by market, sector, and industry without fabricating matches — tickers with no curated match show `"No curated peers available"`. Users can toggle curated peers and add or remove custom tickers directly in the UI (`PeerSelector` on the stock detail page).
- **Side-by-Side Fundamentals Comparison (`/compare`)**: Adds a 14-metric fundamentals table (Valuation: Trailing/Forward P/E, P/B, EV/EBITDA; Profitability: ROE, ROCE, Net/Gross Margin; Growth: Revenue/EPS YoY; Leverage & Quality: D/E, Current Ratio, Piotroski F-Score) alongside the existing risk & correlation engine. Reuses the 24-hour `data_service` fundamentals cache with bounded concurrency (max 5 simultaneous fetches). Marks non-applicable financial-sector cells and missing fields explicitly as `"Not available"` / `"N/A"`.
- **Sector Performance Heatmap (`/sectors`)**: Color-coded 1M / 3M / 6M / 1Y return heatmap for verified Indian NSE sector indices (`NIFTY IT`, `Bank`, `Auto`, `FMCG`, `Pharma`, `Metal`, `Energy`, `Realty`, `Infra`) and US sector ETFs (`XLK`, `XLF`, `XLE`, `XLV`, `XLY`, `XLP`, `XLI`, `XLU`, `XLB`, `XLRE`, `XLC`). Displays live refresh timestamps, clickable rows, and educational disclaimers (`^CNXMEDIA` was dropped after live verification showed no yfinance data).
- **Relative Strength Analysis (Stock Detail -> Fundamentals Tab)**: Interactive Recharts chart plotting stock/benchmark relative strength rebased to 100 vs `^NSEI` (Indian equities) or `SPY` (US equities), plus an optional toggleable overlay vs the stock's mapped sector index across 6M / 1Y / 2Y windows. Includes a strictly grounded 3-month plain-text summary derived solely from the computed RS figures.
- **Data Honesty Guarantees**: FII/DII/promoter pledging remain explicitly marked `"Not available from current data source"`, and historical valuation percentiles are labeled approximate (derived from historical prices and trailing EPS, not point-in-time historical P/E).

### 11. Cached Multi-Universe Stock Screener (Phase 3)
- **Live-Verified Universe Files (`backend/app/data/universes/`)**:
  - `NIFTY 50 (50)` — Indian NSE NIFTY 50 constituents (`nifty50.json`, as of `2026-12-07`)
  - `NIFTY Next 50 (50)` — Indian NSE NIFTY Next 50 constituents (`nifty_next50.json`, as of `2026-12-07`)
  - `India Curated Mid & Small Cap (50)` — Curated subset of liquid NSE mid/small-cap equities (`india_mid_small.json`, as of `2026-12-07`)
  - `US Top Large Caps (S&P 100 Subset) (90)` — Verified US large-cap equities across all 11 GICS sectors (`us_largecap.json`, as of `2026-12-07`)
  - **Static Lists Note:** Universe constituent files are static JSON lists (`as_of` date shown in the Screener UI). Index constituents change periodically and require manual refresh.
- **Snapshot Architecture (SQLite + Background Refresh)**:
  - Queries (`POST /api/v1/screener`) execute exclusively against the cached SQLite snapshot (`screener_snapshots`) — zero live yfinance calls per screen.
  - Background refresh (`POST /api/v1/screener/refresh` + progress polling via `GET /api/v1/screener/status`) batches daily price downloads via `yf.download`, reuses the 24h `data_service` fundamentals cache with bounded concurrency (cap = 5) and retries, and isolates failures per ticker with recorded reasons.
  - Automatically triggers a background refresh when a snapshot is missing or older than `SCREENER_MAX_AGE_HOURS` (default 24h).
- **Strict Whitelist Filter Engine & Missing-Data Transparency**:
  - Supports whitelisted technical and fundamental fields (`price`, `change_pct_1d`, `signal_score`, `rsi_14`, `price_vs_sma50_pct`, `price_vs_sma200_pct`, `cross_signal`, `pct_from_52w_high`, `pct_from_52w_low`, `volume_spike_ratio`, `pe_ratio`, `pb_ratio`, `roe`, `debt_to_equity`, `market_cap`, `dividend_yield`, `revenue_growth`, `profit_growth`, `fundamental_score`, `sector`) and operators (`gt`, `lt`, `between`, `eq`). Unknown fields are strictly rejected (HTTP 422).
  - Missing or N/A values (such as `debt_to_equity` for financial-sector firms) never match filters silently — they are excluded and reported via `missing_data_excluded_count` and `missing_by_field`.
- **Transparent Presets & Natural-Language Screening**:
  - Five built-in presets (*Oversold quality*, *Breakout candidates*, *Undervalued + bullish trend*, *High dividend*, *Low debt compounders*) display their exact filters transparently in the builder.
  - Natural-language screening (`POST /api/v1/screener/parse-nl`) converts text queries via Gemini into validated filter JSON only (never stock picks) and populates the editable builder; when `GEMINI_API_KEY` is unset, it uses a deterministic keyword/numeric fallback and clearly labels that fallback mode was used.
- **Interactive UI (`/screener`)**: Lazy-loaded page with universe picker, snapshot-as-of banner, refresh progress indicator, preset buttons, filter builder, sortable paginated table linking to each stock page, CSV export, earnings-quality warning icons on P/E & ROE, and mandatory educational disclaimer.

### 12. Market Alerts & Notifications (Phase 4)
- **9 Supported Alert Types (Single-User, SQLite-Backed)**:
  - Price above / below threshold
  - Signal Score crosses threshold (up or down)
  - RSI(14) crosses overbought / oversold level
  - Golden Cross / Death Cross (SMA 50 vs SMA 200)
  - Price crosses above / below SMA 50 or SMA 200
  - 52-week high / low touch (configurable % tolerance)
  - Upcoming earnings or ex-dividend date within *N* days (explicitly reports `"Not available from current data source"` when yfinance lacks calendar dates instead of silently never firing)
- **Crossing Semantics, Cooldowns & One-Shot Mode**: Crossing alerts store prior state per alert and fire only on the crossing (no repeated spam while staying on the same side). Repeating alerts enforce configurable cooldown minutes; one-shot alerts automatically transition to `triggered`.
- **In-Process Market-Hours Scheduler**: Checks active alerts on a configurable interval (`ALERTS_CHECK_INTERVAL_MINUTES=15`, disableable via `ALERTS_SCHEDULER_ENABLED=false`), groups active alerts by ticker so each symbol is fetched once per cycle using the existing cache, isolates per-ticker failures, and runs only during market hours (NSE `09:15–15:30 IST`, US `09:30–16:00 ET`) plus one final check after close. `POST /api/v1/alerts/check-now` triggers an immediate check for testing.
- **Delivery Channels**:
  - **In-App (Primary, Zero Setup)**: Always saved to `alert_events`, surfaced via the Navbar bell unread-count badge and `/alerts` event history.
  - **Optional Telegram Bot**: Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` (see setup steps below). Skipped gracefully when unconfigured; delivery errors never block saving the in-app event.
  - **Optional Email (SMTP)**: Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, and `ALERT_EMAIL_TO` in `.env`.
- **Important Hosting & Delay Caveats**:
  - Alerts are checked **only while the backend server is running** and during market hours (+1 post-close check), and notifications can be delayed by up to the configured check interval.
  - **Free hosting tiers (e.g., Render Free) sleep when idle and will miss scheduled alert checks** unless the service is kept awake or hosted on an always-on tier.

#### Optional Telegram Bot Setup
1. Open Telegram and start a chat with **[@BotFather](https://t.me/BotFather)**.
2. Send `/newbot`, choose a name and username, and copy the **HTTP API token** → set `TELEGRAM_BOT_TOKEN` in `.env`.
3. Send any message (e.g., `hi`) to your newly created bot in Telegram.
4. Visit `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in your browser and find `"chat": {"id": 123456789}` → set `TELEGRAM_CHAT_ID=123456789` in `.env`.
5. Restart the backend. On `/alerts`, the Delivery Channels box will switch from `Telegram not configured` to `Configured`.

### 13. Portfolio Tracker & Shared Access Key (Phase 5)
- **Optional Shared Access Key (`APP_ACCESS_KEY`)**:
  - When `APP_ACCESS_KEY` is set in `.env`, all `/api/v1/alerts` and `/api/v1/portfolio` endpoints (reads and writes) require a matching `X-Access-Key` header verified with constant-time comparison (`hmac.compare_digest`). Public stock, screener, sector, and comparison endpoints remain unaffected.
  - In the UI, HTTP `401` presents an **"Enter Access Key"** gate storing the key in `sessionStorage` with a **"Lock Private Data"** button to clear it.
  - **Security Warning**: Leaving `APP_ACCESS_KEY` empty is intended strictly for local development. **Without `APP_ACCESS_KEY`, any publicly deployed instance exposes your alerts and portfolio holdings/transactions to anyone who visits the URL.**
- **FIFO Lot Accounting & XIRR (`/portfolio`)**:
  - Tracks holdings (`portfolio_holdings`) and dated buy/sell transactions with fees (`portfolio_transactions`), computing FIFO open lots, average cost, realized & unrealized P&L, day change, weights, and annualized XIRR via a bracketed `scipy.optimize.brentq` solver (returning `N/A` with reason when `< 2` flows, no sign change, or `< 30` days).
- **Multi-Currency Valuation & Historical-FX Combined XIRR**:
  - Never adds INR and USD silently — always shows separate per-currency totals. Offers an optional combined INR or USD view using the live `USD/INR` (`INR=X`) rate labeled with rate and timestamp (falling back to per-currency totals if FX is unavailable). Combined XIRR converts each dated past cash flow at the historical `USD/INR` rate of that date and the final value at today's rate; if historical FX is unavailable, it falls back to today's rate and labels XIRR `"Approximate (uses current FX for past flows)"`.
- **Single-Base-Currency Portfolio Risk, Allocation & Concentration**:
  - Converts all holding price series into one selectable base currency (`INR` or `USD`, defaulting to the largest valued currency) using historical daily `USD/INR` (`INR=X`, forward-filled across holidays) so currency moves are included in returns. Selects the benchmark (`^NSEI` for INR, `SPY` for USD) and risk-free rate by base currency, and computes annualized volatility, max drawdown, Sharpe ratio, Beta, 1-day 95% & 99% historical VaR, and pairwise correlation heatmap, reporting aligned days and any excluded holdings.
  - Holding & sector allocation charts with configurable descriptive concentration notices (defaults: single stock > 25%, sector > 40%).
- **Broker CSV Import Wizard**:
  - In-memory parsing (uploaded files are never saved to disk) with auto-detection for **Zerodha** (`Instrument`, `Qty.`, `Avg. cost`), **Groww**, and **Generic** formats, editable column mapping, `.NS`/`.BO`/US ticker normalization, row-level validation, duplicate detection, user-selected purchase date, and explicit XIRR unreliability caveats for imported rows.
- **Educational Mean-Variance Optimizer & Lookback Sensitivity**:
  - Optional SciPy SLSQP long-only Minimum-Variance and Maximum-Sharpe weights in the chosen base currency with a configurable per-stock weight cap (default 30%), an Efficient Frontier chart, explicit **in-sample fit** labels, and a side-by-side **6M vs 1Y vs 3Y lookback sensitivity table** showing how much optimized weights shift across lookback windows.
- **Portable JSON Backup with Destructive Confirmation**: `GET /api/v1/portfolio/export` and `POST /api/v1/portfolio/import` (`merge` or `replace` mode with full FIFO validation; `replace` requires `confirm_replace: true` and presents a confirmation dialog naming counts to be deleted plus a one-click backup download).

### 14. Advanced Technical Analysis, Multi-Timeframe, Seasonality & Market Context (Phase 6)
- **Additive Chart Overlays (Signal Score Unchanged)**:
  - All new overlays are toggleable on the candlestick chart, persisted in browser `localStorage` (with `try/catch` safety), include plain-English beginner tooltips, and leave existing Signal Score weights completely untouched:
  - **Supertrend** (Wilder ATR 10, multiplier 3.0, configurable), **Parabolic SAR** (step 0.02, max 0.20), **Ichimoku Cloud** (9/26/52 with +26 forward-displaced cloud dates), **On-Balance Volume (OBV)** sub-panel, **Anchored VWAP** (user-pickable anchor date) & **Rolling 20D/50D VWAP** (explicitly labeled as multi-day VWAP, not daily-reset intraday VWAP), **Fibonacci Retracement** (23.6%–78.6% with explicit swing dates, prices, and detection window), and **Heuristic Support/Resistance Zones** (clustered local pivots with touch counts and last touch dates).
- **Multi-Timeframe Alignment (Daily · Weekly · Monthly)**:
  - Resamples cached 5-year daily OHLCV bars into Weekly (`W-FRI`) and Monthly (`ME`) bars with zero extra Yahoo downloads, computing trend state, RSI(14), MACD state, price vs SMA 50/200, and unchanged Signal Score per timeframe, plus a descriptive agreement summary. Timeframes with too few bars honestly report `"Not enough history"`.
- **Historical Seasonality (Calendar Month & Weekday)**:
  - Computes average/median return, win rate %, and sample size per month (Jan–Dec) and weekday (Mon–Fri) from longest available history (`range="max"`). Greys out cells with fewer than `min_samples` observations (default 5) and clearly labels results as historical/descriptive only (not predictive).
- **Market Context Widget**:
  - Displays India VIX (`^INDIAVIX`), NIFTY 50 (`^NSEI`), Bank NIFTY (`^NSEBANK`), CBOE VIX (`^VIX`), and S&P 500 (`^GSPC`) with latest level, 1D & 1M changes, distance vs 50/200 DMA, 1-year VIX percentile, and refresh timestamp — filtered to the ticker's market on `/stock/:ticker` and shown in full on `/sectors`.

### 15. Provisional Intraday Transparency & Grounded AI Layer (Phase 8)
- **Provisional Intraday Bar Flagging (Default Scoring Unchanged)**:
  - `GET /api/v1/stocks/{ticker}/trend` accepts `?bars=live|completed` (default `live`, preserving existing behavior) and returns `is_provisional` + `as_of` UTC timestamp (`true` only when the ticker's exchange is open and the last daily bar is dated today in exchange local time).
  - Surfaces a `"Provisional (intraday)"` badge with as-of time next to the Signal Score gauge, Multi-Timeframe Daily row, Screener table, and Fundamentals Combined Verdict.
- **Canonical Facts Bundle (`GET /api/v1/stocks/{ticker}/facts`)**:
  - Assembles one 5-minute cached JSON facts bundle strictly from existing MarketLens AI services (basic info, price & 52W range, Signal Score breakdown, core & advanced indicators, MTF summary, fundamentals ratios/scores/earnings-quality/financial-sector flags, relative strength, curated peers, market context, and real news headlines). Missing items are explicitly `null` with a `reason`.
- **Ask About This Stock (`POST /api/v1/stocks/{ticker}/chat`)**:
  - Server-side Gemini only (`GEMINI_API_KEY` never leaves the backend), falling back cleanly to a deterministic intent router & glossary lookup when unconfigured or timed out (`mode: "gemini" | "fallback"`).
  - **Prompt-Injection Defence & Output Validation**: Sanitizes and fences external news headlines inside `<<<UNTRUSTED_NEWS_DATA_BEGIN>>>` delimiters, verifies all numbers in answers against the facts bundle (flagging unmatched figures with a visible warning), rewrites directive buy/sell/target-price language into neutral descriptive facts (`recommendation_filtered`), enforces per-IP rate limiting (20/min, 200/day -> HTTP `429`), and never stores chat history or logs full questions at `INFO`.
  - UI includes suggested prompt chips, mode badge, cited fact keys, and a collapsible **"Data used"** inspector.
- **Deterministic Bull vs Bear Panel (`GET /api/v1/stocks/{ticker}/bull-bear`)**:
  - Rule-based side-by-side Bullish, Bearish/Risk, and Neutral/Unavailable breakdown with exact metric, value, rule triggered, and cited fact keys — works with zero LLM calls, plus an optional `?paraphrase=true` toggle validated through the same number and non-advisory filters.
- **News Sentiment Trend Over Time (`GET /api/v1/stocks/{ticker}/sentiment-trend`)**:
  - Persists one daily `NewsSentimentSnapshot` per ticker per day whenever real news is fetched (plus a failure-isolated daily background job for Watchlist and Portfolio tickers). Never backfills or fabricates prior days; classifies headlines into `company` vs `market` via a documented heuristic and renders multi-line trend charts with `"N days of history collected so far"`.
- **Central Indicator & Ratio Glossary (`GET /api/v1/glossary`)**:
  - Single JSON glossary (`backend/app/data/glossary.json` synced to `frontend/src/data/glossary.json`) covering all core indicators, Phase 6 overlays, Signal Score components, and fundamental ratios/scores — powering UI tooltips and the full glossary table on `/methodology`.

### 16. Engineering Polish, Resilience & Deployment Readiness (Phase 9)
- **Alert & Screener Evaluation Basis (Part A)**:
  - Indicator-based alerts (`signal_score_cross`, `rsi_cross`, `golden_death_cross`, `sma_cross`) evaluate exclusively on **completed daily bars** (recording `bar_date` and `"based on the close of YYYY-MM-DD"`), while price & 52-week alerts use live prices.
  - Screener snapshots store `score_basis="completed"` by default alongside an optional `live_signal_score` provisional badge.
- **Abuse Protection & Access Control**:
  - In-memory global per-IP rate limiter (`GLOBAL_RATE_LIMIT_PER_MINUTE=120`, `EXPENSIVE_RATE_LIMIT_PER_MINUTE=10` for `/screener/refresh`, `/backtest/*`, `/portfolio/optimize`, `/stocks/*/chat|facts|report.pdf`), returning HTTP `429` with `Retry-After` while skipping `/health` and `/health/ready`.
  - **Proxy Client IP Resolution (`TRUST_PROXY_HEADERS`)**: Defaults to `false` for local dev (ignoring spoofable `X-Forwarded-For` headers). Set `TRUST_PROXY_HEADERS=true` behind Render/nginx and run Uvicorn with `--proxy-headers --forwarded-allow-ips='*'` (configured in `render.yaml`) so both the global and chat rate limiters use the real client IP.
  - CORS locked down via `ALLOWED_ORIGINS` (wildcard `*` stripped when `ENVIRONMENT=production`); request caps on CSV uploads (`2 MiB`), compare (`8` tickers), basket (`50` tickers), and duplicate concurrent job guards (`409 Conflict`).
  - `APP_ACCESS_KEY` (`X-Access-Key`) protects `/alerts`, `/portfolio`, `/screener/refresh`, `/exports/portfolio`, and `/admin/status`.
- **Observability & Data Provider Resilience**:
  - `X-Request-ID` header on every request/response, optional JSON logs (`LOG_FORMAT=json`), automatic secret redaction in logs, `/health` (liveness), `/health/ready` (DB + scheduler), and protected `/admin/status` (+ `/status` UI page, including `database_path` and `ephemeral_storage_warning`).
  - Automatic stale-cache fallback (`is_stale=True` + `as_of`) when Yahoo Finance fails, surfaced with a visible banner in the UI.
- **Versioned DB Migrations & Database Portability**:
  - Env-driven `DATABASE_URL` with ordered, idempotent `schema_version` migrations (`backend/app/db/migrations.py`).
  - **Hosting Persistence Settings (Important)**: On free hosting tiers (such as Render Free), local SQLite files live in ephemeral container storage and are wiped on redeploy or spin-down. For persistence, either:
    1. Attach a persistent disk in `render.yaml` mounted at `/var/data` (`mountPath: /var/data`, `sizeGB: 1`, requires a paid Render plan) and set `DATABASE_URL=sqlite+aiosqlite:////var/data/marketlens.db`, **or**
    2. Point `DATABASE_URL` to an external database (PostgreSQL support is **untested** in this environment; SQLite is the tested default).
    Until persistent storage is configured, use the in-app **"Download backup"** JSON export (reminded automatically after 7 days on `/portfolio` and `/alerts`).
- **Sanitized CSV & Excel (`.xlsx`) Exports**:
  - Downloadable CSV and `.xlsx` reports for Screener, Backtest (Trade Ledger + Monthly Returns), Portfolio (Holdings + Transactions, access-key protected), and Fundamentals ratios, with formula-injection sanitization (`=`, `+`, `-`, `@` prefixed with `'`).
- **Frontend Polish, Accessibility & PWA**:
  - Global `ErrorBoundary`, `PageSkeleton` loaders, `NotFoundPage` (404), `OfflineBanner`, `focus-visible` keyboard navigation, `VITE_API_BASE_URL` build check, and `vite-plugin-pwa` under `/MarketLens-AI/` with `NetworkOnly` policy for `/api/*` so financial data is never served from a SW cache.

---

## 🏗️ Multi-User Migration Plan (Documented Future Roadmap — Not Implemented)

MarketLens AI is currently single-user (protected optionally by `APP_ACCESS_KEY`). Moving to multi-user accounts later would require:
1. **Auth Provider:** Add OAuth/OIDC or JWT sessions (e.g., Auth0 / Clerk / Better Auth) resolving a stable `user_id` on every request instead of a shared static key.
2. **Database Schema Changes:** Add a `users` table (`id`, `email`, `created_at`) and non-null indexed `user_id` foreign-key columns to `watchlist_items`, `alerts`, `alert_events`, `portfolio_holdings`, and `portfolio_transactions` (plus unique constraint `(user_id, ticker)` on holdings/watchlist).
3. **Tenant Isolation:** Scope every SQLAlchemy query in `alert_service`, `portfolio_tracker_service`, `watchlist`, and `exports` by `user_id == current_user.id`, and isolate per-user rate-limit buckets.

---

## 🚫 Data Not Available

MarketLens AI prioritizes data honesty over completeness. Rather than scraping unstable third-party websites or displaying fabricated placeholder numbers, the following market datasets are **intentionally omitted** because no reliable, free, non-scraping API provides them alongside `yfinance`:

- **FII / DII Institutional Flows (India)**: Daily Foreign/Domestic Institutional Investor cash & derivatives flow tables are not exposed by `yfinance` or any free official API without brittle HTML scraping of NSE/NSDL pages.
- **NSE Delivery Percentage**: Exchange-level deliverable quantity vs traded quantity percentages are not included in Yahoo Finance OHLCV feeds.
- **Options Chain Analytics (PCR, Max Pain, Open Interest)**: Full Indian NSE options chains are unavailable via `yfinance`, and free US option chains lack consistent historical OI snapshots needed for reliable cross-market PCR/max-pain analytics.
- **Indian Promoter Pledging & Detailed Shareholding Split**: Shown as `"Not available from current data source"` in the Fundamentals tab.

---

## 🛠️ Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 19, Vite, TypeScript, Tailwind CSS, Lucide Icons, TradingView Lightweight Charts v5, Recharts, TanStack Query, React Router v7 |
| **Backend** | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.0 (Async), Uvicorn, Tenacity |
| **Machine Learning** | PyTorch 2.1+ (CPU), Scikit-Learn, Statsmodels (ARIMA), Pandas, NumPy, SciPy |
| **NLP & Reporting** | VADER Sentiment, ReportLab 5.1 |
| **Database** | SQLite via `aiosqlite` & `greenlet` |
| **Testing** | Pytest, Pytest-Asyncio, HTTPX, Vitest, React Testing Library, JSDOM |
| **DevOps & Containers** | Docker, Docker Compose, Nginx (Alpine) |

---

## 🚀 Quickstart & Installation

### Option 1: Docker Compose (Recommended - Single Command)

Ensure you have [Docker](https://www.docker.com/) and Docker Compose installed:

```bash
# 1. Clone repository
git clone https://github.com/your-username/marketlens-ai.git
cd marketlens-ai

# 2. Copy environment file
cp .env.example .env

# 3. Launch application stack
docker compose up --build
```

- **Frontend**: `http://localhost` (or `http://localhost:5173` in dev)
- **FastAPI Documentation**: `http://localhost:8000/docs`
- **Health Check**: `http://localhost:8000/health`

---

### Option 2: Local Development Setup

#### Prerequisites
- **Python 3.11+**
- **Node.js 20+** & npm

#### 1. Backend Setup
```bash
# Navigate to backend and create virtual environment
cd "backend"
python -m venv venv

# Activate virtual environment
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# Install PyTorch CPU and Python dependencies
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

# Launch FastAPI development server with auto-reload
cd ..
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

#### 2. Frontend Setup
```bash
# In a new terminal:
cd "frontend"

# Install npm packages
npm install

# Start Vite development server
npm run dev
```

Open `http://localhost:5173` in your browser.

---

## 🌐 Cloud & GitHub Hosting Guide

### Method 1: Host Frontend on GitHub Pages (Free & Automated)
The repository includes an automated GitHub Actions workflow (`.github/workflows/deploy.yml`):
1. Go to your repository on GitHub: **`https://github.com/smshakeer2007/MarketLens-AI`**
2. Click **Settings** (tab at top) -> **Pages** (in left sidebar).
3. Under **Build and deployment > Source**, select **GitHub Actions**.
4. That's it! GitHub will automatically build and publish your frontend to:
   ```text
   https://smshakeer2007.github.io/MarketLens-AI/
   ```

### Method 2: 1-Click Full-Stack Hosting on Render (Free)
The repository includes a ready-to-use [`render.yaml`](render.yaml) blueprint:
1. Create a free account at [Render.com](https://render.com) using your GitHub account.
2. Click **New +** -> **Blueprint**.
3. Connect your repository `smshakeer2007/MarketLens-AI`.
4. Click **Apply**: Render will automatically launch both the Python FastAPI backend and the React frontend with a live public URL!

---

## 🧪 Testing Suite

### Backend Unit & Integration Tests (157 Tests)
Run the complete backend test suite covering mathematical indicator accuracy, fundamental scoring & earnings-quality flags, no-leakage time-series validation, ARIMA/LSTM forecasters, risk engine, watchlist CRUD, Phase 2 calculations, Phase 3 screener, Phase 4 alerts, Part A shared access key & completed-bar alert basis, Phase 5 portfolio tracker, Phase 6 advanced analysis & Signal Score consistency, Phase 7 backtester upgrades, Phase 8 provisional bar & AI layer, and Phase 9 rate limits, CORS, migrations, stale-cache fallback & sanitized exports (210 tests total, external sockets disabled):

```bash
# Windows
& "backend\.venv\Scripts\python.exe" -m pytest backend/tests -v

# Linux/macOS
pytest backend/tests -v
```

### Frontend Unit & Component Tests (71 Tests — Vitest + RTL)
Run frontend unit tests validating formatters, fundamental rules, Phase 2 calculations, Phase 3 screener, Phase 4 alerts, Part A access key & alert basis helpers, Phase 5 portfolio helpers, Phase 6 overlay persistence/tooltips/seasonality helpers, Phase 7 backtest grid/monthly/basket helpers, Phase 8 glossary completeness & provisional badges, Phase 9 ErrorBoundary/404/stale banners, disclaimers, and interactive widgets:

```bash
cd frontend
npm test
```

### Production Build Verification
```bash
cd frontend
npm run build
```

---

## 📡 API Reference Overview

All endpoints are versioned under `/api/v1`:

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/stocks/search?q=` | Autocomplete ticker and company name search |
| `GET` | `/stocks/{ticker}/info` | Company fundamentals, currency, 52W high/low |
| `GET` | `/stocks/{ticker}/history?range=&interval=` | Historical OHLCV candlestick bars |
| `GET` | `/stocks/{ticker}/indicators?range=` | Snapshot and time-series of SMA, EMA, BB, RSI, MACD, etc. |
| `GET` | `/stocks/{ticker}/advanced-indicators?range=` | Phase 6 additive overlays: Supertrend, PSAR, Ichimoku (+26 cloud), OBV, Anchored/Rolling VWAP, Fibonacci, heuristic S/R |
| `GET` | `/stocks/{ticker}/multi-timeframe` | Daily, Weekly (`W-FRI`), and Monthly (`ME`) resampled trend & Signal Score alignment |
| `GET` | `/stocks/{ticker}/seasonality?min_samples=5` | Historical calendar-month & weekday returns/win-rates with sample-size gating |
| `GET` | `/market-context` | India VIX, NIFTY 50, Bank NIFTY, CBOE VIX, S&P 500 levels, DMA distances & 1Y VIX percentile |
| `GET` | `/stocks/{ticker}/trend?bars=live\|completed` | Primary trend classification, transparent Signal Score, `is_provisional` & `as_of` |
| `GET` | `/stocks/{ticker}/facts` | Phase 8 canonical 5m-cached JSON facts bundle with explicit missing reasons |
| `POST` | `/stocks/{ticker}/chat` | Grounded AI Q&A (server-side Gemini or deterministic fallback, validated & rate-limited) |
| `GET` | `/stocks/{ticker}/bull-bear?paraphrase=false` | Deterministic rule-based Bull vs Bear breakdown (+ optional validated paraphrase) |
| `GET` | `/stocks/{ticker}/sentiment-trend` | Collected daily news sentiment snapshots (overall, company-specific, market-wide) |
| `GET` | `/glossary` | Central indicator, Signal Score, and fundamental ratio glossary |
| `POST` | `/exports/screener?fmt=xlsx\|csv` | Sanitized Excel/CSV export of screener results |
| `POST` | `/exports/backtest?fmt=xlsx\|csv` | Sanitized Excel/CSV export of backtest trade ledger & monthly returns |
| `GET` | `/exports/portfolio?fmt=xlsx\|csv` | Sanitized Excel/CSV export of portfolio holdings & transactions (access-key protected) |
| `GET` | `/exports/fundamentals/{ticker}?fmt=xlsx\|csv` | Sanitized Excel/CSV export of fundamental ratios |
| `GET` | `/health` & `/health/ready` | Liveness & DB/scheduler readiness probes |
| `GET` | `/admin/status` | Protected system observability status (provider health, cache, DB stats, git commit) |
| `POST` | `/stocks/{ticker}/predict` | Machine learning price forecast with confidence intervals |
| `GET` | `/stocks/{ticker}/sentiment` | News headline sentiment polarity scores and distribution |
| `GET` | `/stocks/{ticker}/insights` | Strictly grounded AI executive summary and catalysts |
| `GET` | `/stocks/{ticker}/fundamentals` | Fundamental ratios, 4-year trends, Piotroski, Altman Z'', 4-pillar score |
| `GET` | `/stocks/{ticker}/relative-strength` | Rebased RS series vs benchmark (`^NSEI`/`SPY`) and mapped sector index |
| `GET` | `/peers/{ticker}` | Curated sector/industry peer list from `peer_map.json` |
| `GET` | `/sectors/heatmap` | 1M / 3M / 6M / 1Y return heatmap for Indian NSE indices and US sector ETFs |
| `GET` | `/stocks/{ticker}/report.pdf` | Downloadable institutional research report PDF |
| `POST` | `/compare` | Multi-asset normalized returns and Pearson correlation matrix |
| `POST` | `/compare/fundamentals` | Concurrent side-by-side fundamental metrics table for 2–8 tickers |
| `GET` | `/screener/universes` | Verified screening universes with real counts & snapshot freshness |
| `GET` | `/screener/presets` | Transparent preset definitions with exact whitelisted filter specs |
| `GET` | `/screener/fields` | Canonical whitelist of filterable fields and allowed operators |
| `POST` | `/screener/refresh` | Start background snapshot refresh job for a universe |
| `GET` | `/screener/status?universe=` | Live refresh progress, duration, and per-ticker failure reasons |
| `POST` | `/screener/parse-nl` | Convert natural-language query into validated filter JSON (Gemini or fallback) |
| `POST` | `/screener` | Filter, sort, and paginate cached SQLite snapshot (zero live network calls) |
| `GET` | `/alerts` | List configured alerts (optional `?status=active\|paused\|triggered`) |
| `POST` | `/alerts` | Create a validated alert (ticker, type, params, cooldown, one-shot) |
| `PATCH` | `/alerts/{id}` | Pause, resume, or update an alert |
| `DELETE` | `/alerts/{id}` | Delete an alert |
| `GET` | `/alerts/events` | Paginated triggered events (`?unread_only=true` supported) |
| `POST` | `/alerts/events/{id}/read` | Mark a single alert event as read |
| `POST` | `/alerts/events/read-all` | Mark all unread alert events as read |
| `GET` | `/alerts/status` | Scheduler status, last/next cycle, active/unread counts, channel config |
| `POST` | `/alerts/check-now` | Trigger an immediate alert evaluation cycle for testing |
| `GET` | `/portfolio` | Per-currency & optional FX-converted portfolio summary + FIFO holdings |
| `POST` | `/portfolio/transactions` | Record a buy/sell transaction with strict FIFO oversell validation |
| `DELETE` | `/portfolio/transactions/{id}` | Delete a transaction (re-validating FIFO balance integrity) |
| `DELETE` | `/portfolio/holdings/{id}` | Delete a holding and all its transactions |
| `GET` | `/portfolio/risk` | Current-weight historical risk metrics (95%/99% VaR, Beta, correlations) |
| `GET` | `/portfolio/allocation` | Holding & sector weights with configurable concentration notices |
| `GET` | `/portfolio/optimize` | Educational SciPy min-variance, max-Sharpe & efficient frontier |
| `POST` | `/portfolio/import/preview` | In-memory broker CSV parser & validator (Zerodha, Groww, Generic) |
| `POST` | `/portfolio/import/commit` | Commit validated CSV preview rows as dated buy transactions |
| `GET` | `/portfolio/export` | Export all holdings & transactions as portable JSON backup |
| `POST` | `/portfolio/import` | Restore validated JSON backup (`merge` or `replace`) |
| `POST` | `/backtest` | Strategy backtest with configurable fill rule (`next_open` default), risk exits, sizing, underwater DD & monthly table |
| `POST` | `/backtest/walk-forward` | Chronological IS/OOS split (70/30) or rolling walk-forward validation with degradation diagnostics |
| `POST` | `/backtest/sweep` | Cached parameter sweep heatmap (hard cap 150 combos) with neighbourhood stability & overfitting warning |
| `POST` | `/backtest/monte-carlo` | Bootstrap trade-return simulation (default 1,000 runs, optional seed, min 20 trades guard) |
| `POST` | `/backtest/basket` | Equal-weight multi-ticker basket backtest (cap 50 tickers, batched fetch, survivorship bias warning) |
| `GET` | `/backtest/basket/status/{job_id}` | Poll progress & results of an async basket backtest job |
| `GET` | `/watchlist` | Retrieve all saved watchlist assets with live prices and scores |
| `POST` | `/watchlist` | Add a stock symbol to the watchlist |
| `DELETE`| `/watchlist/{ticker}` | Remove a stock symbol from the watchlist |

Interactive OpenAPI Swagger UI is accessible at `http://localhost:8000/docs`.

---

## 🧠 Machine Learning Methodology

### Preventing Data Leakage
Financial time series exhibit non-stationarity, autoregression, and temporal dependence. Standard randomized $K$-fold cross-validation results in catastrophic lookahead bias (training on tomorrow to predict yesterday). 

MarketLens AI enforces:
1. **Strict Lag Features**: Features at time $t$ use only observations from $t-1, t-2, \dots, t-k$.
2. **Expanding Window Walk-Forward Validation**: Using `TimeSeriesSplit`, training sets always precede test sets chronologically.
3. **Naive Benchmark Protocol**: Every model is tested against a naive martingale random-walk baseline:
   $$\hat{y}_{t+h} = y_t$$
   If an ML model fails to achieve an RMSE lower than the naive baseline, it is explicitly flagged as underperforming in the UI.

---

## ⚖️ Legal & Educational Disclaimer

> **PLEASE READ CAREFULLY**:
>
> 1. **Not Financial Advice**: MarketLens AI is engineered exclusively for educational, quantitative research, and exploratory purposes. Nothing within this platform constitutes financial, tax, or investment advice.
> 2. **No Warranties**: Financial markets are subject to macroeconomic unpredictability, liquidity shocks, and extreme volatility. Algorithmic outputs, technical indicators, and machine learning predictions are probabilistic approximations, not guarantees.
> 3. **Risk Warning**: Trading in equities, foreign exchange, derivatives, and commodities involves high risk and may result in the loss of your entire capital. Always consult a licensed financial advisor before making investment decisions.

---

## 📄 License
This project is licensed under the [MIT License](LICENSE).
