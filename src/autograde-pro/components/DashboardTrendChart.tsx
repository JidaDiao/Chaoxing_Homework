import React, { useEffect, useState } from 'react';
import { api, UnauthorizedError } from '../services/api';
import type { DashboardDailyTrend, DashboardMetrics, TrendDays } from '../types';
import { Button } from './ui/Button';

const series = { total: '全部', crawl: '爬取', grade: '批改', upload: '上传' };
type Series = keyof typeof series;
const keys = Object.keys(series) as Series[];

function DailyBars({ rows, kind }: { rows: DashboardDailyTrend[]; kind: Series }) {
  const [active, setActive] = useState<number | null>(null);
  const success = `${kind}_success` as const;
  const failed = `${kind}_failed` as const;
  const max = Math.max(0, ...rows.flatMap(row => [row[success], row[failed]]));
  if (!max) return <p role="status" className="py-16 text-center text-sm text-muted">所选时段暂无成功或失败记录</p>;

  const step = Math.ceil(max / 4);
  const top = step * 4;
  const current = active == null ? undefined : rows[active];
  const describe = (row: DashboardDailyTrend) => keys.map(key =>
    `${series[key]}成功 ${row[`${key}_success`]}，失败 ${row[`${key}_failed`]}`).join('，');

  return (
    <div className="relative mt-5 mb-7 h-44 ml-10 text-xs tabular-nums text-muted">
      {[0, 1, 2, 3, 4].map(i => (
        <div key={i} className="absolute w-full border-t border-slate-200" style={{ bottom: `${i * 25}%` }}>
          <span className="absolute right-full mr-2 -translate-y-1/2">{i * step}</span>
        </div>
      ))}
      <div className="absolute inset-0 flex">
        {rows.map((row, i) => (
          <button key={row.date} aria-label={`${row.date}，${describe(row)}`}
            className="relative flex flex-1 min-w-0 justify-center items-end hover:bg-blue-50 focus-ring"
            onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)}
            onFocus={() => setActive(i)} onBlur={() => setActive(null)}
            onClick={() => setActive(i)} onKeyDown={e => { if (e.key === 'Escape') setActive(null); }}>
            <span className="bg-blue-600 rounded-t-sm w-1/3 max-w-5" style={{ height: `${100 * row[success] / top}%` }} />
            <span className="bg-rose-600 rounded-t-sm w-1/3 max-w-5" style={{ height: `${100 * row[failed] / top}%` }} />
            {(i === rows.length - 1 || (i % Math.ceil(rows.length / 6) === 0 && i < rows.length - 2)) && (
              <span className={`absolute top-full mt-2 whitespace-nowrap ${i === 0 ? 'left-0' : i === rows.length - 1 ? 'right-0' : ''}`}>
                {row.date.slice(5)}
              </span>
            )}
          </button>
        ))}
      </div>
      {current && (
        <div role="tooltip" className={`pointer-events-none absolute top-0 rounded-md bg-slate-900 px-3 py-2 text-white shadow-lg ${
          active != null && active < rows.length / 2 ? 'right-0' : 'left-0'
        }`}>
          <div className="mb-1 font-semibold">{current.date}</div>
          {keys.map(k => <div key={k}>{series[k]}　成功 {current[`${k}_success`]}　失败 {current[`${k}_failed`]}</div>)}
        </div>
      )}
    </div>
  );
}

export function DashboardTrendChart() {
  const [days, setDays] = useState<TrendDays>(7);
  const [kind, setKind] = useState<Series>('total');
  const [data, setData] = useState<DashboardMetrics>();
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    const refresh = async () => {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const result = await api.getDashboardMetrics(days, controller.signal);
        if (!controller.signal.aborted) {
          setData(result);
          setError('');
        }
      } catch (e) {
        if (!controller.signal.aborted && !(e instanceof UnauthorizedError)) setError('统计加载失败，请检查网络后重试。');
      } finally {
        pending = false;
      }
    };
    setData(undefined);
    setError('');
    refresh();
    const timer = window.setInterval(refresh, 30000);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [days, revision]);

  const s = data?.days === days ? data.summary : undefined;
  return (
    <section className="dv-card p-4 md:p-6 min-w-0 xl:col-span-9" aria-label="任务与作业统计">
      {s && <dl className="grid grid-cols-2 md:grid-cols-4 gap-3 border-b pb-4 mb-4">
        {[
          ['已爬取作业', s.crawled_assignments], ['已批改作业', s.graded_assignments],
          ['已上传作业', s.uploaded_assignments], ['待人工核验作业', s.manual_review_assignments],
        ].map(([label, value]) => (
          <div key={label}><dt className="text-xs text-muted">{label}</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums">{value}</dd></div>
        ))}
      </dl>}
      <div className="flex flex-wrap gap-2 items-center justify-between">
        <h2 className="font-bold">每日任务趋势</h2>
        <div className="flex gap-1">
          {([7, 14, 30] as const).map(n => <Button key={n} size="sm" aria-pressed={days === n}
            variant={days === n ? 'primary' : 'ghost'} onClick={() => setDays(n)}>{n} 天</Button>)}
        </div>
      </div>
      {error ? <p role="alert" className="mt-4 text-sm text-rose-700">{error} <Button size="sm" variant="secondary" onClick={() => setRevision(n => n + 1)}>重试</Button></p>
        : !s ? <p role="status" className="py-12 text-center text-muted">正在加载统计…</p> : <>
          <p className="mt-2 text-sm text-muted">共 {s.total_tasks} 个任务 · 运行中 {s.running_tasks} · 排队 {s.pending_tasks} · 成功 {s.success_tasks} · 失败 {s.failed_tasks}</p>
          <div className="mt-4 flex flex-wrap justify-between items-center gap-2 text-xs">
            <div className="flex flex-wrap">
              {keys.map(key => <Button key={key} size="xs" aria-pressed={kind === key}
                variant={kind === key ? 'secondary' : 'ghost'} onClick={() => setKind(key)}>{series[key]}</Button>)}
            </div>
            <div className="flex items-center gap-2">
              <span className="bg-blue-600 w-3 h-3 rounded-sm" />成功
              <span className="bg-rose-600 w-3 h-3 rounded-sm" />失败
            </div>
          </div>
          <DailyBars rows={data.daily_trends} kind={kind} />
        </>}
    </section>
  );
}
