import React from 'react';

export const CardSkeleton: React.FC<{ lines?: number }> = ({ lines = 4 }) => (
  <div
    aria-busy="true"
    aria-label="Loading content"
    className="bg-white dark:bg-fintech-card rounded-2xl border border-slate-200 dark:border-fintech-cardBorder p-6 space-y-3 animate-pulse"
  >
    <div className="h-4 w-1/3 rounded bg-slate-200 dark:bg-slate-800" />
    {Array.from({ length: lines }).map((_, idx) => (
      <div
        key={idx}
        className={`h-3 rounded bg-slate-200/80 dark:bg-slate-800/80 ${
          idx % 2 === 0 ? 'w-full' : 'w-4/5'
        }`}
      />
    ))}
  </div>
);

export const PageSkeleton: React.FC = () => (
  <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">
    <div className="h-16 rounded-2xl bg-slate-200 dark:bg-slate-800/70 animate-pulse" />
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div className="lg:col-span-2">
        <CardSkeleton lines={6} />
      </div>
      <CardSkeleton lines={6} />
    </div>
  </div>
);
