import React from 'react';
import { ShieldCheck, BarChart2, Sparkles, Layers, Calendar, Activity, BookOpen } from 'lucide-react';
import { GLOSSARY_CATEGORY_LABELS, GLOSSARY_ENTRIES } from '../utils/glossary';
import type { GlossaryCategory } from '../types/aiLayer';

export const MethodologyPage: React.FC = () => {
  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      
      <div className="mb-10 text-center">
        <h1 className="text-3xl font-extrabold text-slate-900 dark:text-white mb-3">
          Methodology & Mathematical Foundations
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400 max-w-2xl mx-auto">
          MarketLens AI is engineered on transparent, mathematically sound quantitative principles.
          No black boxes, no direct buy/sell imperatives.
        </p>
      </div>

      <div className="space-y-6">
        
        {/* Core Principles */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder">
          <div className="flex items-center space-x-3 mb-3">
            <ShieldCheck className="w-5 h-5 text-blue-500" />
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">
              Zero Data Leakage Time-Series Validation
            </h2>
          </div>
          <p className="text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
            Standard ML pipelines often suffer from Lookahead Bias (future data leaking into feature normalizers or target splits).
            MarketLens AI strictly enforces <strong>TimeSeriesSplit (Walk-Forward Validation)</strong>. All feature normalization,
            rolling standard deviations, and moving averages only compute on past timestamps.
          </p>
        </div>

        {/* Technical Oscillators */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder">
          <div className="flex items-center space-x-3 mb-3">
            <BarChart2 className="w-5 h-5 text-indigo-500" />
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">
              Core Technical Indicators &amp; Signal Score
            </h2>
          </div>
          <ul className="text-sm text-slate-600 dark:text-slate-300 space-y-2 list-disc pl-5 leading-relaxed">
            <li><strong>Wilder&apos;s RSI (14):</strong> Exponentially smoothed ratio of upward vs downward price change over 14 bars.</li>
            <li><strong>MACD (12, 26, 9):</strong> Difference between 12-period EMA and 26-period EMA, compared against 9-period signal EMA.</li>
            <li><strong>Bollinger Bands (20, 2σ):</strong> 20-period SMA middle band with ±2 standard deviation volatility envelopes.</li>
            <li><strong>ADX (14):</strong> Directional movement index measuring absolute trend strength regardless of trend direction.</li>
          </ul>
        </div>

        {/* Phase 6 Additive Chart Overlays */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder">
          <div className="flex items-center space-x-3 mb-3">
            <Sparkles className="w-5 h-5 text-emerald-500" />
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">
              Advanced Chart Overlays (Additive — Signal Score Unchanged)
            </h2>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mb-3">
            All overlays below are toggleable on the price chart and persisted in your browser. They are purely additive and do not alter MarketLens&apos;s Signal Score weights.
          </p>
          <ul className="text-sm text-slate-600 dark:text-slate-300 space-y-2.5 list-disc pl-5 leading-relaxed">
            <li>
              <strong>Supertrend (ATR 10, Multiplier 3.0):</strong> Uses Wilder&apos;s 10-bar Average True Range (ATR) to build volatility-adjusted upper and lower bands around the bar midpoint. When price closes above the upper band it flips green below price (uptrend); when price closes below the lower band it flips red above price (downtrend).
            </li>
            <li>
              <strong>Parabolic SAR (Step 0.02, Max 0.20):</strong> Welles Wilder&apos;s Stop-and-Reverse trailing dots. Dots accelerate toward price as new extremes print and reverse to the opposite side when price crosses the dot.
            </li>
            <li>
              <strong>Ichimoku Cloud (9 / 26 / 52, +26 Forward Displacement):</strong> Tenkan-sen (9-bar midpoint) and Kijun-sen (26-bar midpoint) gauge short- and medium-term equilibrium. Senkou Span A (average of Tenkan &amp; Kijun) and Senkou Span B (52-bar midpoint) are projected 26 business days forward to form the Kumo cloud; Chikou Span plots today&apos;s close 26 bars backward.
            </li>
            <li>
              <strong>On-Balance Volume (OBV):</strong> Running cumulative volume sub-panel that adds daily volume on up-close days and subtracts it on down-close days to highlight volume confirmation or divergence.
            </li>
            <li>
              <strong>Anchored VWAP &amp; Rolling VWAP (20D / 50D):</strong> Computes volume-weighted average typical price <code>(H+L+C)/3</code> accumulated from a chosen anchor date (default: start of chart range) or over trailing 20-day / 50-day windows. Explicitly multi-day daily-bar VWAPs — <strong>not</strong> intraday daily-reset VWAP.
            </li>
            <li>
              <strong>Fibonacci Retracement (23.6%, 38.2%, 50%, 61.8%, 78.6%):</strong> Measures proportional pullback levels between the highest high and lowest low inside the trailing swing window (up to 120 bars), displaying exact swing dates and prices.
            </li>
            <li>
              <strong>Support &amp; Resistance Zones (Heuristic):</strong> Identifies local 5-bar pivot highs and lows and clusters nearby levels within ±1.5% tolerance into horizontal bands with touch counts and last touch dates. These summarize past price reactions and are not guaranteed barriers.
            </li>
          </ul>
        </div>

        {/* Multi-Timeframe, Seasonality & Market Context */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          <div className="bg-white dark:bg-fintech-card p-5 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder space-y-2">
            <div className="flex items-center gap-2 text-blue-500">
              <Layers className="w-4 h-4" />
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">Multi-Timeframe Resampling</h3>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
              Weekly (<code>W-FRI</code>) and Monthly (<code>ME</code>) bars are resampled directly from cached daily OHLCV bars (Open=first, High=max, Low=min, Close=last, Volume=sum) without extra downloads. Timeframes with fewer than 35 bars are marked <em>Not enough history</em>.
            </p>
          </div>

          <div className="bg-white dark:bg-fintech-card p-5 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder space-y-2">
            <div className="flex items-center gap-2 text-purple-500">
              <Calendar className="w-4 h-4" />
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">Historical Seasonality</h3>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
              Groups month-end returns by calendar month (Jan–Dec) and daily returns by weekday (Mon–Fri) across maximum available history. Cells with fewer than 5 observations (configurable) are greyed out. Strictly descriptive — not predictive.
            </p>
          </div>

          <div className="bg-white dark:bg-fintech-card p-5 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder space-y-2">
            <div className="flex items-center gap-2 text-emerald-500">
              <Activity className="w-4 h-4" />
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">Market Context &amp; VIX Percentile</h3>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
              Tracks India VIX, NIFTY 50, Bank NIFTY, CBOE VIX, and S&amp;P 500 (1D/1M change, vs 50 &amp; 200 DMA). VIX 1-year percentile shows what percentage of sessions over the trailing 252 trading days closed at or below today&apos;s VIX reading.
            </p>
          </div>
        </div>

        {/* Phase 7 Backtesting Execution Realism & Validation Methodology */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder space-y-3">
          <div className="flex items-center space-x-3">
            <ShieldCheck className="w-5 h-5 text-rose-500" />
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">
              Backtesting Execution Realism, Risk Exits &amp; Validation
            </h2>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Backtests are historical simulations — NOT predictions and NOT investment advice. Every assumption is disclosed explicitly:
          </p>
          <ul className="text-sm text-slate-600 dark:text-slate-300 space-y-2 list-disc pl-5 leading-relaxed">
            <li>
              <strong>Fill Timing (Zero Look-Ahead):</strong> By default (<code>next_open</code>), a signal computed from day <em>T</em>&apos;s closing price executes at day <em>T+1</em>&apos;s opening price. An optional legacy <code>same_close</code> mode is provided strictly for reproducing earlier runs and is explicitly labeled optimistic.
            </li>
            <li>
              <strong>Adjusted Prices:</strong> All backtests use split- and dividend-adjusted daily OHLCV bars (<code>yfinance auto_adjust=True</code>) so stock splits and dividends do not distort returns or trigger false stops.
            </li>
            <li>
              <strong>Gap &amp; Same-Bar Assumptions:</strong> If a bar opens beyond an active stop-loss or trailing stop, the exit fills at the bar&apos;s <em>Open</em> (worse than the stop price) and is marked <code>GAP</code>. If both stop and take-profit touch inside the same daily bar, the <strong>stop is assumed hit first</strong> (conservative). Trailing stops ratchet upward only after each bar&apos;s stop check completes.
            </li>
            <li>
              <strong>Sizing &amp; Costs:</strong> Supports All-In, Fixed Fraction, and Volatility-Targeted (ATR risk) sizing with whole-share rounding, minimum 1 share, and a hard cap at 100% cash (no leverage). Both Standard (0.1%/leg) and India Realistic Delivery costs (STT, stamp duty, NSE/SEBI fees, 18% GST, ₹15.34 DP sell charge) apply to every fill including stop and target exits.
            </li>
            <li>
              <strong>Walk-Forward, Parameter Sweeps &amp; Overfitting:</strong> Walk-forward validation selects parameters strictly inside training windows and applies them unchanged to unseen test windows. Parameter sweeps are capped at 150 combinations, grey out cells with fewer than 10 trades, report neighbourhood stability, and display a multiple-testing warning with the in-sample vs out-of-sample gap.
            </li>
            <li>
              <strong>Monte Carlo &amp; Survivorship Bias:</strong> Trade-return bootstrapping (minimum 20 trades) reshuffles past returns assuming trade independence — it illustrates sequence risk and does not predict future results. Basket backtests over today&apos;s index constituents (e.g., NIFTY 50) carry an explicit survivorship-bias warning.
            </li>
          </ul>
        </div>

        {/* Central Indicator & Ratio Glossary */}
        <div className="bg-white dark:bg-fintech-card p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder space-y-5">
          <div className="flex items-center space-x-3">
            <BookOpen className="w-5 h-5 text-blue-500" />
            <div>
              <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                Central Indicator &amp; Ratio Glossary
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Single source of truth powering every tooltip and AI explanation ({GLOSSARY_ENTRIES.length} terms).
              </p>
            </div>
          </div>

          {(Object.keys(GLOSSARY_CATEGORY_LABELS) as GlossaryCategory[]).map((cat) => {
            const items = GLOSSARY_ENTRIES.filter((e) => e.category === cat);
            if (items.length === 0) return null;
            return (
              <div key={cat} className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-blue-500">
                  {GLOSSARY_CATEGORY_LABELS[cat]}
                </h3>
                <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-slate-50 dark:bg-slate-900/70 text-slate-500">
                      <tr>
                        <th className="py-2 px-3 w-44">Term</th>
                        <th className="py-2 px-3">Definition</th>
                        <th className="py-2 px-3">How to Read</th>
                        <th className="py-2 px-3">Key Caveat</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70 text-slate-600 dark:text-slate-300">
                      {items.map((item) => (
                        <tr key={item.key} className="align-top">
                          <td className="py-2 px-3 font-semibold text-slate-900 dark:text-white whitespace-nowrap">
                            {item.short_name}
                          </td>
                          <td className="py-2 px-3">{item.explanation}</td>
                          <td className="py-2 px-3">{item.how_to_read}</td>
                          <td className="py-2 px-3 text-amber-700 dark:text-amber-300/90">{item.caveat}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            );
          })}
        </div>

        {/* Legal Disclaimer Box */}
        <div className="bg-amber-500/10 border border-amber-500/20 p-6 rounded-2xl text-amber-900 dark:text-amber-200 text-xs leading-relaxed">
          <h3 className="font-bold text-sm uppercase tracking-wider mb-2 text-amber-600 dark:text-amber-400">
            Educational & Analytical Purpose Only
          </h3>
          <p>
            MarketLens AI is an analytical tool built for educational research. It is strictly NOT financial advice.
            Past performance, technical indicators, and machine learning forecasts do not guarantee future performance.
            Always conduct independent research and consult a licensed financial advisor before making investment decisions.
          </p>
        </div>

      </div>

    </div>
  );
};
