import React, { useEffect, Suspense } from 'react';
import { BrowserRouter, Routes, Route, Navigate, Link } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from './context/ThemeContext';
import { Navbar } from './components/Navbar';
import { DisclaimerBanner } from './components/DisclaimerBanner';
import { ErrorBoundary } from './components/ErrorBoundary';
import { OfflineBanner } from './components/OfflineBanner';
import { PwaUpdatePrompt } from './components/PwaUpdatePrompt';
import { PageSkeleton } from './components/Skeletons';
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
const StatusPage = React.lazy(() =>
  import('./pages/StatusPage').then((m) => ({ default: m.StatusPage }))
);
const NotFoundPage = React.lazy(() =>
  import('./pages/NotFoundPage').then((m) => ({ default: m.NotFoundPage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 60 * 1000,
      retry: 3,
      retryDelay: (attempt) => Math.min(attempt * 3000, 10000),
    },
  },
});

export const App: React.FC = () => {
  useEffect(() => {
    pingBackend();
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter basename={import.meta.env.BASE_URL}>
          <div className="min-h-screen flex flex-col bg-slate-50 dark:bg-fintech-dark text-slate-900 dark:text-slate-100 transition-colors duration-200">
            <OfflineBanner />
            <DisclaimerBanner />
            <Navbar />

            <main className="flex-1">
              <ErrorBoundary>
                <Suspense fallback={<PageSkeleton />}>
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
                    <Route path="/status" element={<StatusPage />} />
                    <Route path="*" element={<NotFoundPage />} />
                  </Routes>
                </Suspense>
              </ErrorBoundary>
            </main>

            <PwaUpdatePrompt />

            <footer className="border-t border-slate-200 dark:border-fintech-cardBorder py-6 mt-12 bg-white/60 dark:bg-fintech-darker/60 text-center text-xs text-slate-500 dark:text-slate-400">
              <div className="max-w-7xl mx-auto px-4 space-y-2">
                <p className="font-semibold text-slate-700 dark:text-slate-300">
                  MarketLens AI &bull; Quantitative Market Analytics &amp; Machine Learning Engine &bull;{' '}
                  <Link to="/status" className="text-blue-500 hover:underline">
                    System Status
                  </Link>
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
