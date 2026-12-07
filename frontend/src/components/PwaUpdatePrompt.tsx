/// <reference types="vite-plugin-pwa/client" />
import React, { useEffect, useState } from 'react';
import { RefreshCw, X } from 'lucide-react';

export const PwaUpdatePrompt: React.FC = () => {
  const [needRefresh, setNeedRefresh] = useState(false);
  const [updateFn, setUpdateFn] = useState<(() => Promise<void>) | null>(null);

  useEffect(() => {
    let active = true;
    // Dynamically import virtual:pwa-register in browser environments only
    import('virtual:pwa-register')
      .then(({ registerSW }) => {
        if (!active) return;
        const doUpdate = registerSW({
          onNeedRefresh() {
            if (active) setNeedRefresh(true);
          },
        });
        setUpdateFn(() => doUpdate);
      })
      .catch(() => {
        // Ignore in Vitest / SSR / non-PWA environments
      });
    return () => {
      active = false;
    };
  }, []);

  if (!needRefresh) return null;

  return (
    <div
      role="status"
      className="fixed bottom-4 right-4 z-50 max-w-sm rounded-2xl border border-blue-500/40 bg-slate-900 text-white p-4 shadow-xl flex items-center gap-3 text-xs"
    >
      <RefreshCw className="w-4 h-4 text-blue-400 shrink-0" />
      <div className="flex-1">
        <p className="font-semibold">Update available</p>
        <p className="text-[11px] text-slate-300">Reload to use the latest version of MarketLens AI.</p>
      </div>
      <button
        type="button"
        onClick={() => updateFn?.()}
        className="px-2.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 font-semibold whitespace-nowrap"
      >
        Reload
      </button>
      <button
        type="button"
        aria-label="Dismiss update prompt"
        onClick={() => setNeedRefresh(false)}
        className="p-1 text-slate-400 hover:text-white"
      >
        <X className="w-3.5 h-3.5" />
      </button>
    </div>
  );
};
