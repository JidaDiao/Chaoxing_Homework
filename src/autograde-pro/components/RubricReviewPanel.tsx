import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import type { CommonPattern, QuestionRubric, RubricResponse } from '../types';
import { api, UnauthorizedError, RubricValidationError } from '../services/api';
import { decide, differences, isExemption, isOral, percent, rounded, updateBody, validateQuestion } from '../utils/rubric';
import { QuestionNote, QuestionRubricCard, type Prompt } from './QuestionRubricCard';
import { RubricStatusBadge } from './RubricStatusBadge';
import { Button } from './ui/Button';

function ReuseBanner({ data, onReuse, busy }: { data: RubricResponse; onReuse: (id: string) => void; busy: boolean }) {
  const [selected, setSelected] = useState('');
  const [expanded, setExpanded] = useState(false);
  const [hidden, setHidden] = useState(false);
  const source = data.parallel.find(p => p.id === (data.source_rubric_id || selected)) || data.parallel[0];
  if (data.source_rubric_id) return <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-emerald-800">
    已复用{data.parallel.find(p => p.id === data.source_rubric_id)?.class_name || '平行班'}标准{data.status === 'draft' && '，可继续微调后锁定'}
  </div>;
  if (!source || hidden || data.status === 'locked') return null;
  const diffs = differences(data.precheck, source.precheck);
  const top = diffs[0];
  return <section className="rounded-lg border border-blue-200 bg-blue-50/70 p-3 space-y-2 text-xs leading-5">
    <h3 className="font-semibold text-sm text-primary">{source.class_name} 已锁定同题标准，可直接复用</h3>
    {data.parallel.length > 1 && <select className="gb-input p-2 rounded max-w-full" aria-label="复用来源" value={source.id} onChange={e => setSelected(e.target.value)}>
      {data.parallel.map(p => <option key={p.id} value={p.id}>{p.class_name} · {p.title}</option>)}
    </select>}
    <p>来源《{source.title}》· {source.precheck.question_order.length} 题指纹一致。带入评分项与补充说明，保留本班预扫统计。</p>
    {top?.delta >= 15 && <p className="text-amber-800">{top.qid} {top.label} {source.class_name} {top.from} → 本班 {top.to}，请确认两班口头要求是否相同。</p>}
    <div className="flex flex-wrap gap-1">
      {!!diffs.length && <Button variant="ghost" size="xs" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        {expanded ? '收起差异' : `查看全部差异（${diffs.length}）`}
      </Button>}
      <Button variant="ghost" size="xs" onClick={() => setHidden(true)}>不复用</Button>
      <Button className="max-md:flex-1" size="sm" isLoading={busy} onClick={() => onReuse(source.id)}>一键复用</Button>
    </div>
    {expanded && <ul>{diffs.map(d => <li key={d.qid + d.label} className={d.delta >= 15 ? 'bg-amber-50 text-amber-800' : ''}>
      {d.qid} · {d.label} · {d.from} → {d.to}
    </li>)}</ul>}
  </section>;
}

const tags = {
  suspected_oral_rule: ['疑似口头约定', 'bg-rose-600 text-white'],
  stem_ref_conflict: ['题干参考冲突', 'bg-amber-100 text-amber-900'],
  common_mistake: ['普遍错误', 'bg-slate-200 text-slate-800'],
  acceptable_variant: ['等价写法', 'bg-emerald-50 text-emerald-800'],
};

function Patterns({ data, saved, prompts, onChange, jump }: {
  data: RubricResponse; saved: RubricResponse; prompts: Record<string, Prompt>; onChange: (data: RubricResponse) => void; jump: (key: string) => void;
}) {
  const order = Object.keys(tags);
  const patterns = [...data.common_patterns].sort((a, b) =>
    order.indexOf(a.type) - order.indexOf(b.type) || b.affected_count - a.affected_count);
  const variants = patterns.filter(p => p.type === 'acceptable_variant' && p.decision === 'pending');
  const locked = data.status === 'locked';

  function choose(p: CommonPattern, action: CommonPattern['decision']) {
    const original = saved.common_patterns.find(o => o.id === p.id).decision;
    // The write API accepts only accept/reject. A local toggle can undo an unsaved decision.
    const decision = action === p.decision ? original : action;
    onChange(decide(data, p, decision));
    if (decision === 'accepted' && p.type === 'stem_ref_conflict') jump(p.qid);
  }

  return <section className="space-y-3">
    <header className="flex flex-wrap items-center justify-between">
      <h3 className="font-semibold">AI 共性分析 · {patterns.length}</h3>
      {!locked && !!variants.length && <Button size="xs" variant="ghost" onClick={() =>
        onChange(variants.reduce((draft, p) => decide(draft, p, 'accepted'), data))}>采纳全部等价写法（{variants.length}）</Button>}
    </header>
    {!patterns.length && <p className="text-slate-600">未发现需要处理的共性问题。</p>}
    {patterns.map(p => {
      const [label, color] = tags[p.type];
      const prompt = prompts[p.qid];
      const stem = prompt?.题干?.text;
      const accepted = p.decision === 'accepted';
      const rejected = p.decision === 'rejected';
      // Reuse copies accepted findings, but scan results are recomputed for this class.
      const fromSource = data.source_rubric_id && !p.id.startsWith('scan:');
      const classSize = data.precheck.student_count;
      const showClassSize = !fromSource && classSize > 0 && p.affected_count <= classSize;
      const original = saved.common_patterns.find(o => o.id === p.id).decision;
      return <article key={p.id} className={`space-y-2 border rounded-lg p-3 ${rejected ? 'bg-slate-50 text-slate-600' : isOral(p) ? 'border-rose-200 bg-rose-50/70' : 'bg-white'}`}>
        <div className="flex items-center flex-wrap gap-2 text-xs">
          <span className={'rounded px-2 py-1 font-semibold ' + (rejected ? 'bg-slate-200 text-slate-600' : color)}>{isOral(p) && '⚠ '}{label}</span>
          <button className="text-primary focus-ring" onClick={() => jump(p.qid)}>{p.qid} ↗</button>
          <span className="ml-auto">{accepted ? '✓ 已采纳' : rejected ? '已忽略' : '待处理'}</span>
        </div>
        <p>{p.description}</p>
        {!rejected && <>
          {p.type === 'stem_ref_conflict' && prompt && <div className="grid grid-cols-2 gap-2 text-xs">
            <div>题干<p className="font-mono whitespace-pre-wrap line-clamp-4">{Array.isArray(stem) ? stem.join('\n') : stem}</p></div>
            <div>参考答案<p className="font-mono whitespace-pre-wrap line-clamp-4">{prompt.正确答案}</p></div>
          </div>}
          <div className="flex items-center gap-2 text-xs text-slate-600">
            <div className="flex-1 h-1.5 rounded-full overflow-hidden bg-slate-200">
              <div className={`h-full ${isOral(p) ? 'bg-rose-500' : 'bg-slate-500'}`} style={{ width: percent(p.affected_ratio) }} />
            </div>
            <span>{fromSource && '来源班 '}{p.affected_count}{showClassSize && ` / ${classSize}`} 人 · {percent(p.affected_ratio)}</span>
          </div>
          <p className="text-xs leading-5 text-slate-700">建议 · {p.suggestion}</p>
          {isExemption(p) && <p className="text-xs leading-5 text-rose-800">确认课上确有免做要求后再采纳。未采纳时默认按原题评分，异常空白会在报告中预警。</p>}
        </>}
        {!locked && <div className="flex flex-wrap gap-1">
          {rejected && original === 'pending' ? <Button variant="ghost" size="xs" onClick={() => choose(p, 'pending')}>恢复为待处理</Button> : <>
            <Button size="xs" variant={accepted ? 'primary' : 'secondary'} aria-pressed={accepted} disabled={accepted && original === p.decision}
              onClick={() => choose(p, 'accepted')}>{isExemption(p) ? '采纳为免做' : '采纳'}</Button>
            <Button size="xs" variant="ghost" aria-pressed={rejected} disabled={rejected && original === p.decision}
              onClick={() => choose(p, 'rejected')}>{isExemption(p) ? '忽略，按原题评分' : '忽略'}</Button>
          </>}
        </div>}
      </article>;
    })}
  </section>;
}

interface Props {
  assignmentId: string;
  className?: string;
  position?: number;
  total?: number;
  onClose: () => void;
  onCreated: () => void;
  onGenerating?: (busy: boolean) => void;
}

type Action = 'generate' | 'reuse' | 'save' | 'regenerate' | 'unlock' | 'lock' | 'task';

export const RubricReviewPanel: React.FC<Props> = ({ assignmentId, className, position = 1, total = 1, onClose, onCreated, onGenerating }: Props) => {
  const dialog = useRef<HTMLDialogElement>(null);
  const [saved, setSaved] = useState<RubricResponse>();
  const [data, setData] = useState<RubricResponse>();
  const [prompts, setPrompts] = useState<Record<string, Prompt>>({});
  const [revision, setRevision] = useState(0);
  const [action, setAction] = useState<Action>();
  const [error, setError] = useState('');
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});
  const [taskFailed, setTaskFailed] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [highlight, setHighlight] = useState('');
  const [notesChanged, setNotesChanged] = useState(false);
  const dirty = data !== saved;
  const locked = data?.status === 'locked';
  const empty = data?.status === 'none';
  const generating = action === 'generate' || action === 'regenerate';
  const keys = [...(data?.precheck.question_order ?? [])].sort((a, b) => a.localeCompare(b, 'zh-CN', { numeric: true }));
  const questions: Record<string, QuestionRubric> = data?.rubric?.questions ?? {};
  const max = rounded(Object.values(questions).reduce((n, q) => n + q.max_score, 0));
  const checks = Object.fromEntries(Object.entries(questions).map(([key, q]) => [key, validateQuestion(q)]));
  if (max > 0 && Object.values(questions).every(q => !q.max_score || q.grading_mode === 'skipped_redistribute')) {
    checks[keys[0]].errors.mode = '至少保留一道可承接分值的题目';
  }
  for (const key of Object.keys(serverErrors)) {
    if (checks[key]) checks[key].errors.server = serverErrors[key];
  }
  const issues = Object.entries(checks).flatMap(([key, check]) => Object.values(check.errors).map(message => ({ key, message })));
  const risks = data?.common_patterns?.filter(p => isOral(p) && p.decision === 'pending') ?? [];

  function install(result?: RubricResponse) {
    setServerErrors({});
    setSaved(result);
    setData(result);
  }

  useEffect(() => {
    const el = dialog.current;
    const trigger = document.activeElement as HTMLElement;
    const old = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    el.showModal();
    el.querySelector('h2').focus();
    return () => {
      el.close();
      document.body.style.overflow = old;
      trigger?.focus();
    };
  }, []);

  useEffect(() => {
    if (!dirty && !action) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty, action]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setError('');
    api.getRubric(assignmentId, signal).then(result => {
      if (!signal.aborted) install(result);
    }).catch(e => {
      if (!signal.aborted && !(e instanceof UnauthorizedError)) setError('读取失败，' + e.message);
    });
    api.dataGetAssignmentPayload(assignmentId, signal).then(result => {
      if (!signal.aborted) setPrompts(result.payload.题目 ?? {});
    }).catch(() => { /* The rubric remains usable without reference text. */ });
    return () => controller.abort();
  }, [assignmentId, revision]);

  useEffect(() => {
    if (!highlight) return;
    const timer = window.setTimeout(() => setHighlight(''), 1000);
    return () => window.clearTimeout(timer);
  }, [highlight]);

  function jump(key: string, invalid = false) {
    setHighlight(key);
    requestAnimationFrame(() => {
      const card = document.getElementById('question-' + key);
      if (!card) return;
      const target = invalid && (card.querySelector<HTMLElement>('[aria-invalid="true"]') || card.querySelector<HTMLElement>('input[type="number"]'));
      (target || card).focus({ preventScroll: true });
      (target || card).scrollIntoView({ block: target ? 'center' : 'start' });
    });
  }

  function change(next: RubricResponse) {
    setServerErrors({});
    setError('');
    setConfirming(false);
    setData(next);
  }

  function editNote(key: string, value: string) {
    change({ ...data, question_notes: { ...data.question_notes, [key]: value } });
  }

  function editQuestion(key: string, q: QuestionRubric) {
    const changedMode = questions[key].grading_mode !== q.grading_mode;
    change({ ...data, rubric: { questions: { ...questions, [key]: q } },
      common_patterns: data.common_patterns.map(p => {
        if (!changedMode || p.qid !== key || !isExemption(p)) return p;
        return { ...p, decision: q.grading_mode === 'standard' ? 'rejected' : 'accepted' };
      }),
    });
  }

  const discard = () => !dirty || window.confirm('放弃未保存的修改？');
  function close() {
    if (generating) {
      if (window.confirm('关闭后生成请求仍会继续，完成后请重新打开查看结果。')) onClose();
    } else if (!action && discard()) onClose();
  }

  async function submit(kind: Action, reuse_from?: string) {
    if (action) return;
    if (kind === 'reuse' && (dirty || !empty) && !window.confirm('复用会覆盖当前草稿的评分项与补充说明，继续？')) return;
    if (kind === 'regenerate' && !window.confirm('重新生成会按补充说明和已采纳的共性重写评分项，当前手动修改将被覆盖。')) return;
    if (kind === 'unlock' && !window.confirm('解锁后需要重新锁定才能批改，已完成的批改不受影响。')) return;
    if (kind === 'lock' && risks.length && !confirming) {
      setConfirming(true);
      return;
    }
    setConfirming(false);
    setError('');
    setAction(kind);
    const generates = kind === 'generate' || kind === 'regenerate';
    if (generates) onGenerating?.(true);
    let stage = kind;
    try {
      let current = saved;
      if (kind === 'generate' || kind === 'reuse') {
        install(await api.prepareRubric(assignmentId, {
          expected_updated_at: saved.updated_at,
          ...(reuse_from ? { reuse_from } : { teacher_note: data.teacher_note, question_notes: data.question_notes }),
        }));
        setNotesChanged(false);
        return;
      }
      if (kind === 'unlock') {
        install(await api.transitionRubric(assignmentId, 'unlock', saved.updated_at));
        setTaskFailed(false);
        return;
      }
      if (dirty || kind === 'regenerate') {
        stage = kind === 'regenerate' ? kind : 'save';
        current = await api.updateRubric(assignmentId, updateBody(data, saved, kind === 'regenerate'));
        install(current);
        setNotesChanged(kind !== 'regenerate' && noteWarning);
      }
      if (kind === 'save' || kind === 'regenerate') return;
      if (current.status !== 'locked') {
        stage = 'lock';
        current = await api.transitionRubric(assignmentId, 'lock', current.updated_at);
        install(current);
      }
      stage = 'task';
      await api.createTask('grade', assignmentId, { rubric_id: current.id });
      onCreated();
    } catch (e) {
      if (e instanceof UnauthorizedError) return;
      if (e instanceof RubricValidationError) setServerErrors(e.questions);
      setTaskFailed(stage === 'task');
      const labels: Record<Action, string> = {
        save: '保存失败，修改已保留', generate: '生成失败，请重试', reuse: '复用失败', regenerate: '重新生成失败',
        lock: '锁定失败', unlock: '解锁失败', task: '标准已锁定，但批改任务创建失败',
      };
      setError(labels[stage] + '。' + (navigator.onLine ? e.message : '当前离线，请联网后重试'));
    } finally {
      if (generates) onGenerating?.(false);
      setAction(undefined);
    }
  }

  const noteWarning = notesChanged || data?.teacher_note !== saved?.teacher_note ||
    JSON.stringify(data?.question_notes) !== JSON.stringify(saved?.question_notes);
  const notes = data?.question_notes ?? {};
  const title = [data?.title, className].filter(Boolean).join(' · ');
  const teacher = <section className="space-y-2">
    <label htmlFor="teacher-note" className="font-semibold">教师补充说明
      <span className="ml-2 rounded-full border border-blue-200 bg-blue-50 text-primary text-[11px] px-2 py-0.5">最高优先级</span>
    </label>
    <p className="text-xs leading-5 text-slate-600">课上口头要求写在这里。补充说明优先于原题干与参考答案，每次批改请求都会带上。</p>
    <textarea id="teacher-note" maxLength={2000} disabled={locked} className="gb-input min-h-24 w-full rounded p-3"
      value={data?.teacher_note ?? ''} onChange={e => change({ ...data, teacher_note: e.target.value })}
      placeholder="例：第 3 题课上说过不用做；第 5 题接受截图作答。" />
    <div className="text-xs text-right text-slate-500">{data?.teacher_note?.length || 0} / 2000</div>
    {!empty && keys.filter(k => notes[k]).map(k => <button key={k} className="text-xs text-primary mr-2" onClick={() => jump(k)}>已补充 {k} ↗</button>)}
  </section>;

  return createPortal(
    <dialog ref={dialog} role="dialog" onKeyDown={event => {
      if (event.key !== 'Tab') return;
      const focusable = Array.from<HTMLElement>(dialog.current.querySelectorAll(
        'button:enabled, input:enabled:not([type=radio]), input:enabled:checked, textarea:enabled, select:enabled, summary, a[href]'
      )).filter(el => el.getClientRects().length);
      const first = focusable[0];
      const last = focusable.at(-1);
      if (!first || (event.shiftKey ? event.target === first || event.target === dialog.current.querySelector('h2') : event.target === last)) {
        event.preventDefault();
        (event.shiftKey ? last : first)?.focus();
      }
    }} aria-modal="true" aria-labelledby="rubric-title"
      onCancel={e => { e.preventDefault(); close(); }}
      className="m-auto p-0 w-full max-w-none max-h-none h-[100dvh] md:w-[calc(100%-2rem)] md:h-[min(92vh,960px)] md:max-w-[1280px] md:rounded-lg shadow-2xl text-slate-900 backdrop:bg-slate-950/40">
      <div className="flex flex-col h-full overflow-hidden text-sm tabular-nums [overflow-wrap:anywhere] max-md:[&_button]:min-h-11">
        <header className="border-b px-4 md:px-5 py-3 flex gap-2 items-start justify-between">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap gap-2 items-center">
              <h2 id="rubric-title" tabIndex={-1} className="font-semibold text-base outline-none">批改标准确认</h2>
              {data && <RubricStatusBadge status={generating ? 'generating' : data.status} />}
              {total > 1 && <span className="text-xs">第 {position} / {total} 份</span>}
            </div>
            <p className="truncate text-slate-600" title={title}>{title}</p>
          </div>
          <Button variant="ghost" disabled={!!action && !generating} aria-label="关闭" onClick={close}>✕</Button>
        </header>
        {!data && !error && <div role="status" className="m-auto flex items-center gap-2">
          <span className="h-4 w-4 rounded-full border-2 border-primary border-t-transparent animate-spin" />正在读取批改标准…
        </div>}
        {data && <>
          <div className="flex flex-wrap gap-x-4 gap-y-1 border-b bg-slate-50 px-4 md:px-5 py-2 text-xs text-slate-600">
            <strong className="text-primary">{locked ? '步骤 2/2 · 开始批改' : '步骤 1/2 · 确认标准'}</strong>
            <span>全班 {data.precheck.student_count} 人</span>
            <span>{keys.length} 题{!empty && ` · 满分 ${max}`}</span>
            {!empty && <span>AI 共性 {data.common_patterns.length} 条</span>}
            {!!risks.length && <span className="text-rose-700">高风险 {risks.length} 条</span>}
          </div>
          <fieldset disabled={!!action} className={`flex-1 min-h-0 min-w-0 overflow-y-auto disabled:opacity-60 ${empty ? '' : 'xl:overflow-hidden'}`}>
            <div className={empty ? 'max-w-2xl mx-auto' : 'grid grid-cols-1 xl:h-full xl:grid-cols-[380px_minmax(0,1fr)]'}>
              <aside className="min-w-0 space-y-6 bg-slate-50/60 xl:border-r p-4 md:p-5 xl:overflow-y-auto">
                <ReuseBanner data={data} onReuse={id => submit('reuse', id)} busy={action === 'reuse'} />
                {empty && <div><h3 className="font-semibold">还没有批改标准</h3>
                  <p className="mt-1 text-slate-600">已完成全班预扫，未消耗模型用量。补充要求后，由 AI 生成共性发现与逐题草案。</p></div>}
                {teacher}
                {empty ? keys.map(key => <div key={key}>
                  <strong>{key}</strong> <QuestionNote qid={key} value={notes[key] || ''} onChange={v => editNote(key, v)} />
                </div>) : <Patterns data={data} saved={saved} prompts={prompts} onChange={change} jump={jump} />}
              </aside>
              {!empty && <section className="min-w-0 px-4 md:px-5 pb-5 xl:overflow-y-auto">
                <nav aria-label="逐题标准" className="sticky z-10 top-0 bg-white/95 backdrop-blur-sm py-3 flex gap-2 overflow-x-auto">
                  {keys.map(key => {
                    const bad = !!Object.keys(checks[key].errors).length;
                    const skipped = questions[key].grading_mode !== 'standard';
                    return <button key={key} onClick={() => jump(key)} className={`shrink-0 rounded-full border px-2.5 py-1 text-xs focus-ring ${bad ? 'border-rose-300 bg-rose-50 text-rose-800' : skipped ? 'bg-slate-100 text-slate-600' : 'text-emerald-700'}`}>
                      {bad ? '● ' : skipped ? '' : '✓ '}{key}{skipped && ' · 免做'}{notes[key] && <span className="text-primary"> ●</span>}
                    </button>;
                  })}
                </nav>
                <div className="space-y-4">
                  {keys.map(key => <QuestionRubricCard key={key} qid={key} question={questions[key]} stats={data.precheck.questions[key]}
                    prompt={prompts[key]} note={notes[key] || ''} {...checks[key]} compact={keys.length >= 20} locked={locked}
                    highlighted={key === highlight} onChange={q => editQuestion(key, q)} onNote={v => editNote(key, v)} />)}
                  {!keys.length && <p>没有需要人工确认的主观题。</p>}
                </div>
              </section>}
            </div>
          </fieldset>
        </>}
        {error && <div role="alert" className="bg-rose-50 text-rose-800 px-4 py-2 text-xs max-h-[20vh] overflow-y-auto">
          {error} <Button size="xs" variant="secondary" disabled={!!action} onClick={() => {
            if (discard()) {
              install();
              setTaskFailed(false);
              setNotesChanged(false);
              setPrompts({});
              setRevision(n => n + 1);
            }
          }}>{data ? '重新读取' : '重试'}</Button>
        </div>}
        {data && <footer className="border-t px-4 md:px-5 py-3 flex flex-col md:flex-row md:items-center gap-3">
          {confirming ? <>
            <p className="text-amber-900 flex-1" role="alert">仍有 {risks.length} 条疑似口头约定未处理。请核对评分方式，默认按原题评分，异常空白将在报告中预警。</p>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setConfirming(false)}>返回处理</Button>
              <Button onClick={() => submit('lock')}>确认锁定</Button>
            </div>
          </> : <>
            <div aria-live="polite" className="flex-1 text-xs space-y-1 min-w-0 max-h-[16vh] overflow-y-auto">
              {!empty && !locked && (issues.length ? <div className="text-rose-700" id="rubric-errors">
                {issues.length} 处需修正
                {issues.map(({ key, message }, i) => <button key={i} className="ml-2 underline" onClick={() => jump(key, true)}>{key} {message}</button>)}
              </div> : <p className="text-emerald-700">{keys.length} 题全部通过校验 · 满分合计 {max}</p>)}
              {!empty && !locked && noteWarning && <p className="text-amber-800">补充说明已修改，建议重新生成对齐</p>}
              {!!risks.length && !locked && <p className="text-amber-800">{risks.length} 条高风险共性未处理</p>}
              {locked && !!data.oral_rule_alert.length && <p className="text-amber-800">口头约定预警 · {data.oral_rule_alert.join('、')} 按原题评分</p>}
              <p className="text-slate-600">{dirty ? '有未保存修改' : saved.updated_at && '已保存 ' + new Date(saved.updated_at + 'Z').toLocaleTimeString()}</p>
            </div>
            {empty ? <Button isLoading={generating} disabled={!!action} onClick={() => submit('generate')}>
              {error.startsWith('生成失败') ? '重试生成标准草案' : '生成标准草案'}
            </Button> : <div className="grid grid-cols-2 md:flex gap-2">
              {locked ? <Button variant="secondary" disabled={!!action} isLoading={action === 'unlock'} onClick={() => submit('unlock')}>解锁修改</Button> : <>
                <Button variant="secondary" disabled={!!action || !dirty || !!issues.length} isLoading={action === 'save'} onClick={() => submit('save')}>保存草稿</Button>
                <Button variant="secondary" disabled={!!action} isLoading={generating} onClick={() => submit('regenerate')}>重新生成对齐</Button>
              </>}
              <Button className="max-md:col-span-2 max-md:order-first" disabled={!!action || (!locked && !!issues.length)}
                aria-describedby={!locked && issues.length ? 'rubric-errors' : undefined}
                isLoading={action === 'lock' || action === 'task'} onClick={() => submit(locked ? 'task' : 'lock')}>
                {taskFailed ? '重试创建任务' : locked ? '按此标准开始批改' : position < total ? `锁定并批改，下一份（${position + 1}/${total}）` : '锁定并开始批改'}
              </Button>
            </div>}
          </>}
        </footer>}
      </div>
    </dialog>, document.body,
  );
}
