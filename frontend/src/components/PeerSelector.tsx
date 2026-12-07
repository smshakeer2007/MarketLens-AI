/**
 * PeerSelector
 * Displays curated peers for a ticker; lets the user add or remove custom tickers.
 * Shows "No curated peers available" when the backend returns source === "none".
 */
import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getPeers } from '../api/phase2';
import { Users, Plus, X, Info, AlertTriangle } from 'lucide-react';

interface Props {
  ticker: string;
  sector?: string | null;
  industry?: string | null;
  selectedPeers: string[];
  onPeersChange: (peers: string[]) => void;
}

export const PeerSelector: React.FC<Props> = ({
  ticker,
  sector,
  industry,
  selectedPeers,
  onPeersChange,
}) => {
  const [customInput, setCustomInput] = useState('');

  const { data, isLoading, error } = useQuery({
    queryKey: ['peers', ticker, sector, industry],
    queryFn: () => getPeers(ticker, sector, industry),
    staleTime: 1000 * 60 * 60 * 24,
    enabled: !!ticker,
  });

  const curatedPeers = data?.peers ?? [];
  const noPeers = data?.source === 'none';

  const toggle = (peer: string) => {
    if (selectedPeers.includes(peer)) {
      onPeersChange(selectedPeers.filter(p => p !== peer));
    } else {
      onPeersChange([...selectedPeers, peer]);
    }
  };

  const addCustom = () => {
    const t = customInput.trim().toUpperCase();
    if (!t || selectedPeers.includes(t) || t === ticker.toUpperCase()) return;
    onPeersChange([...selectedPeers, t]);
    setCustomInput('');
  };

  const removeSelected = (peer: string) => {
    onPeersChange(selectedPeers.filter(p => p !== peer));
  };

  return (
    <div className="bg-white dark:bg-fintech-card p-5 rounded-2xl border border-slate-200 dark:border-fintech-cardBorder shadow-sm space-y-4">
      <div className="flex items-center gap-2">
        <Users className="w-5 h-5 text-blue-500" />
        <h3 className="font-bold text-slate-900 dark:text-white text-sm">Peer Group</h3>
      </div>

      {isLoading && <div className="text-xs text-slate-400 animate-pulse">Loading curated peers…</div>}

      {error && (
        <div className="flex items-center gap-2 text-xs text-red-500">
          <AlertTriangle className="w-3.5 h-3.5" /> Could not load peers.
        </div>
      )}

      {noPeers && !isLoading && (
        <div className="flex items-start gap-2 text-xs text-slate-400">
          <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          No curated peers available for this ticker's sector/industry. You can add tickers manually below.
        </div>
      )}

      {/* Curated chips */}
      {curatedPeers.length > 0 && (
        <div className="space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">Curated peers</p>
          <div className="flex flex-wrap gap-2">
            {curatedPeers.map(peer => {
              const selected = selectedPeers.includes(peer);
              return (
                <button
                  key={peer}
                  onClick={() => toggle(peer)}
                  className={`px-2.5 py-1 text-xs font-semibold rounded-full border transition ${
                    selected
                      ? 'bg-blue-600 border-blue-600 text-white'
                      : 'border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:border-blue-400 dark:hover:border-blue-500'
                  }`}
                >
                  {peer}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Selected custom peers */}
      {selectedPeers.filter(p => !curatedPeers.includes(p)).length > 0 && (
        <div className="space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">Custom peers</p>
          <div className="flex flex-wrap gap-2">
            {selectedPeers
              .filter(p => !curatedPeers.includes(p))
              .map(peer => (
                <span key={peer} className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold rounded-full bg-purple-100 dark:bg-purple-950/50 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
                  {peer}
                  <button onClick={() => removeSelected(peer)} className="hover:text-red-500 transition">
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
          </div>
        </div>
      )}

      {/* Add custom ticker */}
      <div className="flex items-center gap-2">
        <input
          type="text"
          value={customInput}
          onChange={e => setCustomInput(e.target.value.toUpperCase())}
          onKeyDown={e => e.key === 'Enter' && addCustom()}
          placeholder="Add ticker (e.g. AAPL)"
          className="flex-1 px-3 py-1.5 text-xs rounded-lg bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500/50"
        />
        <button
          onClick={addCustom}
          className="p-1.5 rounded-lg bg-blue-600 text-white hover:bg-blue-700 transition"
        >
          <Plus className="w-4 h-4" />
        </button>
      </div>

      {selectedPeers.length > 0 && (
        <div className="text-[11px] text-slate-400">
          {selectedPeers.length} peer{selectedPeers.length !== 1 ? 's' : ''} selected. Use the Compare page to view full analysis.
        </div>
      )}
    </div>
  );
};

export default PeerSelector;
