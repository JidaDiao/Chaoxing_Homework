import React from 'react';

const formatTime = (value?: string | null) => {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
};

export const UploadStatusBadge: React.FC<{
  status?: string | null;
  uploadedAt?: string | null;
}> = ({ status, uploadedAt }) => {
  const normalized = status && status.trim().length > 0 ? status : '未上传';
  const color =
    normalized === '已上传'
      ? 'text-emerald-600'
      : normalized === '上传失败'
      ? 'text-rose-600'
      : 'text-slate-500';
  const hint = normalized === '上传失败' ? '可重试' : '';
  const timeText = formatTime(uploadedAt);

  return (
    <div className="text-[11px] text-slate-500 flex flex-col gap-0.5">
      <span className={`${color} font-medium`}>上传: {normalized}{hint ? ` · ${hint}` : ''}</span>
      {timeText ? <span className="text-slate-500">时间: {timeText}</span> : null}
    </div>
  );
};
