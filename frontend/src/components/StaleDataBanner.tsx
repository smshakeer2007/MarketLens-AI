import React from 'react';
import { AlertTriangle } from 'lucide-react';

interface StaleDataBannerProps {
  isStale?: boolean;
  asOf?: string | null;
}

export const StaleDataBanner: React.FC<StaleDataBannerProps> = ({ isStale, asOf }) => {
  if (!isStale) return null;
  return (
    <div
      role="status"
      className="mb-4 px-4 py-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300 text-xs flex items-center gap-2"
    >
      <AlertTriangle className="w-4 h-4 shrink-0" />
      <span>
        Stale cached data shown because the upstream provider is temporarily unreachable
        {asOf ? ` — last updated at ${asOf}` : ''}.
      </span>
    </div>
  );
};
