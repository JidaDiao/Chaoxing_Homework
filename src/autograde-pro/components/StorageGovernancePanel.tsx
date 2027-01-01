import React, { useEffect, useState } from 'react';
import { api, UnauthorizedError } from '../services/api';
import type { StorageCleanupResult, StorageStats } from '../types';
import { Button } from './ui/Button';

function size(bytes: number) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit++;
  }
  return `${Number(value.toFixed(2))} ${units[unit]}`;
}

const options = [
  ['clean_empty_upload_dirs', '空上传目录'],
  ['clean_image_cache', '超期图片缓存'],
  ['clean_redundant_task_dirs', '历史冗余任务目录'],
] as const;

export function StorageGovernancePanel() {
  const [expanded, setExpanded] = useState(false);
  const [stats, setStats] = useState<StorageStats>();
  const [revision, setRevision] = useState(0);
  const [retention, setRetention] = useState('7');
  const [selected, setSelected] = useState({
    clean_empty_upload_dirs: true, clean_image_cache: true, clean_redundant_task_dirs: true,
  });
  const [result, setResult] = useState<StorageCleanupResult>();
  const [busy, setBusy] = useState<'preview' | 'cleanup'>();
  const [error, setError] = useState('');
  const days = Number(retention);
  const validDays = retention !== '' && Number.isSafeInteger(days) && days >= 0;
  const ready = validDays && Object.values(selected).some(Boolean);
  const canClean = ready && result?.dry_run && result.items.length > 0;

  useEffect(() => {
    if (!expanded) return;
    const controller = new AbortController();
    setError('');
    api.getStorageStats(controller.signal).then(data => {
      if (!controller.signal.aborted) setStats(data);
    }).catch(e => {
      if (!controller.signal.aborted && !(e instanceof UnauthorizedError)) setError('无法获取存储统计，请检查网络。');
    });
    return () => controller.abort();
  }, [expanded, revision]);

  function invalidate() {
    setResult(undefined);
    setError('');
  }

  async function cleanup(preview: boolean) {
    if (!ready || busy || (!preview && !canClean)) return;
    if (!preview && !window.confirm(
      `预览共 ${result.items.length} 项，可释放 ${size(result.reclaimed_bytes)}。保留 ${days} 天，执行时将重新检查匹配项。清理不可撤销，确认继续？`
    )) return;
    invalidate();
    setBusy(preview ? 'preview' : 'cleanup');
    try {
      const response = await api.cleanupStorage({ ...selected, dry_run: preview, retention_days: days });
      setStats(response.stats_after);
      setResult(response);
    } catch (e) {
      if (!(e instanceof UnauthorizedError)) {
        setError(`${preview ? '预览失败' : '未能确认清理结果，请重新预览'}。${e instanceof Error ? e.message : ''}`);
      }
    } finally {
      setBusy(undefined);
    }
  }

  return (
    <section className="dv-card p-4 md:px-6 text-sm">
      <button className="w-full flex items-center justify-between gap-3 focus-ring max-md:min-h-11"
        aria-expanded={expanded} aria-controls="storage-content" disabled={!!busy}
        onClick={() => { invalidate(); setStats(undefined); setExpanded(!expanded); }}>
        <span className="font-semibold">存储概览与安全清理</span>
        <span className="text-primary">{expanded ? '收起' : '展开'}</span>
      </button>
      <div id="storage-content" hidden={!expanded}>
        {error && <p role="alert" className="mt-4 text-rose-700">{error} {!stats &&
          <Button variant="secondary" size="sm" onClick={() => setRevision(n => n + 1)}>重试</Button>}</p>}
        {expanded && !error && !stats && <p role="status" className="mt-4">正在获取存储统计…</p>}
        {stats && <div className="mt-4 space-y-4">
          <dl className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4 border-y py-4 tabular-nums">
            <div><dt className="text-muted">总占用</dt><dd className="font-semibold">{size(stats.total_bytes)}（{stats.total_bytes} 字节）</dd></div>
            <div><dt className="text-muted">任务目录 _tasks</dt><dd>{stats.tasks_total_dirs} 个 · {size(stats.tasks_total_bytes)}</dd></div>
            <div><dt className="text-muted">任务目录分类</dt><dd>空上传 {stats.empty_upload_dirs} · 历史冗余 {stats.redundant_history_dirs} · 受保护 {stats.protected_dirs}</dd></div>
            <div><dt className="text-muted">图片缓存 _image_cache</dt><dd>{stats.image_cache_files} / {stats.image_cache_max_files} 个文件 · {size(stats.image_cache_bytes)} / {size(stats.image_cache_max_bytes)}</dd></div>
          </dl>
          <p className="text-muted">绝不删除任何作业最近一次成功批改目录及运行中任务目录。请先预览清理范围。</p>
          <fieldset disabled={!!busy} className="flex flex-wrap gap-x-5 gap-y-2 items-center">
            <label>保留天数 <input type="number" min="0" step="1" value={retention} aria-invalid={!validDays}
              className="dv-input w-20 rounded px-2 py-1.5" onChange={e => { setRetention(e.target.value); invalidate(); }} /></label>
            {options.map(([key, label]) => (
              <label key={key} className="flex gap-2 items-center max-md:min-h-11">
                <input type="checkbox" checked={selected[key]} onChange={e => {
                  setSelected({ ...selected, [key]: e.target.checked });
                  invalidate();
                }} />{label}
              </label>
            ))}
          </fieldset>
          {!ready && <p role="alert" className="text-rose-700">{validDays ? '请选择至少一项清理内容。' : '保留天数须为非负整数。'}</p>}
          <div className="flex flex-wrap gap-3">
            <Button disabled={!ready || !!busy} isLoading={busy === 'preview'} onClick={() => cleanup(true)}>预览清理</Button>
            <Button variant="danger" disabled={!canClean || !!busy} isLoading={busy === 'cleanup'} onClick={() => cleanup(false)}>一键安全清理</Button>
          </div>
          {result && <div className="space-y-2">
            <p role="status" className="font-medium">
              {result.dry_run ? '待清理' : '已清理'} {result.items.length} 项，
              {result.dry_run ? '可释放' : '已释放'} {size(result.reclaimed_bytes)} · 跳过受保护目录 {result.protected_skipped_dirs} 个
            </p>
            <ul className="max-h-44 overflow-y-auto divide-y text-xs text-muted">
              {result.items.map(item => <li key={item.path} className="py-2 flex justify-between gap-3">
                <code className="break-all">{item.path}</code><span className="shrink-0">{size(item.bytes)}</span>
              </li>)}
            </ul>
          </div>}
        </div>}
      </div>
    </section>
  );
}
