import React from 'react';
import type { RubricStatus } from '../types';

const labels = {
  none: ['标准未生成', 'border-slate-200 bg-white text-slate-600'],
  draft: ['标准草稿待确认', 'border-amber-300 bg-amber-50 text-amber-900'],
  locked: ['标准已锁定', 'border-emerald-200 bg-emerald-50 text-emerald-800'],
  reusable: ['可复用平行班标准', 'border-blue-200 bg-blue-50 text-blue-800'],
  generating: ['标准生成中', 'border-blue-200 bg-white text-blue-700'],
};

interface Props {
  status: RubricStatus['status'] | 'generating';
  title?: string;
  onOpen?: () => void;
}

export function RubricStatusBadge({ status, title, onOpen }: Props) {
  const [label, color] = labels[status];
  const style = 'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-4 ' + color;
  const content = <>
    {status === 'draft' && <span className="w-1.5 h-1.5 rounded-full bg-amber-600" />}
    {status === 'generating' && <span className="w-3 h-3 rounded-full border-2 border-t-transparent animate-spin" />}
    {(status === 'locked' || status === 'reusable') &&
      <svg aria-hidden="true" className="w-3 h-3 shrink-0" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6">
        <rect x="4" y="8" width="12" height="10" rx="2" />
        <path d={status === 'locked' ? 'M6 8V6a4 4 0 1 1 8 0v2M10 12v2' : 'M7 6V2h12v12h-2'} />
      </svg>}
    {label}
  </>;
  return onOpen ? <button className={style + ' relative focus-ring after:absolute after:-inset-1.5'}
    aria-label={`查看《${title}》批改标准：${label}`} onClick={e => {
      e.stopPropagation();
      onOpen();
    }}>{content}</button> : <span className={style}>{content}</span>;
}
