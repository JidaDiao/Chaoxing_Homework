import React from 'react';

interface BadgeProps {
  status: 'running' | 'success' | 'failed' | 'stopped' | 'pending';
}

export const Badge: React.FC<BadgeProps> = ({ status }) => {
  const styles = {
    running: "bg-blue-50 text-blue-700 border-blue-200",
    success: "bg-emerald-50 text-emerald-700 border-emerald-200",
    failed: "bg-rose-50 text-rose-700 border-rose-200",
    stopped: "bg-slate-100 text-slate-600 border-slate-200",
    pending: "bg-amber-50 text-amber-700 border-amber-200",
  };

  const labels = {
    running: '运行中',
    success: '已完成',
    failed: '失败',
    stopped: '已停止',
    pending: '等待中'
  };

  return (
    <span className={`inline-flex items-center justify-center px-2 py-0.5 rounded text-[10px] font-mono font-medium border ${styles[status]}`}>
      {labels[status]}
    </span>
  );
};
