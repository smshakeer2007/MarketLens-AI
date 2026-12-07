import React, { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { KeyRound, Lock } from 'lucide-react';
import {
  ACCESS_KEY_REQUIRED_EVENT,
  clearStoredAccessKey,
  getStoredAccessKey,
  setStoredAccessKey,
} from '../api/client';

interface AccessKeyGateProps {
  children: React.ReactNode;
  sectionName: string;
}

export const AccessKeyGate: React.FC<AccessKeyGateProps> = ({ children, sectionName }) => {
  const queryClient = useQueryClient();
  const [locked, setLocked] = useState<boolean>(false);
  const [inputKey, setInputKey] = useState<string>('');
  const [hasStoredKey, setHasStoredKey] = useState<boolean>(() => Boolean(getStoredAccessKey()));

  useEffect(() => {
    const handler = () => {
      setLocked(true);
    };
    window.addEventListener(ACCESS_KEY_REQUIRED_EVENT, handler);
    return () => window.removeEventListener(ACCESS_KEY_REQUIRED_EVENT, handler);
  }, []);

  const handleUnlock = (e: React.FormEvent) => {
    e.preventDefault();
    if (!inputKey.trim()) return;
    setStoredAccessKey(inputKey.trim());
    setHasStoredKey(true);
    setInputKey('');
    setLocked(false);
    queryClient.invalidateQueries();
  };

  const handleLock = () => {
    clearStoredAccessKey();
    setHasStoredKey(false);
    setLocked(true);
    queryClient.invalidateQueries();
  };

  if (locked) {
    return (
      <div className="max-w-md mx-auto my-16 p-6 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder bg-white dark:bg-fintech-card shadow-sm space-y-4">
        <div className="flex items-center gap-2.5 text-slate-900 dark:text-white">
          <KeyRound className="w-5 h-5 text-blue-600 dark:text-blue-400" />
          <h2 className="text-lg font-bold">Enter Access Key</h2>
        </div>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          This deployment protects <strong>{sectionName}</strong> with a shared access key (
          <code className="font-mono">APP_ACCESS_KEY</code>). The key is stored only in your browser{' '}
          <code className="font-mono">sessionStorage</code> for this tab session.
        </p>
        <form onSubmit={handleUnlock} className="space-y-3">
          <input
            type="password"
            value={inputKey}
            onChange={(e) => setInputKey(e.target.value)}
            placeholder="Paste shared access key"
            autoFocus
            className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            type="submit"
            disabled={!inputKey.trim()}
            className="w-full py-2 text-sm font-semibold rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white transition"
          >
            Unlock {sectionName}
          </button>
        </form>
      </div>
    );
  }

  return (
    <div>
      {hasStoredKey && (
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-3 flex justify-end">
          <button
            type="button"
            onClick={handleLock}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-600 dark:text-slate-300 hover:text-rose-600 transition"
            title="Clear access key from sessionStorage and lock private views"
          >
            <Lock className="w-3.5 h-3.5" />
            Lock Private Data
          </button>
        </div>
      )}
      {children}
    </div>
  );
};
