import React from 'react';
import { Link } from 'react-router-dom';
import { Compass, Home } from 'lucide-react';

export const NotFoundPage: React.FC = () => (
  <div className="max-w-xl mx-auto px-4 py-20 text-center space-y-5">
    <div className="w-14 h-14 mx-auto rounded-2xl bg-blue-500/10 text-blue-500 flex items-center justify-center">
      <Compass className="w-7 h-7" />
    </div>
    <h1 className="text-3xl font-extrabold text-slate-900 dark:text-white">
      404 — Page Not Found
    </h1>
    <p className="text-sm text-slate-500 dark:text-slate-400">
      The page you requested does not exist or may have moved.
    </p>
    <div className="flex flex-wrap justify-center gap-3 pt-2">
      <Link
        to="/stock/AAPL"
        className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold transition"
      >
        <Home className="w-4 h-4" />
        <span>Go to Stock Dashboard</span>
      </Link>
      <Link
        to="/screener"
        className="px-4 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition"
      >
        Open Screener
      </Link>
    </div>
  </div>
);
