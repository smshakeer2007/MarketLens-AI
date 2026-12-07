import React, { useEffect, Suspense } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from './context/ThemeContext';
import { Navbar } from './components/Navbar';
import { DisclaimerBanner } from './components/DisclaimerBanner';
import { pingBackend } from './api/client';

// Route-level code splitting: pages load on demand
const StockDetailPage = React.lazy(() =>
  import('./pages/StockDetailPage').then((m) => ({ default: m.StockDetailPage }))
);
const MethodologyPage = React.lazy(() =>
  import('./pages/MethodologyPage').then((m) => ({ default: m.MethodologyPage }))
);
const ComparePage = React.lazy(() =>
  import('./pages/ComparePage').then((m) => ({ default: m.ComparePage }))
);
const BacktestPage = React.lazy(() =>
  import('./pages/BacktestPage').then((m) => ({ default: m.BacktestPage }))
);
const WatchlistPage = React.lazy(() =>
  import('./pages/WatchlistPage').then((m) => ({ default: m.WatchlistPage }))
);
const SectorsPage = React.lazy(() =>
  import('./pages/SectorsPage').then((m) => ({ default: m.SectorsPage }))
);
const ScreenerPage = React.lazy(() =>
  import('./pages/ScreenerPage').then((m) => ({ default: m.ScreenerPage }))
);
const AlertsPage = React.lazy(() =>
  import('./pages/AlertsPage').then((m) => ({ default: m.AlertsPage }))
);
const PortfolioPage = React.lazy(() =>
  import('./pages/PortfolioPage').then((m) => ({ default: m.PortfolioPage }))
);

const PageFallback: React.FC = () => (
  <div className="flex items-center justify-center min-h-[40vh] text-slate-400 text-sm animate-pulse">
    Loading…
  </div>
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 60 * 1000,
      retry: 3, // Retry up to 3 times on cold start
      retryDelay: (attempt) => Math.min(attempt * 3000, 10000), // Exponential backoff for cold starts
    },
  },
});

export const App: React.FC = () => {
  useEffect(() => {
    // Proactively ping cloud backend on initial app load to trigger wake-up
    pingBackend();
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter basename={import.meta.env.BASE_URL}>
          <div className="min-h-screen flex flex-col bg-slate-50 dark:bg-fintech-dark text-slate-900 dark:text-slate-100 transition-colors duration-200">
            <DisclaimerBanner />
            <Navbar />
            
            <main className="flex-1">
              <Suspense fallback={<PageFallback />}>
                <Routes>
                  <Route path="/" element={<Navigate to="/stock/AAPL" replace />} />
                  <Route path="/stock/:ticker" element={<StockDetailPage />} />
                  <Route path="/compare" element={<ComparePage />} />
                  <Route path="/backtest" element={<BacktestPage />} />
                  <Route path="/watchlist" element={<WatchlistPage />} />
                  <Route path="/sectors" element={<SectorsPage />} />
                  <Route path="/screener" element={<ScreenerPage />} />
                  <Route path="/alerts" element={<AlertsPage />} />
                  <Route path="/portfolio" element={<PortfolioPage />} />
                  <Route path="/methodology" element={<MethodologyPage />} />
                  {/* Fallback to stock detail */}
                  <Route path="*" element={<Navigate to="/stock/AAPL" replace />} />
                </Routes>
              </Suspense>
            </main>

            <footer className="border-t border-slate-200 dark:border-fintech-cardBorder py-6 mt-12 bg-white/60 dark:bg-fintech-darker/60 text-center text-xs text-slate-500 dark:text-slate-400">
              <div className="max-w-7xl mx-auto px-4 space-y-2">
                <p className="font-semibold text-slate-700 dark:text-slate-300">
                  MarketLens AI &bull; Quantitative Market Analytics &amp; Machine Learning Engine
                </p>
                <p className="max-w-3xl mx-auto text-[11px] text-slate-400">
                  Strictly for educational and analytical purposes. Not financial advice. Past probabilistic performance does not guarantee future results.
                </p>
              </div>
            </footer>
          </div>
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  );
};

export default App;
