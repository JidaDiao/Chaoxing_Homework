import React, { useEffect, useId, useState } from 'react';
import type { GradingMode, QuestionRubric, QuestionStats } from '../types';
import { api } from '../services/api';
import { percent, validateQuestion } from '../utils/rubric';
import { Button } from './ui/Button';

const input = 'gb-input rounded px-2 py-2 min-w-0 w-full max-md:min-h-11 aria-invalid:!border-rose-500';
const modes: Record<GradingMode, string> = {
  standard: '正常评分', skipped_full_credit: '免做 · 满分', skipped_redistribute: '免做 · 重分配',
};

export interface Prompt {
  题干?: { text?: string[] | string };
  正确答案?: string;
  correct_images?: string[];
  question_type?: string;
}

const ReferenceImage: React.FC<{ url: string }> = ({ url }) => {
  const [src, setSrc] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    let objectUrl: string;
    api.getPlagiarismImage(url, controller.signal).then(blob => {
      if (!controller.signal.aborted) {
        if (!/^image\/(png|jpe?g|gif|webp|bmp|avif|apng)$/i.test(blob.type)) {
          setSrc('error');
          return;
        }
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      }
    }).catch(() => { if (!controller.signal.aborted) setSrc('error'); });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);
  if (!src || src === 'error') return <span>{src ? '参考图加载失败' : '加载参考图…'}</span>;
  return <a href={src} target="_blank" rel="noreferrer"><img src={src} alt="参考答案，点击放大" className="max-h-28" /></a>;
}

function QuestionContext({ prompt, stats }: { prompt?: Prompt; stats: QuestionStats }) {
  const [expanded, setExpanded] = useState(false);
  const text = prompt?.题干?.text;
  const stem = Array.isArray(text) ? text.join('\n') : text;
  return <>
    {prompt && <div>
      <p className={expanded ? 'whitespace-pre-wrap' : 'line-clamp-2'}>{stem}</p>
      <button className="text-xs text-primary max-md:min-h-11 focus-ring" aria-expanded={expanded}
        onClick={() => setExpanded(!expanded)}>{expanded ? '收起' : '展开题干与参考答案'}</button>
      {expanded && <div className="bg-slate-50 p-3 rounded font-mono text-xs whitespace-pre-wrap">
        {prompt.正确答案 || '暂无文字参考答案'}
        <div className="flex flex-wrap gap-2">{prompt.correct_images?.map((url, i) => <ReferenceImage key={i} url={url} />)}</div>
      </div>}
    </div>}
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
      <span className={stats.abnormal_blank ? 'text-amber-800' : ''}>空白率 {percent(stats.blank_rate)}{stats.abnormal_blank && ' · 异常'}</span>
      <span className={stats.format_deviation ? 'text-amber-800' : ''}>仅交截图 {percent(stats.image_only_rate)}{stats.format_deviation && ' · 偏高'}</span>
      {!!stats.conflicts.length && <span className="text-amber-800">题干参考冲突 · {stats.conflicts.join('、')}</span>}
      {!!stats.frequent_answers.length && <details className="min-w-0">
        <summary className="cursor-pointer">高频答案 {stats.frequent_answers.length} 组</summary>
        {stats.frequent_answers.map((a, i) => <p key={i} className="font-mono whitespace-pre-wrap">{a.count} 人 · {a.text}</p>)}
      </details>}
    </div>
  </>;
}

export function QuestionNote({ qid, value, onChange }: { qid: string; value: string; onChange: (v: string) => void }) {
  const [open, setOpen] = useState(!!value);
  return open || value ? <label className="block rounded border border-blue-200 bg-blue-50 p-3 text-xs text-primary">
    {qid} 补充说明 · 优先于题干与参考答案
    <textarea className={input + ' mt-2 text-sm'} value={value} onChange={e => onChange(e.target.value)} />
  </label> : <Button variant="ghost" size="sm" onClick={() => setOpen(true)}>＋ 补充 / 纠偏本题</Button>;
}

function Field({ error, name, ...props }: React.InputHTMLAttributes<HTMLInputElement> & { error?: string }) {
  const id = useId();
  return <div className="min-w-0">
    <input aria-label={name} aria-describedby={error ? id : undefined} aria-invalid={!!error}
      className={input + (props.type === 'number' ? ' text-right' : '')} {...props} />
    {error && <p id={id} className="mt-1 text-xs text-rose-700">{error}</p>}
  </div>;
}

function Remove({ name, disabled, onClick }: { name: string; disabled?: boolean; onClick: () => void }) {
  return <button aria-label={'删除' + name} className="focus-ring rounded shrink-0 text-slate-600 hover:bg-rose-50 hover:text-rose-700 disabled:opacity-40 w-11 h-11 md:w-9 md:h-9"
    disabled={disabled} onClick={onClick}>✕</button>;
}

interface Props {
  qid: string;
  question: QuestionRubric;
  stats: QuestionStats;
  prompt?: Prompt;
  note: string;
  errors: Record<string, string>;
  sum: number;
  onChange: (q: QuestionRubric) => void;
  onNote: (note: string) => void;
  compact: boolean;
  locked: boolean;
  highlighted: boolean;
}

export const QuestionRubricCard: React.FC<Props> = ({ qid, question: q, stats, prompt, note, errors, sum, onChange, onNote, compact, locked, highlighted }: Props) => {
  const [collapsed, setCollapsed] = useState(compact);
  const [editing, setEditing] = useState<number>();
  const invalid = Object.keys(errors).length > 0;
  const standard = q.grading_mode === 'standard';
  const hiddenErrors = !standard && Object.keys(validateQuestion({ ...q, grading_mode: 'standard' }).errors).length > 0;
  useEffect(() => {
    if (highlighted || invalid) setCollapsed(false);
  }, [highlighted, invalid]);
  const folded = collapsed && !invalid && !note && !highlighted;
  const itemPatch = (i: number, patch: Partial<QuestionRubric['items'][number]>) =>
    onChange({ ...q, items: q.items.map((row, index) => i === index ? { ...row, ...patch } : row) });

  return <article id={'question-' + qid} tabIndex={-1}
    className={`scroll-mt-16 rounded-lg border p-4 space-y-3 outline-none motion-safe:transition-colors motion-safe:duration-700 ${invalid ? 'border-rose-300' : 'border-slate-200'} ${highlighted ? 'bg-blue-50' : 'bg-white'}`}>
    <header className="flex flex-wrap gap-2 justify-between items-center">
      <h3 className="font-semibold">{qid} <span className="text-xs font-normal text-slate-600">{prompt?.question_type} · 满分 {q.max_score}</span></h3>
      <span className={`text-xs rounded-full border px-2 py-1 ${errors.sum ? 'text-rose-700 bg-rose-50 border-rose-200' : 'text-emerald-700 bg-emerald-50 border-emerald-200'}`}>
        {standard ? errors.sum || `✓ ${sum} / ${q.max_score}` : modes[q.grading_mode]}
      </span>
    </header>
    {errors.server && <p className="text-rose-700 text-xs">{errors.server}</p>}
    {folded ? <Button variant="ghost" size="sm" onClick={() => setCollapsed(false)}>
      得分项 {q.items.length} 条 · 可接受变体 {q.accepted_variants.length} · 扣分规则 {q.deduction_rules.length}　展开编辑
    </Button> : <>
      <QuestionContext prompt={prompt} stats={stats} />
      <fieldset disabled={locked} className="space-y-3 min-w-0">
        <div role="radiogroup" aria-label={qid + '评分方式'} className="grid grid-cols-3 rounded border bg-slate-50 p-0.5 text-xs">
          {(Object.keys(modes) as GradingMode[]).map(mode =>
            <label key={mode} className={`relative flex items-center justify-center cursor-pointer rounded py-2 max-md:min-h-11 has-[:focus-visible]:ring-2 ${q.grading_mode === mode ? 'bg-white font-semibold shadow-sm' : 'text-slate-600'}`}>
              <input className="sr-only" type="radio" name={'mode-' + qid} checked={q.grading_mode === mode}
                onChange={() => onChange({ ...q, grading_mode: mode })} />{modes[mode]}
            </label>)}
        </div>
        {!standard ? <div className="text-xs bg-slate-50 rounded p-3 text-slate-600">
          {q.grading_mode === 'skipped_full_credit' ? '本题所有学生记满分，不调用模型。' : `本题不计分，${q.max_score} 分按其余题满分比例分配。`}
          {hiddenErrors ? '当前得分项未通过校验，保存时将保留上次有效的评分规则。' : '原得分项已保留。'}
        </div> : <>
          <h4 className="font-semibold">得分项</h4>
          <ol className="space-y-2">
            {q.items.map((item, i) => <li key={i} className="grid grid-cols-1 md:grid-cols-[1.25rem_minmax(0,1fr)_5rem_2.25rem] gap-2 items-start">
              <span className="hidden md:block pt-2 text-slate-500">{i + 1}</span>
              <Field name={`${qid} 得分项 ${i + 1}`} autoFocus={!item.description} value={item.description}
                error={errors['description' + i]} onChange={e => itemPatch(i, { description: e.target.value })} />
              <div className="flex gap-2 items-center justify-end md:contents">
                <span className="md:hidden text-xs">分值</span>
                <Field name={`${qid} 分值 ${i + 1}`} type="number" min="0" step="0.5"
                  value={Number.isFinite(item.points) ? item.points : ''} error={errors['points' + i]}
                  onChange={e => itemPatch(i, { points: e.target.valueAsNumber })} />
                <Remove name={'得分项 ' + (i + 1)} disabled={q.items.length === 1}
                  onClick={() => onChange({ ...q, items: q.items.filter((_, j) => i !== j) })} />
              </div>
            </li>)}
          </ol>
          <div className="flex items-center justify-between text-xs">
            <Button variant="ghost" size="xs" onClick={() => onChange({ ...q, items: [...q.items, { description: '', points: 0 }] })}>＋ 添加得分项</Button>
            <span className={errors.sum ? 'text-rose-700' : 'text-emerald-700'}>合计 {sum} / {q.max_score}</span>
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 border-t pt-3">
            {(['accepted_variants', 'deduction_rules'] as const).map(field => {
              const variant = field === 'accepted_variants';
              const title = variant ? '可接受变体' : '扣分规则';
              const rows = q[field];
              const remove = (i: number) => {
                setEditing(undefined);
                onChange({ ...q, [field]: rows.filter((_, j) => j !== i) });
              };
              return <section key={field} className="min-w-0">
                <h4 className="font-semibold mb-2">{title}</h4>
                <div className="flex flex-wrap gap-1 items-start">
                  {rows.map((value, i) => {
                    const error = errors[field + i];
                    const chip = variant && editing !== i && !error;
                    return <div key={i} className={`flex min-w-0 items-start ${chip ? 'rounded bg-slate-100 text-xs font-mono' : 'w-full [&>div]:flex-1'}`}>
                      {chip ? <button className="p-2 text-left" onClick={() => setEditing(i)}>{value}</button>
                        : <Field autoFocus={!value || variant} name={`${qid} ${title} ${i + 1}`} error={error} value={value}
                          onChange={e => onChange({ ...q, [field]: rows.map((t, j) => i === j ? e.target.value : t) })}
                          onKeyDown={e => {
                            if (!variant || e.nativeEvent.isComposing) return;
                            if (e.key === 'Enter') setEditing(undefined);
                            if (e.key === 'Escape') {
                              e.preventDefault();
                              e.stopPropagation();
                              if (!value) remove(i);
                              else setEditing(undefined);
                            }
                          }} />}
                      <Remove name={title + (i + 1)} onClick={() => remove(i)} />
                    </div>;
                  })}
                  <Button variant="ghost" size="xs" className="border border-dashed md:h-9" onClick={() => {
                    if (variant) setEditing(rows.length);
                    onChange({ ...q, [field]: [...rows, ''] });
                  }}>＋ 添加{title}</Button>
                </div>
              </section>;
            })}
          </div>
        </>}
        {(!locked || note) && <QuestionNote qid={qid} value={note} onChange={onNote} />}
      </fieldset>
    </>}
  </article>;
}
