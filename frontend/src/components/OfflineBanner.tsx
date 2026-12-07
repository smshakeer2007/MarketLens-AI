import React, { useEffect, useState } from 'react';
import { WifiOff, AlertTriangle } from 'lucide-react';
import { API_CONFIG_ERROR } from '../api/client';

export const OfflineBanner: React.FC = () => {
  const [offline, setOffline] = useState<boolean>(
    typeof navigator !== 'undefined' ? !navigator.onLine : false
  );

  useEffect(() => {
    const onOffline = () => setOffline(true);
    const onOnline = () => setOffline(false);
    window.addEventListener('offline', onOffline);
    window.addEventListener('online', onOnline);
    return () => {
      window.removeEventListener('offline', onOffline);
      window.removeEventListener('online', onOnline);
    };
  }, []);

  if (!offline && !API_CONFIG_ERROR) return null;

  return (
    <div className="space-y-0">
      {offline && (
        <div
          role="status"
          className="bg-amber-600 text-white text-xs font-semibold px-4 py-2 flex items-center justify-center gap-2"
        >
          <WifiOff className="w-4 h-4 shrink-0" />
          <span>You are currently offline. Live market quotes and API requests are unavailable.</span>
        </div>
      )}
      {API_CONFIG_ERROR && (
        <div
          role="alert"
          className="bg-rose-600 text-white text-xs font-semibold px-4 py-2 flex items-center justify-center gap-2"
        >
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{API_CONFIG_ERROR}</span>
        </div>
      )}
    </div>
  );
};
