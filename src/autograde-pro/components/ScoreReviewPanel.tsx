import React, { useEffect, useState } from 'react';
import { api, UnauthorizedError } from '../services/api';
import type { AssignmentScoresResponse, AssignmentScoreSummary, StudentScoreItem } from '../types';
import { Button } from './ui/Button';

const filters = ['全部', '待人工核验', '低分<60', '高分≥90', '已微调'] as const;
type Filter = typeof filters[number];
const anomalyLabels: Record<string, string> = {
  zero_score: '零分', low_outlier: '异常低分', high_outlier: '异常高分', needs_manual_review: '待人工核验',
};

function matches(student: StudentScoreItem, filter: Filter) {
  switch (filter) {
    case '待人工核验': return student.needs_manual_review;
    case '低分<60': return student.final_score != null && student.final_score < 60;
    case '高分≥90': return student.final_score != null && student.final_score >= 90;
    case '已微调': return student.is_manual_override;
    default: return true;
  }
}

function Distribution({ summary: s }: { summary: AssignmentScoreSummary }) {
  const peak = Math.max(1, ...s.histogram.map(b => b.count));
  return (
    <div className="grid gap-6 md:grid-cols-2 items-center border-y py-5">
      <dl className="grid grid-cols-3 gap-4 text-sm tabular-nums">
        {[
          ['已评分', `${s.scored_count} / ${s.total_students}`], ['均值', s.mean], ['中位数', s.median],
          ['人工微调', s.manual_override_count], ['最高分', s.max_score], ['最低分', s.min_score],
        ].map(([label, value]) => (
          <div key={label}><dt className="text-xs text-muted">{label}</dt>
            <dd className="mt-1 text-lg font-semibold">{typeof value === 'number' ? Number(value.toFixed(2)) : value ?? '—'}</dd>
          </div>
        ))}
      </dl>
      <ul aria-label="分数段人数" className="grid grid-cols-5 gap-1 text-center text-xs tabular-nums">
        {s.histogram.map(b => (
          <li key={b.bucket}>
            <div className="flex flex-col justify-end items-center h-24 border-b">
              <span className="mb-1">{b.count} 人</span>
              <span className="bg-blue-600 w-3/4 max-w-16 rounded-t" style={{ height: `${b.count / peak * 75}%` }} />
            </div>
            <span className="block mt-2 text-muted">{b.bucket}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

type Draft = { score: string; criteria: string; verified: boolean };
const initial = (s: StudentScoreItem): Draft => ({
  score: String(s.final_score ?? ''), criteria: s.scoring_criteria ?? '', verified: false,
});
const valid = ({ score }: Draft) => score.trim() !== '' && Number.isFinite(Number(score))
  && Number(score) >= 0 && Number(score) <= 100;

interface Props {
  assignmentId: string;
  onBack: () => void;
  onSaved: (result: AssignmentScoresResponse) => Promise<void>;
  onEditState: (state: 'clean' | 'dirty' | 'saving') => void;
}

export function ScoreReviewPanel({ assignmentId, onBack, onSaved, onEditState }: Props) {
  const [scores, setScores] = useState<AssignmentScoresResponse>();
  const [revision, setRevision] = useState(0);
  const [drafts, setDrafts] = useState(new Map<string, Draft>());
  const [expanded, setExpanded] = useState(new Set<string>());
  const [filter, setFilter] = useState<Filter>('全部');
  const [query, setQuery] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    setError('');
    api.getAssignmentScores(assignmentId, controller.signal).then(result => {
      if (!controller.signal.aborted) setScores(result);
    }).catch(e => {
      if (!controller.signal.aborted && !(e instanceof UnauthorizedError)) setError('成绩加载失败，请重试。');
    });
    return () => controller.abort();
  }, [assignmentId, revision]);

  useEffect(() => {
    onEditState(saving ? 'saving' : drafts.size ? 'dirty' : 'clean');
    if (!drafts.size) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [drafts.size, saving, onEditState]);

  function edit(student: StudentScoreItem, patch: Partial<Draft>) {
    const base = initial(student);
    const draft = { ...(drafts.get(student.name) ?? base), ...patch };
    const next = new Map(drafts);
    if (draft.score === base.score && draft.criteria === base.criteria && !draft.verified) next.delete(student.name);
    else next.set(student.name, draft);
    setDrafts(next);
    setError('');
    setMessage('');
  }

  async function save(entries: [string, Draft][]) {
    if (saving || !entries.length) return;
    const invalid = entries.find(([, draft]) => !valid(draft));
    if (invalid) {
      setError(`请为 ${invalid[0]} 输入 0 至 100 之间的有效分数。`);
      return;
    }
    setSaving(true);
    setMessage('');
    setError('');
    try {
      const result = await api.updateAssignmentScores(assignmentId, entries.map(([name, draft]) => ({
        name, score: Number(draft.score), scoring_criteria: draft.criteria, clear_manual_review: draft.verified,
      })));
      setScores(result);
      const next = new Map(drafts);
      entries.forEach(([name]) => next.delete(name));
      setDrafts(next);
      setMessage(`已保存 ${entries.length} 人的调整，上传时将使用最新成绩与批语。`);
      try {
        await onSaved(result);
      } catch (e) {
        if (!(e instanceof UnauthorizedError)) setError('作业列表刷新失败，请重新选择班级。');
      }
    } catch (e) {
      if (!(e instanceof UnauthorizedError)) setError(`保存失败，修改已保留。${e instanceof Error ? e.message : '请重试。'}`);
    } finally {
      setSaving(false);
    }
  }

  const search = query.trim().toLowerCase();
  const visible = scores?.students.filter(s => matches(s, filter) &&
    (s.name.toLowerCase().includes(search) || s.student_id?.toLowerCase().includes(search))) ?? [];

  const detailed = visible.filter(s => Object.keys(s.question_scores ?? {}).length > 0);
  const allExpanded = detailed.length > 0 && detailed.every(s => expanded.has(s.name));

  return (
    <section className="dv-card max-w-[1500px] mx-auto p-4 md:p-6 space-y-4" aria-label="成绩分布与微调">
      <div className="flex flex-wrap justify-between items-center gap-3">
        <div>
          <h2 className="font-bold text-lg">成绩分布与微调</h2>
          <p className="text-sm text-muted break-all">{scores?.assignment_title}</p>
        </div>
        <Button autoFocus variant="secondary" disabled={saving} onClick={() => {
          if (!drafts.size || window.confirm('放弃未保存的调整并返回作业列表？')) {
            onEditState('clean');
            onBack();
          }
        }}>返回作业列表</Button>
      </div>
      {!scores ? error ? <div role="alert">{error} <Button onClick={() => setRevision(n => n + 1)}>重试</Button></div>
        : <p role="status">正在加载成绩…</p>
        : !scores.has_scores ? <p role="status">暂无批改成绩，请在批改成功后查看。</p>
        : <>
          <Distribution summary={scores.summary} />
          <div className="flex flex-wrap items-center gap-2">
            {filters.map(f => <Button key={f} size="sm" variant={filter === f ? 'primary' : 'secondary'}
              aria-pressed={filter === f} onClick={() => setFilter(f)}>{f}</Button>)}
            <input className="dv-input rounded px-3 py-2 text-sm w-full md:w-52" type="search"
              aria-label="搜索姓名或学号" placeholder="搜索姓名或学号" value={query} onChange={e => setQuery(e.target.value)} />
          </div>
          <div className="sticky -top-4 md:-top-6 z-10 bg-white py-2 space-y-2 border-b text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-muted">显示 {visible.length} 人 · 待人工核验 {scores.summary.manual_review_count} 人</span>
              {!!detailed.length && <Button size="sm" variant="ghost" className="max-md:min-h-11" aria-pressed={allExpanded}
                onClick={() => {
                  const next = new Set(expanded);
                  for (const row of detailed) {
                    if (allExpanded) next.delete(row.name);
                    else next.add(row.name);
                  }
                  setExpanded(next);
                }}>{allExpanded ? '收起' : '展开'}全部逐题明细</Button>}
              <Button size="sm" disabled={!drafts.size} isLoading={saving} onClick={() => save([...drafts])}>
                保存全部修改（{drafts.size}）
              </Button>
            </div>
            {message && <p role="status" className="text-emerald-700">{message}</p>}
            {error && <p role="alert" className="text-rose-700">{error}</p>}
          </div>
          {!visible.length && <p role="status" className="text-muted">没有符合条件的学生。</p>}
          <fieldset className="divide-y min-w-0" disabled={saving}>
            {visible.map((s, i) => {
              const questionCount = Object.keys(s.question_scores ?? {}).length;
              const open = expanded.has(s.name);
              const detailId = 'question-scores-' + i;
              const draft = drafts.get(s.name);
              const values = draft ?? initial(s);
              const invalid = !!draft && !valid(draft);
              const tags = new Set<string>(s.anomalies);
              if (s.needs_manual_review) tags.add('needs_manual_review');
              return (
                <div key={s.name} className="grid grid-cols-1 gap-3 py-4 xl:grid-cols-[minmax(0,1fr)_8rem_minmax(12rem,1fr)_auto] items-center text-sm">
                  <div>
                    <div className="flex items-center flex-wrap gap-2 break-all">
                      <strong>{s.name}</strong><span className="text-muted">{s.student_id}</span>
                      {s.has_attachment && <span className="text-xs text-primary">含附件</span>}
                      {Array.from(tags).map(tag => <span key={tag} title={tag} className="text-xs bg-amber-50 text-amber-900 px-1.5 py-1 rounded">
                        {anomalyLabels[tag] ?? tag}</span>)}
                    </div>
                    <p className="mt-2 text-xs text-muted tabular-nums leading-6">
                      原始分 {s.original_score ?? '—'} · 归一化分 {s.normalized_score ?? '—'} · 人工微调分 {s.manual_score ?? '—'}
                      <strong className="ml-2 text-primary">最终生效分 {s.final_score ?? '—'}</strong>
                    </p>
                    {!!questionCount && <Button size="sm" variant="ghost" className="max-md:min-h-11" aria-expanded={open}
                      aria-controls={detailId} onClick={() => {
                        const next = new Set(expanded);
                        if (open) next.delete(s.name);
                        else next.add(s.name);
                        setExpanded(next);
                      }}>
                      <svg className={'w-4 h-4 mr-1 ' + (open ? 'rotate-90' : '')} viewBox="0 0 20 20" aria-hidden="true">
                        <path d="M7 4l6 6-6 6" fill="none" stroke="currentColor" strokeWidth="2" />
                      </svg>
                      逐题明细 · {questionCount} 题{s.is_manual_override && '（AI 判分，已人工微调总分）'}
                    </Button>}
                  </div>
                  {!!questionCount && open && <ScoreDetails student={s} id={detailId} />}
                  <label className="text-xs text-muted">调整分数
                    <input type="number" min="0" max="100" step="any" aria-label={`${s.name} 调整分数`}
                      aria-invalid={invalid} className="dv-input block w-full p-2 mt-1 rounded text-sm aria-invalid:border-rose-600"
                      value={values.score} onChange={e => edit(s, { score: e.target.value })} />
                    {invalid && <span className="text-rose-700">请输入 0 至 100 分</span>}
                  </label>
                  <label className="text-xs text-muted">评分依据 / 批语
                    <textarea rows={2} className="dv-input block w-full p-2 mt-1 rounded text-sm" aria-label={`${s.name} 批语`}
                      value={values.criteria} onChange={e => edit(s, { criteria: e.target.value })} />
                  </label>
                  <div className="flex flex-wrap xl:flex-col xl:w-28 gap-2 items-center">
                    {s.needs_manual_review && <label className="flex gap-2 text-xs items-center max-md:min-h-11">
                      <input type="checkbox" checked={values.verified} onChange={e => edit(s, { verified: e.target.checked })} />已人工核验
                    </label>}
                    <Button size="sm" variant="secondary" aria-label={`保存 ${s.name}`}
                      disabled={!draft || invalid} onClick={() => draft && save([[s.name, draft]])}>保存</Button>
                  </div>
                </div>
              );
            })}
          </fieldset>
        </>}
    </section>
  );
}

function ScoreDetails({ student, id }: { student: StudentScoreItem; id: string }) {
  const [showAll, setShowAll] = useState(false);
  const entries = Object.entries(student.question_scores).sort(([a], [b]) => a.localeCompare(b, 'zh-CN', { numeric: true }));
  const total = Number(entries.reduce((sum, [, q]) => sum + q.score, 0).toFixed(2));
  const redistributed = entries.some(([, q]) => q.grading_mode === 'skipped_redistribute');
  return <div id={id} className="xl:order-last xl:col-span-4 scroll-mt-28 md:scroll-mt-16 min-w-0 rounded-lg border border-slate-200 bg-slate-50/60 divide-y [overflow-wrap:anywhere]">
    {entries.slice(0, showAll ? entries.length : 6).map(([key, q]) =>
      <div key={key} className="grid grid-cols-2 md:grid-cols-[5rem_6.5rem_minmax(0,1fr)] gap-2 p-3">
        <strong>{key}</strong>
        <span className={`text-right md:text-left font-semibold tabular-nums ${q.score === q.max_score ? 'text-emerald-700' : !q.score ? 'text-rose-700' : 'text-slate-900'}`}>
          {q.score} <span className="text-slate-600 font-normal">/ {q.max_score}</span>
        </span>
        <div className="col-span-2 md:col-span-1 flex flex-wrap gap-1 text-xs leading-5">
          {q.grading_mode !== 'standard' && <span className="rounded bg-slate-200 text-slate-800 px-2">免做 · {q.grading_mode === 'skipped_full_credit' ? '给满分' : '重分配'}</span>}
          {q.matched_items.map((v, i) => <span key={'hit' + i} className="rounded border border-emerald-100 bg-emerald-50 text-emerald-800 px-2">✓ {v}</span>)}
          {q.deductions.map((v, i) => <span key={'miss' + i} className="rounded border border-rose-100 bg-rose-50 text-rose-800 px-2">− {v}</span>)}
          <p className="w-full text-slate-600">{q.reason}</p>
        </div>
      </div>)}
    {entries.length > 6 && <Button variant="ghost" size="sm" className="max-md:min-h-11" onClick={() => setShowAll(!showAll)}>
      {showAll ? '收起至前 6 题' : '显示全部'}
    </Button>}
    <p className="p-3 text-xs text-slate-600">逐题合计 {total} {redistributed ? '· 重分配后' : total === student.original_score ? '=' : '·'} 原始分 {student.original_score ?? '—'}
      {student.is_manual_override && ` · 最终生效分已人工微调为 ${student.final_score}，逐题明细为 AI 原始判分`}
    </p>
  </div>;
}
