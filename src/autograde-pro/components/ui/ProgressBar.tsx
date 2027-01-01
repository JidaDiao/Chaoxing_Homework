import React from 'react';

interface ProgressBarProps {
  value: number;
  label?: string;
  status?: string;
  compact?: boolean;
}

export const ProgressBar: React.FC<ProgressBarProps> = ({ value, label = '进度', status = 'running', compact = false }) => {
  const safeValue = Math.max(0, Math.min(100, value));
  const normalizedStatus = status === 'completed' ? 'success' : status;
  const glowClass = normalizedStatus === 'running'
    ? 'shadow-[0_6px_14px_rgba(30,64,175,0.25)]'
    : normalizedStatus === 'failed'
      ? 'shadow-[0_6px_14px_rgba(225,29,72,0.25)]'
      : 'shadow-[0_6px_14px_rgba(22,163,74,0.25)]';
  const barColor = normalizedStatus === 'failed'
    ? 'from-rose-600 via-rose-500 to-orange-400'
    : normalizedStatus === 'success'
      ? 'from-emerald-600 via-green-500 to-lime-400'
      : 'from-blue-600 via-blue-500 to-sky-400';

  return (
    <div className="w-full">
      <div className={`flex items-center justify-between ${compact ? 'mb-1' : 'mb-2'}`}>
        <span className="text-[10px] uppercase tracking-wider text-slate-500">{label}</span>
        <span className="text-[10px] font-mono text-slate-600">{safeValue.toFixed(0)}%</span>
      </div>
      <div className={`relative w-full ${compact ? 'h-1.5' : 'h-2.5'} bg-slate-200/80 border border-slate-200 rounded-full overflow-hidden`}>
        <div
          className={`absolute inset-y-0 left-0 bg-gradient-to-r ${barColor} ${glowClass} transition-all duration-500`}
          style={{ width: `${safeValue}%` }}
        />
        {normalizedStatus === 'running' && (
          <div className="absolute inset-0 opacity-40 animate-pulse bg-[radial-gradient(circle_at_20%_50%,rgba(255,255,255,0.6),rgba(255,255,255,0))]" />
        )}
      </div>
    </div>
  );
};
