import React from 'react';
import { Clock } from 'lucide-react';

interface ProvisionalBadgeProps {
  isProvisional?: boolean;
  asOf?: string | null;
  compact?: boolean;
}

export function formatAsOfShort(asOf?: string | null): string {
  if (!asOf) return '';
  const d = new Date(asOf);
  if (Number.isNaN(d.getTime())) return asOf;
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export const ProvisionalBadge: React.FC<ProvisionalBadgeProps> = ({
  isProvisional,
  asOf,
  compact = false,
}) => {
  if (!isProvisional) return null;
  const timeTxt = formatAsOfShort(asOf);
  return (
    <span
      title={`Provisional intraday bar: exchange is currently open and today's daily bar is not yet finalized${asOf ? ` (as of ${asOf})` : ''}.`}
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-amber-500/15 text-amber-300 border border-amber-500/30 whitespace-nowrap"
    >
      <Clock className="w-3 h-3 shrink-0" />
      <span>{compact ? 'Provisional' : 'Provisional (intraday)'}</span>
      {!compact && timeTxt && <span className="text-amber-400/80">· {timeTxt}</span>}
    </span>
  );
};
