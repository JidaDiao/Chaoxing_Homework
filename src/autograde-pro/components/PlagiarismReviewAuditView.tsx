import React, { useEffect, useMemo, useState } from 'react';
import {
  AssignmentPlagiarismComparison,
  PlagiarismGroup,
  PlagiarismReviewDetail,
  PlagiarismReviewListItem,
  PlagiarismStudentSubmission,
} from '../types';
import { mockApi } from '../services/mockApi';
import { Button } from './ui/Button';
import { formatLocalTime } from '../utils/time';

type GroupFilter = 'all' | 'selected' | 'hard';

type GroupEntry = {
  key: string;
  assignment: AssignmentPlagiarismComparison;
  group: PlagiarismGroup;
  selected: boolean;
};

const confidenceTone: Record<string, string> = {
  hard: 'bg-rose-50 text-rose-700 border-rose-200',
  strong: 'bg-amber-50 text-amber-700 border-amber-200',
  weak: 'bg-slate-50 text-slate-600 border-slate-200',
};

const statusLabel: Record<string, string> = {
  draft: '草稿',
  submitted: '已提交',
  uploaded: '已上传',
  skipped: '已跳过',
};

const normalizeText = (value: string) =>
  value.replace(/\s+/g, '').replace(/[""]/g, "'").toLowerCase();

const imageId = (url: string) => {
  const match = url.match(/\/origin\/([^/?]+)/);
  return (match?.[1] || url).replace(/\.(png|jpg|jpeg|webp)$/i, '');
};

const collectText = (student?: PlagiarismStudentSubmission | null) =>
  student?.answers.flatMap(answer => answer.text || []).join('\n') || '';

const collectImages = (student?: PlagiarismStudentSubmission | null) =>
  student?.answers.flatMap(answer => answer.images || []) || [];

const textOverlap = (left: string, right: string) => {
  const a = normalizeText(left);
  const b = normalizeText(right);
  if (!a || !b) return 0;
  if (a === b) return 100;
  const grams = (value: string) => {
    const size = Math.min(3, value.length);
    const set = new Set<string>();
    for (let index = 0; index <= value.length - size; index += 1) {
      set.add(value.slice(index, index + size));
    }
    return set;
  };
  const leftSet = grams(a);
  const rightSet = grams(b);
  let shared = 0;
  leftSet.forEach(item => {
    if (rightSet.has(item)) shared += 1;
  });
  return Math.round((shared / Math.max(1, leftSet.size + rightSet.size - shared)) * 100);
};

export const PlagiarismReviewAuditView: React.FC = () => {
  const [reviews, setReviews] = useState<PlagiarismReviewListItem[]>([]);
  const [activeReviewId, setActiveReviewId] = useState<string>('');
  const [detail, setDetail] = useState<PlagiarismReviewDetail | null>(null);
  const [activeGroupKey, setActiveGroupKey] = useState<string>('');
  const [leftStudent, setLeftStudent] = useState('');
  const [rightStudent, setRightStudent] = useState('');
  const [query, setQuery] = useState('');
  const [groupFilter, setGroupFilter] = useState<GroupFilter>('all');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedGroupKeys = useMemo(
    () => new Set(detail?.saved_decision?.selected_group_keys || []),
    [detail]
  );

  const groupEntries = useMemo<GroupEntry[]>(() => {
    if (!detail) return [];
    return detail.assignments.flatMap((assignment) =>
      assignment.groups.map((group) => {
        const key = `${assignment.assignment_id}:${group.group_id}`;
        return {
          key,
          assignment,
          group,
          selected: selectedGroupKeys.has(key),
        };
      })
    );
  }, [detail, selectedGroupKeys]);

  const filteredGroups = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase();
    return groupEntries.filter((entry) => {
      if (groupFilter === 'selected' && !entry.selected) return false;
      if (groupFilter === 'hard' && entry.group.confidence !== 'hard') return false;
      if (!normalizedQuery) return true;
      const haystack = [
        entry.assignment.assignment_title,
        entry.assignment.assignment_id,
        entry.group.group_id,
        ...entry.group.students,
      ].join(' ').toLowerCase();
      return haystack.includes(normalizedQuery);
    });
  }, [groupEntries, groupFilter, query]);

  const activeEntry = useMemo(
    () => groupEntries.find(entry => entry.key === activeGroupKey) || filteredGroups[0] || groupEntries[0] || null,
    [activeGroupKey, filteredGroups, groupEntries]
  );

  const studentMap = useMemo(() => {
    const map = new Map<string, PlagiarismStudentSubmission>();
    activeEntry?.assignment.students.forEach(student => map.set(student.name, student));
    return map;
  }, [activeEntry]);

  const left = studentMap.get(leftStudent) || null;
  const right = studentMap.get(rightStudent) || null;
  const questionIds = useMemo(() => {
    const ids = new Set<string>();
    left?.answers.forEach(answer => ids.add(answer.question_id));
    right?.answers.forEach(answer => ids.add(answer.question_id));
    return Array.from(ids).sort();
  }, [left, right]);

  const pairTextOverlap = textOverlap(collectText(left), collectText(right));
  const commonImages = useMemo(() => {
    const rightIds = new Set(collectImages(right).map(imageId));
    return collectImages(left).map(imageId).filter(id => rightIds.has(id));
  }, [left, right]);

  const loadReviews = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await mockApi.listPlagiarismReviews();
      setReviews(data);
      if (!activeReviewId && data[0]) {
        setActiveReviewId(data[0].id);
      }
    } catch (e: any) {
      setError(e.message || '复核记录加载失败');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadReviews().catch(console.error);
  }, []);

  useEffect(() => {
    if (!activeReviewId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setIsLoading(true);
    setError(null);
    mockApi.getPlagiarismReviewDetail(activeReviewId)
      .then((data) => {
        if (cancelled) return;
        setDetail(data);
      })
      .catch((e: any) => {
        if (!cancelled) setError(e.message || '复核详情加载失败');
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeReviewId]);

  useEffect(() => {
    if (groupEntries.length === 0) {
      setActiveGroupKey('');
      return;
    }
    const preferred = groupEntries.find(entry => entry.selected)?.key || groupEntries[0].key;
    if (!groupEntries.find(entry => entry.key === activeGroupKey)) {
      setActiveGroupKey(preferred);
    }
  }, [groupEntries, activeGroupKey]);

  useEffect(() => {
    const students = activeEntry?.group.students || [];
    if (!students.length) {
      setLeftStudent('');
      setRightStudent('');
      return;
    }
    if (!students.includes(leftStudent)) {
      setLeftStudent(students[0]);
    }
    if (!students.includes(rightStudent)) {
      setRightStudent(students[1] || students[0]);
    }
  }, [activeEntry, leftStudent, rightStudent]);

  return (
    <div className="max-w-[1600px] mx-auto h-full min-h-0 flex flex-col gap-4">
      <div className="gb-card p-5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <div className="text-xs text-slate-500 font-semibold">申诉复核</div>
          <h1 className="text-xl font-bold text-slate-900 mt-1">抄袭组证据比对</h1>
          <p className="text-sm text-slate-500 mt-1">查看已保存复核记录，按组核对原始答案、截图和处罚选择。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" onClick={() => loadReviews()} isLoading={isLoading}>
            刷新记录
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 flex-1 min-h-0">
        <section className="xl:col-span-3 gb-card flex flex-col min-h-[260px] overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 bg-slate-50">
            <div className="text-sm font-semibold text-slate-900">历史复核</div>
            <div className="text-xs text-slate-500 mt-1">{reviews.length} 条记录</div>
          </div>
          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {reviews.length === 0 ? (
              <div className="text-sm text-slate-500 text-center py-10">暂无抄袭复核记录</div>
            ) : reviews.map((review) => (
              <button
                key={review.id}
                onClick={() => setActiveReviewId(review.id)}
                className={`w-full text-left rounded-md border p-3 transition-colors ${
                  activeReviewId === review.id
                    ? 'border-blue-300 bg-blue-50 text-blue-900'
                    : 'border-slate-200 bg-white hover:bg-slate-50 text-slate-700'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold truncate">{statusLabel[review.status] || review.status}</span>
                  <span className="text-[10px] text-slate-500">{review.image_similarity ? '含图片相似' : '文本/原图'}</span>
                </div>
                <div className="mt-2 max-h-10 overflow-hidden text-sm font-medium text-slate-900">
                  {review.assignment_titles.slice(0, 2).join('、') || review.assignment_ids.join('、')}
                </div>
                <div className="mt-2 grid grid-cols-3 gap-2 text-[11px] text-slate-500">
                  <span>{review.assignment_count} 作业</span>
                  <span>{review.group_count} 组</span>
                  <span>{review.flagged_student_count} 人</span>
                </div>
                <div className="mt-2 text-[10px] text-slate-500">{formatLocalTime(review.updated_at || review.created_at)}</div>
              </button>
            ))}
          </div>
        </section>

        <section className="xl:col-span-9 flex flex-col gap-4 min-h-0">
          {!detail ? (
            <div className="gb-card flex-1 flex items-center justify-center text-sm text-slate-500 min-h-[420px]">
              {isLoading ? '正在加载复核详情...' : '请选择一条复核记录'}
            </div>
          ) : (
            <>
              <div className="gb-card p-4 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-slate-900">复核 {detail.review_id}</span>
                    <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] text-slate-600">
                      {statusLabel[detail.status] || detail.status}
                    </span>
                    {detail.image_similarity && (
                      <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] text-amber-700">图片相似度已启用</span>
                    )}
                  </div>
                  <div className="mt-1 text-xs text-slate-500">
                    更新时间 {formatLocalTime(detail.updated_at || detail.created_at)}
                    {detail.upload_task_id ? ` · 上传任务 ${detail.upload_task_id}` : ''}
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 text-xs">
                  <StatPill label="作业" value={detail.assignments.length} />
                  <StatPill label="抄袭组" value={groupEntries.length} />
                  <StatPill label="已勾选惩罚" value={selectedGroupKeys.size} />
                </div>
              </div>

              <div className="grid grid-cols-1 2xl:grid-cols-12 gap-4 flex-1 min-h-0">
                <div className="2xl:col-span-4 gb-card flex flex-col min-h-[360px] overflow-hidden">
                  <div className="p-3 border-b border-slate-200 bg-slate-50 space-y-3">
                    <input
                      className="w-full dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
                      placeholder="搜索作业 / 学生 / 组 ID"
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                    />
                    <select
                      className="w-full dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
                      value={groupFilter}
                      onChange={(event) => setGroupFilter(event.target.value as GroupFilter)}
                    >
                      <option value="all">全部抄袭组</option>
                      <option value="selected">只看已处罚组</option>
                      <option value="hard">只看硬证据组</option>
                    </select>
                  </div>
                  <div className="flex-1 overflow-y-auto p-3 space-y-2">
                    {filteredGroups.length === 0 ? (
                      <div className="text-sm text-slate-500 text-center py-10">没有匹配的抄袭组</div>
                    ) : filteredGroups.map((entry) => (
                      <button
                        key={entry.key}
                        onClick={() => setActiveGroupKey(entry.key)}
                        className={`w-full rounded-md border p-3 text-left transition-colors ${
                          activeEntry?.key === entry.key
                            ? 'border-blue-300 bg-blue-50'
                            : 'border-slate-200 bg-white hover:bg-slate-50'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className={`rounded-full border px-2 py-0.5 text-[11px] ${confidenceTone[entry.group.confidence] || confidenceTone.weak}`}>
                            {entry.group.confidence}
                          </span>
                          {entry.selected && <span className="text-[11px] text-rose-700">已处罚</span>}
                        </div>
                        <div className="mt-2 text-sm font-semibold text-slate-900 truncate">
                          {entry.assignment.assignment_title}
                        </div>
                        <div className="mt-1 text-xs text-slate-500">
                          {entry.group.student_count} 人 · 风险 {entry.group.risk_score}
                        </div>
                        <div className="mt-2 flex flex-wrap gap-1">
                          {entry.group.students.slice(0, 5).map(name => (
                            <span key={name} className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">{name}</span>
                          ))}
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="2xl:col-span-8 gb-card flex flex-col min-h-[520px] overflow-hidden">
                  {activeEntry ? (
                    <>
                      <div className="p-4 border-b border-slate-200 bg-white space-y-3">
                        <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-3">
                          <div>
                            <h2 className="text-base font-semibold text-slate-900">{activeEntry.assignment.assignment_title}</h2>
                            <div className="text-xs text-slate-500 mt-1">
                              {activeEntry.assignment.assignment_id} · {activeEntry.group.group_id}
                            </div>
                          </div>
                          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                            <StatPill label="组人数" value={activeEntry.group.student_count} />
                            <StatPill label="风险" value={activeEntry.group.risk_score} />
                            <StatPill label="文本重合" value={`${pairTextOverlap}%`} />
                            <StatPill label="共同截图" value={commonImages.length} />
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          {activeEntry.group.evidence.map((item, index) => (
                            <span key={`${item.type}-${index}`} className={`rounded-md border px-2 py-1 text-[11px] ${confidenceTone[item.confidence] || confidenceTone.weak}`}>
                              {item.label}：{item.detail}
                            </span>
                          ))}
                        </div>
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                          <StudentSelect label="申诉学生" value={leftStudent} students={activeEntry.group.students} onChange={setLeftStudent} />
                          <StudentSelect label="对比学生" value={rightStudent} students={activeEntry.group.students} onChange={setRightStudent} />
                        </div>
                      </div>

                      <div className="flex-1 overflow-y-auto p-4 space-y-4 bg-slate-50">
                        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                          <StudentSummary student={left} />
                          <StudentSummary student={right} />
                        </div>
                        {questionIds.length === 0 ? (
                          <div className="rounded-md border border-slate-200 bg-white p-6 text-center text-sm text-slate-500">没有可展示的原始答案</div>
                        ) : questionIds.map(questionId => (
                          <React.Fragment key={questionId}>
                            <QuestionComparison questionId={questionId} left={left} right={right} />
                          </React.Fragment>
                        ))}
                      </div>
                    </>
                  ) : (
                    <div className="flex-1 flex items-center justify-center text-sm text-slate-500">请选择一个抄袭组</div>
                  )}
                </div>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
};

const StatPill = ({ label, value }: { label: string; value: React.ReactNode }) => (
  <div className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5">
    <div className="text-[10px] text-slate-500">{label}</div>
    <div className="text-sm font-semibold text-slate-900">{value}</div>
  </div>
);

const StudentSelect = ({
  label,
  value,
  students,
  onChange,
}: {
  label: string;
  value: string;
  students: string[];
  onChange: (value: string) => void;
}) => (
  <label className="block">
    <span className="text-xs text-slate-500 font-semibold">{label}</span>
    <select
      className="mt-1 w-full dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      {students.map(name => <option key={name} value={name}>{name}</option>)}
    </select>
  </label>
);

const StudentSummary = ({ student }: { student: PlagiarismStudentSubmission | null }) => (
  <div className="rounded-md border border-slate-200 bg-white p-3">
    <div className="flex items-center justify-between gap-2">
      <div className="font-semibold text-slate-900 truncate">{student?.name || '未选择'}</div>
      <div className="text-sm font-mono text-slate-700">{student?.current_score ?? '--'} 分</div>
    </div>
    <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-500">
      <span>{student?.answers.length || 0} 题</span>
      <span>{student?.image_count || 0} 图</span>
      <span>{student?.empty_answer_count || 0} 空题</span>
    </div>
    {student?.hard_flags?.length ? (
      <div className="mt-2 flex flex-wrap gap-1">
        {student.hard_flags.map(flag => (
          <span key={flag} className="rounded bg-amber-50 px-1.5 py-0.5 text-[11px] text-amber-700">{flag}</span>
        ))}
      </div>
    ) : null}
  </div>
);

const QuestionComparison = ({
  questionId,
  left,
  right,
}: {
  questionId: string;
  left: PlagiarismStudentSubmission | null;
  right: PlagiarismStudentSubmission | null;
}) => {
  const leftAnswer = left?.answers.find(answer => answer.question_id === questionId);
  const rightAnswer = right?.answers.find(answer => answer.question_id === questionId);
  const overlap = textOverlap((leftAnswer?.text || []).join('\n'), (rightAnswer?.text || []).join('\n'));
  const leftImages = leftAnswer?.images || [];
  const rightImages = rightAnswer?.images || [];
  const common = new Set(rightImages.map(imageId));

  return (
    <div className="rounded-md border border-slate-200 bg-white overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-200 bg-white flex items-center justify-between gap-3">
        <div className="font-semibold text-slate-900">{questionId}</div>
        <div className="text-xs text-slate-500">文本重合度 {overlap}%</div>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-slate-200">
        <AnswerPanel answer={leftAnswer} commonImageIds={common} />
        <AnswerPanel answer={rightAnswer} commonImageIds={new Set(leftImages.map(imageId))} />
      </div>
    </div>
  );
};

const AnswerPanel = ({
  answer,
  commonImageIds,
}: {
  answer?: { text: string[]; images: string[] };
  commonImageIds: Set<string>;
}) => (
  <div className="p-4 space-y-3 min-w-0">
    <pre className="min-h-[160px] max-h-[360px] overflow-auto rounded-md bg-slate-950 p-3 text-xs leading-relaxed text-slate-100 whitespace-pre-wrap break-words">
      {(answer?.text || []).join('\n') || '无文本答案'}
    </pre>
    <div>
      <div className="mb-2 text-xs font-semibold text-slate-500">截图</div>
      {answer?.images?.length ? (
        <div className="grid grid-cols-2 gap-2">
          {answer.images.map(url => (
            <ReviewImage key={url} url={url} shared={commonImageIds.has(imageId(url))} />
          ))}
        </div>
      ) : (
        <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-4 text-center text-xs text-slate-500">
          无截图
        </div>
      )}
    </div>
  </div>
);

const ReviewImage: React.FC<{ url: string; shared: boolean }> = ({ url, shared }) => {
  const [src, setSrc] = useState('');
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl = '';
    mockApi.getPlagiarismImage(url, controller.signal).then(blob => {
      if (controller.signal.aborted) return;
      // Only open raster images under the application's origin.
      if (!/^image\/(png|jpe?g|gif|webp|bmp|avif|apng)$/i.test(blob.type)) {
        setFailed(true);
        return;
      }
      objectUrl = URL.createObjectURL(blob);
      setSrc(objectUrl);
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);

  if (failed || !src) {
    return <span className="text-xs text-slate-600">{failed ? '截图加载失败' : '截图加载中…'}</span>;
  }
  const id = imageId(url);
  return (
    <a
      href={src}
      target="_blank"
      rel="noreferrer"
      className={`block overflow-hidden rounded-md border bg-slate-50 ${shared ? 'border-rose-300' : 'border-slate-200'}`}
      title={id}
    >
      <img src={src} alt="学生提交截图" onError={() => setFailed(true)} className="h-36 w-full object-contain bg-white" />
      <div className={`truncate px-2 py-1 text-[10px] ${shared ? 'text-rose-700 bg-rose-50' : 'text-slate-500 bg-slate-50'}`}>
        {shared ? '共同截图 · ' : ''}{id}
      </div>
    </a>
  );
};
