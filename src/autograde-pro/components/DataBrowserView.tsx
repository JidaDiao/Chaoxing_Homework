import React, { useEffect, useMemo, useState } from 'react';
import { ChaoxingCourse, ChaoxingClass, ChaoxingAssignment, DataStudentSummary, DataStudentDetail } from '../types';
import { StorageGovernancePanel } from './StorageGovernancePanel';
import { api, UnauthorizedError } from '../services/api';
import { ManualReviewBadge, needsReview } from './ManualReviewBadge';
import { Button } from './ui/Button';
import { formatLocalTime } from '../utils/time';

const hasContent = (value: unknown) =>
  (Array.isArray(value) ? value : [value]).some(part => String(part ?? '').trim().length > 0);

// Legacy submissions may have flags or files only on individual answers.
const normalizeDetail = (detail: DataStudentDetail): DataStudentDetail => {
  const answers = Object.values(detail.answers || {});
  const attachments = detail.attachments?.length ? detail.attachments
    : answers.flatMap(answer => Array.isArray(answer?.attachments) ? answer.attachments : []);
  const attached = (answer: any) => answer?.has_attachment === true || answer?.attachments?.length > 0;
  const hasBody = (answer: any) => hasContent(answer?.text) || hasContent(answer?.images);
  const hasAnswerFiles = answers.some(attached);
  const hasAttachment = detail.has_attachment ?? (hasAnswerFiles || attachments.length > 0);
  let needsManualReview = detail.needs_manual_review;
  if (needsManualReview === undefined) {
    needsManualReview = answers.some(answer => answer?.needs_manual_review === undefined
      ? attached(answer) && !hasBody(answer)
      : answer.needs_manual_review === true);
    // Some older payloads store files only at the student level.
    if (!hasAnswerFiles && hasAttachment && !answers.some(hasBody)
        && answers.every(answer => answer?.needs_manual_review === undefined)) {
      needsManualReview = true;
    }
  }
  return { ...detail, attachments, has_attachment: hasAttachment, needs_manual_review: needsManualReview };
};

export const DataBrowserView: React.FC = () => {
  const [courses, setCourses] = useState<ChaoxingCourse[]>([]);
  const [classes, setClasses] = useState<ChaoxingClass[]>([]);
  const [assignments, setAssignments] = useState<ChaoxingAssignment[]>([]);
  const [students, setStudents] = useState<DataStudentSummary[]>([]);
  const [studentDetail, setStudentDetail] = useState<DataStudentDetail | null>(null);

  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');

  const runAction = async (action: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setActionError('');
    try {
      await action();
    } catch (e) {
      if (!(e instanceof UnauthorizedError)) setActionError(e instanceof Error ? e.message : '操作失败，请重试。');
    } finally {
      setBusy(false);
    }
  };
  const [detailError, setDetailError] = useState(false);
  const [detailRevision, setDetailRevision] = useState(0);

  const [activeCourseId, setActiveCourseId] = useState<string>('');
  const [activeClassId, setActiveClassId] = useState<string>('');
  const [activeAssignmentId, setActiveAssignmentId] = useState<string>('');
  const [activeStudentName, setActiveStudentName] = useState<string>('');

  const [courseDraft, setCourseDraft] = useState({ name: '', course_url: '' });
  const [classDraft, setClassDraft] = useState({ name: '' });
  const [assignmentDraft, setAssignmentDraft] = useState({
    title: '',
    status: 'ungraded',
    due_at: '',
    review_url: '',
    pending_count: '',
  });
  const [assignmentPayloadJson, setAssignmentPayloadJson] = useState('');
  const [assignmentPayloadLoaded, setAssignmentPayloadLoaded] = useState(false);
  const [studentDraftName, setStudentDraftName] = useState('');
  const [studentDraftJson, setStudentDraftJson] = useState('');

  const activeCourse = useMemo(
    () => courses.find((c) => c.id === activeCourseId),
    [courses, activeCourseId]
  );
  const activeClass = useMemo(
    () => classes.find((c) => c.id === activeClassId),
    [classes, activeClassId]
  );
  const activeAssignment = useMemo(
    () => assignments.find((a) => a.id === activeAssignmentId),
    [assignments, activeAssignmentId]
  );

  const loadCourses = async () => {
    const data = await api.dataGetCourses();
    setCourses(data);
  };

  const loadClasses = async (courseId: string) => {
    const data = await api.dataGetClasses(courseId);
    setClasses(data);
  };

  const loadAssignments = async (classId: string) => {
    const data = await api.dataGetAssignments(classId);
    setAssignments(data);
  };

  const loadStudents = async (assignmentId: string) => {
    const data = await api.dataGetStudents(assignmentId);
    setStudents(data);
  };

  const loadAssignmentPayload = async (assignmentId: string) => {
    const data = await api.dataGetAssignmentPayload(assignmentId);
    setAssignmentPayloadJson(JSON.stringify(data.payload, null, 2));
    setAssignmentPayloadLoaded(true);
  };

  useEffect(() => {
    loadCourses().catch(console.error);
  }, []);

  useEffect(() => {
    if (!activeCourseId) {
      setClasses([]);
      setActiveClassId('');
      return;
    }
    setActiveClassId('');
    setAssignments([]);
    setStudents([]);
    setActiveAssignmentId('');
    setActiveStudentName('');
    setStudentDetail(null);
    setClasses([]);
    let cancelled = false;
    api.dataGetClasses(activeCourseId).then(rows => {
      if (!cancelled) setClasses(rows);
    }).catch(console.error);
    return () => { cancelled = true; };
  }, [activeCourseId]);

  useEffect(() => {
    if (!activeClassId) {
      setAssignments([]);
      setActiveAssignmentId('');
      return;
    }
    setActiveAssignmentId('');
    setStudents([]);
    setActiveStudentName('');
    setStudentDetail(null);
    setAssignments([]);
    let cancelled = false;
    api.dataGetAssignments(activeClassId).then(rows => {
      if (!cancelled) setAssignments(rows);
    }).catch(console.error);
    return () => { cancelled = true; };
  }, [activeClassId]);

  useEffect(() => {
    if (!activeAssignmentId) {
      setStudents([]);
      setActiveStudentName('');
      setStudentDetail(null);
      return;
    }
    setActiveStudentName('');
    setStudentDetail(null);
    setStudents([]);
    let cancelled = false;
    api.dataGetStudents(activeAssignmentId).then(rows => {
      if (!cancelled) setStudents(rows);
    }).catch(console.error);
    setAssignmentPayloadLoaded(false);
    setAssignmentPayloadJson('');
    return () => { cancelled = true; };
  }, [activeAssignmentId]);

  const applyStudentDetail = (data: DataStudentDetail) => {
    const detail = normalizeDetail(data);
    setStudentDetail(detail);
    setStudentDraftName(detail.name);
    setStudentDraftJson(JSON.stringify(detail.answers, null, 2));
    setStudents(items => items.map(item => item.name === activeStudentName ? {
      ...item,
      name: detail.name,
      student_id: detail.student_id ?? item.student_id,
      answer_count: Object.keys(detail.answers || {}).length,
      has_attachment: detail.has_attachment,
      needs_manual_review: detail.needs_manual_review,
    } : item));
  };

  useEffect(() => {
    setStudentDetail(null);
    setDetailError(false);
    if (!activeAssignmentId || !activeStudentName) return;
    let cancelled = false;
    api.dataGetStudentDetail(activeAssignmentId, activeStudentName).then(data => {
      if (!cancelled) applyStudentDetail(data);
    }).catch(e => {
      if (!cancelled && !(e instanceof UnauthorizedError)) setDetailError(true);
    });
    return () => { cancelled = true; };
  }, [activeAssignmentId, activeStudentName, detailRevision]);

  useEffect(() => {
    if (!activeCourse) {
      setCourseDraft({ name: '', course_url: '' });
      return;
    }
    setCourseDraft({
      name: activeCourse.name || '',
      course_url: activeCourse.course_url || '',
    });
  }, [activeCourse]);

  useEffect(() => {
    if (!activeClass) {
      setClassDraft({ name: '' });
      return;
    }
    setClassDraft({ name: activeClass.name || '' });
  }, [activeClass]);

  useEffect(() => {
    if (!activeAssignment) {
    setAssignmentDraft({
      title: '',
      status: 'ungraded',
      due_at: '',
      review_url: '',
      pending_count: '',
    });
      setAssignmentPayloadLoaded(false);
      setAssignmentPayloadJson('');
      return;
    }
    const resolvedStatus =
      activeAssignment.status === 'graded' || activeAssignment.status === 'ungraded'
        ? activeAssignment.status
        : (activeAssignment.pending_count === 0 ? 'graded' : 'ungraded');
    setAssignmentDraft({
      title: activeAssignment.title || '',
      status: resolvedStatus,
      due_at: activeAssignment.due_at || '',
      review_url: activeAssignment.review_url || '',
      pending_count:
        activeAssignment.pending_count === undefined || activeAssignment.pending_count === null
          ? ''
          : String(activeAssignment.pending_count),
    });
  }, [activeAssignment]);

  const handleSaveCourse = async () => {
    if (!activeCourseId) return;
    await api.dataUpdateCourse(activeCourseId, {
      name: courseDraft.name || undefined,
      course_url: courseDraft.course_url || null,
    });
    await loadCourses();
  };

  const handleSaveClass = async () => {
    if (!activeClassId) return;
    await api.dataUpdateClass(activeClassId, {
      name: classDraft.name || undefined,
    });
    if (activeCourseId) {
      await loadClasses(activeCourseId);
    }
  };

  const handleSaveAssignment = async () => {
    if (!activeAssignmentId) return;
    const pendingValue = assignmentDraft.pending_count.trim();
    await api.dataUpdateAssignment(activeAssignmentId, {
      title: assignmentDraft.title || undefined,
      status: assignmentDraft.status || undefined,
      due_at: assignmentDraft.due_at || null,
      review_url: assignmentDraft.review_url || null,
      pending_count: pendingValue === '' ? null : Number(pendingValue),
    });
    if (activeClassId) {
      await loadAssignments(activeClassId);
    }
  };

  const refreshAfterChange = async (includeStudents: boolean) => {
    try {
      await Promise.all([
        loadAssignments(activeClassId),
        includeStudents && loadStudents(activeAssignmentId),
      ]);
    } catch (e) {
      if (!(e instanceof UnauthorizedError)) setActionError('修改已生效，列表刷新失败，请重新选择班级。');
    }
  };

  const handleSaveAssignmentPayload = async () => {
    if (!activeAssignmentId) return;
    let parsed: Record<string, any>;
    try {
      parsed = JSON.parse(assignmentPayloadJson);
    } catch (err) {
      alert('作业数据 JSON 格式错误');
      return;
    }
    const result = await api.dataUpdateAssignmentPayload(activeAssignmentId, { payload: parsed });
    setAssignmentPayloadJson(JSON.stringify(result.payload, null, 2));
    setAssignmentPayloadLoaded(true);
    setActiveStudentName('');
    setStudentDetail(null);
    await refreshAfterChange(true);
  };

  const handleSaveStudent = async () => {
    if (!activeAssignmentId || !activeStudentName) return;
    let parsed: Record<string, any>;
    try {
      parsed = JSON.parse(studentDraftJson);
    } catch (err) {
      alert('学生作业 JSON 格式错误');
      return;
    }
    const payload = {
      name: studentDraftName && studentDraftName !== activeStudentName ? studentDraftName : undefined,
      answers: parsed,
    };
    const updated = await api.dataUpdateStudent(activeAssignmentId, activeStudentName, payload);
    applyStudentDetail(updated);
    setActiveStudentName(updated.name);
    setAssignmentPayloadLoaded(false);
    await refreshAfterChange(false);
  };

  const handleDeleteCourse = async () => {
    if (!activeCourseId) return;
    if (!confirm('确定要删除该课程及其全部数据吗？')) return;
    await api.dataDeleteCourse(activeCourseId);
    setActiveCourseId('');
    setActiveClassId('');
    setActiveAssignmentId('');
    setActiveStudentName('');
    setStudentDetail(null);
    await loadCourses();
  };

  const handleDeleteClass = async () => {
    if (!activeClassId) return;
    if (!confirm('确定要删除该班级及其全部数据吗？')) return;
    await api.dataDeleteClass(activeClassId);
    setActiveClassId('');
    setActiveAssignmentId('');
    setActiveStudentName('');
    setStudentDetail(null);
    if (activeCourseId) {
      await loadClasses(activeCourseId);
    }
  };

  const handleDeleteAssignment = async () => {
    if (!activeAssignmentId) return;
    if (!confirm('确定要删除该作业及其全部数据吗？')) return;
    await api.dataDeleteAssignment(activeAssignmentId);
    setActiveAssignmentId('');
    setActiveStudentName('');
    setStudentDetail(null);
    if (activeClassId) {
      await loadAssignments(activeClassId);
    }
  };

  const handleDeleteStudent = async () => {
    if (!activeAssignmentId || !activeStudentName) return;
    if (!confirm('确定要删除该学生的作业数据吗？')) return;
    await api.dataDeleteStudent(activeAssignmentId, activeStudentName);
    setActiveStudentName('');
    setStudentDetail(null);
    setAssignmentPayloadLoaded(false);
    await refreshAfterChange(true);
  };

  const activeStudent = students.find(item => item.name === activeStudentName);
  const showStudentPanel = !!activeStudentName && studentDetail?.name === activeStudentName;
  const showAssignmentPanel = !!activeAssignmentId && !activeStudentName;
  const showClassPanel = !!activeClassId && !activeAssignmentId;
  const showCoursePanel = !!activeCourseId && !activeClassId;

  return (
    <div className="space-y-4 max-w-[1600px] mx-auto">
      <div className="gb-card p-4 md:p-6 flex flex-wrap gap-3 items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-slate-900">数据库数据浏览</h2>
          <p className="text-slate-500 text-sm mt-1">课程 → 班级 → 作业 → 学生作业</p>
        </div>
        <Button variant="secondary" disabled={busy} onClick={() => runAction(loadCourses)}>
          刷新课程
        </Button>
      </div>

      <StorageGovernancePanel />
      {actionError && <p role="alert" className="text-sm text-rose-700">{actionError}</p>}
      <fieldset disabled={busy} className="grid grid-cols-1 xl:grid-cols-[minmax(0,420px)_minmax(0,1fr)] gap-6 min-h-0 min-w-0">
        <div className="flex flex-col gap-4 min-h-0">
        <SelectionColumn title="课程列表" count={courses.length} className="min-h-[220px] max-h-[300px]">
          {courses.map((course) => (
            <SelectionItem
              key={course.id}
              title={course.name}
              subtitle={course.course_url || ''}
              isActive={activeCourseId === course.id}
              onClick={() => setActiveCourseId(course.id)}
            />
          ))}
        </SelectionColumn>

        <SelectionColumn title="班级列表" count={classes.length} emptyText={activeCourseId ? '暂无班级' : '请选择课程'} className="min-h-[220px] max-h-[300px]">
          {classes.map((item) => (
            <SelectionItem
              key={item.id}
              title={item.name}
              subtitle={item.id}
              isActive={activeClassId === item.id}
              onClick={() => setActiveClassId(item.id)}
            />
          ))}
        </SelectionColumn>

        <SelectionColumn
          title="作业列表"
          count={assignments.length}
          emptyText={activeClassId ? '暂无作业' : '请选择班级'}
          className="min-h-[220px] max-h-[320px]"
        >
          {assignments.map((item) => (
            <SelectionItem
              key={item.id}
              title={item.title || item.name}
              subtitle={`状态: ${
                item.status === 'graded' || item.status === 'ungraded'
                  ? item.status
                  : (item.pending_count === 0 ? 'graded' : 'ungraded')
              } ${item.pending_count != null ? `· 未批阅 ${item.pending_count}` : ''}`}
              badge={needsReview(item) && (
                <ManualReviewBadge
                  hasAttachment={item.has_attachment_manual_review === true}
                  count={item.manual_review_count}
                />
              )}
              isActive={activeAssignmentId === item.id}
              onClick={() => setActiveAssignmentId(item.id)}
            />
          ))}
        </SelectionColumn>

        <SelectionColumn
          title="学生作业"
          count={students.length}
          emptyText={activeAssignmentId ? '暂无学生数据' : '请选择作业'}
          className="min-h-[220px] max-h-[320px]"
        >
          {students.map((item) => (
            <SelectionItem
              key={item.name}
              title={item.name}
              subtitle={`${item.student_id ? '学号 ' + item.student_id + ' · ' : ''}作答题数: ${item.answer_count}`}
              badge={item.needs_manual_review === true && (
                <ManualReviewBadge hasAttachment={item.has_attachment === true} />
              )}
              isActive={activeStudentName === item.name}
              onClick={() => setActiveStudentName(item.name)}
            />
          ))}
        </SelectionColumn>
      </div>
      <div className="gb-card p-6 min-h-[420px] flex flex-col">
        {showStudentPanel ? (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2 items-center justify-between">
              <div>
                <h3 className="text-lg font-bold text-slate-900">学生作业详情</h3>
                <div className="text-xs text-slate-600">
                  {activeStudentName}{activeStudent?.student_id && ` · 学号 ${activeStudent.student_id}`}
                </div>
                {studentDetail.needs_manual_review === true && (
                  <ManualReviewBadge hasAttachment={studentDetail.has_attachment === true} />
                )}
              </div>
              <div className="flex gap-2">
                <Button variant="danger" onClick={() => runAction(handleDeleteStudent)}>删除学生</Button>
                <Button variant="primary" isLoading={busy} onClick={() => runAction(handleSaveStudent)}>保存修改</Button>
              </div>
            </div>
            {studentDetail.attachments?.length > 0 && (
              <p className="text-sm text-slate-700 break-all">
                附件列表 · {studentDetail.attachments.map(file => file?.name || '未命名附件').join('、')}
              </p>
            )}
            <div className="grid grid-cols-12 gap-4">
              <div className="col-span-4">
                <label className="text-xs text-slate-500">学生姓名</label>
                <input
                  className="w-full dv-input rounded-md px-3 py-2 text-sm bg-white border border-slate-200 text-slate-700 focus-ring"
                  value={studentDraftName}
                  onChange={(e) => setStudentDraftName(e.target.value)}
                />
              </div>
              <div className="col-span-12">
                <label className="text-xs text-slate-500">学生作业 JSON</label>
                <textarea
                  className="w-full dv-input rounded-md px-3 py-2 text-xs font-mono min-h-[220px] bg-white border border-slate-200 text-slate-700 focus-ring"
                  value={studentDraftJson}
                  onChange={(e) => setStudentDraftJson(e.target.value)}
                />
              </div>
            </div>
          </div>
        ) : activeStudentName ? (
          detailError ? (
            <div role="alert" className="flex items-center gap-2 text-sm text-slate-700">
              学生作业加载失败
              <Button variant="secondary" onClick={() => setDetailRevision(n => n + 1)}>重试</Button>
            </div>
          ) : <p role="status">正在加载学生作业…</p>
        ) : showAssignmentPanel && activeAssignment ? (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2 items-center justify-between">
              <div>
                <h3 className="text-lg font-bold text-slate-900">作业信息</h3>
                <div className="text-xs text-slate-500">{activeAssignment.id}</div>
              </div>
              <div className="flex gap-2">
                <Button variant="danger" onClick={() => runAction(handleDeleteAssignment)}>删除作业</Button>
                <Button variant="primary" onClick={() => runAction(handleSaveAssignment)}>保存修改</Button>
              </div>
            </div>
            <div className="grid grid-cols-12 gap-4">
              <InputField label="作业标题" value={assignmentDraft.title} onChange={(v) => setAssignmentDraft((prev) => ({ ...prev, title: v }))} />
              <div className="col-span-12 lg:col-span-6 flex flex-col gap-2">
                <div className="text-xs text-slate-500">状态</div>
                <select
                  className="w-full dv-input rounded-md px-3 py-2 text-sm bg-white border border-slate-200 text-slate-700 focus-ring"
                  value={assignmentDraft.status}
                  onChange={(e) => setAssignmentDraft((prev) => ({ ...prev, status: e.target.value }))}
                >
                  <option value="ungraded">ungraded</option>
                  <option value="graded">graded</option>
                </select>
              </div>
              <InputField label="截止时间 (ISO)" value={assignmentDraft.due_at} onChange={(v) => setAssignmentDraft((prev) => ({ ...prev, due_at: v }))} />
              <InputField label="批阅链接" value={assignmentDraft.review_url} onChange={(v) => setAssignmentDraft((prev) => ({ ...prev, review_url: v }))} />
              <InputField label="未批阅人数" value={assignmentDraft.pending_count} onChange={(v) => setAssignmentDraft((prev) => ({ ...prev, pending_count: v }))} />
            </div>
            <div className="bg-slate-50 border border-slate-200 rounded p-4 space-y-3">
              <div className="flex flex-wrap gap-2 items-center justify-between">
                <div>
                  <div className="text-xs text-slate-500">作业数据 JSON（题目 + 学生回答）</div>
                </div>
                <div className="flex gap-2">
                  {!assignmentPayloadLoaded ? (
                    <Button variant="secondary" onClick={() => runAction(() => loadAssignmentPayload(activeAssignment.id))}>加载作业数据</Button>
                  ) : (
                    <Button variant="primary" onClick={() => runAction(handleSaveAssignmentPayload)}>保存作业数据</Button>
                  )}
                </div>
              </div>
              {assignmentPayloadLoaded ? (
                <textarea
                  className="w-full dv-input rounded-md px-3 py-2 text-xs font-mono min-h-[220px] bg-white border border-slate-200 text-slate-700 focus-ring"
                  value={assignmentPayloadJson}
                  onChange={(e) => setAssignmentPayloadJson(e.target.value)}
                />
              ) : (
                <div className="text-xs text-slate-500">点击“加载作业数据”后可编辑完整爬取结果。</div>
              )}
            </div>
          </div>
        ) : showClassPanel && activeClass ? (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2 items-center justify-between">
              <div>
                <h3 className="text-lg font-bold text-slate-900">班级信息</h3>
                <div className="text-xs text-slate-500">{activeClass.id}</div>
              </div>
              <div className="flex gap-2">
                <Button variant="danger" onClick={() => runAction(handleDeleteClass)}>删除班级</Button>
                <Button variant="primary" onClick={() => runAction(handleSaveClass)}>保存修改</Button>
              </div>
            </div>
            <div className="grid grid-cols-12 gap-4">
              <InputField label="班级名称" value={classDraft.name} onChange={(v) => setClassDraft({ name: v })} />
            </div>
          </div>
        ) : showCoursePanel && activeCourse ? (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2 items-center justify-between">
              <div>
                <h3 className="text-lg font-bold text-slate-900">课程信息</h3>
                <div className="text-xs text-slate-500">{activeCourse.id}</div>
              </div>
              <div className="flex gap-2">
                <Button variant="danger" onClick={() => runAction(handleDeleteCourse)}>删除课程</Button>
                <Button variant="primary" onClick={() => runAction(handleSaveCourse)}>保存修改</Button>
              </div>
            </div>
            <div className="grid grid-cols-12 gap-4">
              <InputField label="课程名称" value={courseDraft.name} onChange={(v) => setCourseDraft((prev) => ({ ...prev, name: v }))} />
              <InputField label="课程链接" value={courseDraft.course_url} onChange={(v) => setCourseDraft((prev) => ({ ...prev, course_url: v }))} />
            </div>
          </div>
        ) : (
          <div className="h-full flex items-center justify-center text-slate-500 text-sm">
            请选择左侧数据查看详情
          </div>
        )}
      </div>
    </fieldset>

      <div className="text-[10px] text-slate-600 flex items-center justify-between">
        <span>课程 {courses.length} · 班级 {classes.length} · 作业 {assignments.length} · 学生 {students.length}</span>
        <span>{activeAssignment?.due_at ? `当前作业截止: ${formatLocalTime(activeAssignment.due_at)}` : ''}</span>
      </div>
    </div>
  );
};

const SelectionColumn: React.FC<{
  title: string;
  count: number;
  children: React.ReactNode;
  emptyText?: string;
  className?: string;
}> = ({ title, count, children, emptyText, className }) => (
  <div className={`flex flex-col gb-card overflow-hidden bg-white ${className || ''}`}>
    <div className="px-4 py-3 border-b border-slate-200 flex justify-between items-center bg-slate-50">
      <span className="text-xs font-bold text-slate-600 uppercase tracking-wide">{title}</span>
      <span className="text-[10px] bg-slate-100 text-slate-600 px-1.5 py-0.5 rounded">
        {count}
      </span>
    </div>
    <div className="flex-1 overflow-y-auto p-2 space-y-1 custom-scrollbar relative">
      {count === 0 ? (
        <div className="absolute inset-0 flex items-center justify-center text-slate-400 text-xs italic">
          {emptyText || '无数据'}
        </div>
      ) : (
        children
      )}
    </div>
  </div>
);

const SelectionItem: React.FC<{
  title: string;
  subtitle?: string;
  badge?: React.ReactNode;
  isActive?: boolean;
  onClick: () => void;
}> = ({ title, subtitle, badge, isActive, onClick }) => (
  <button type="button" aria-pressed={isActive}
    className={`
      w-full text-left focus-ring flex items-center gap-3 p-3 rounded cursor-pointer transition-all border
      ${isActive ? 'bg-blue-50 border-blue-200' : 'bg-white border-transparent hover:bg-slate-50 hover:border-slate-200'}
    `}
    onClick={onClick}
  >
    <div className="flex-1 min-w-0">
      <div className={`text-sm font-medium truncate ${isActive ? 'text-blue-700' : 'text-slate-700'}`}>{title}</div>
      {subtitle && <div className="text-xs truncate mt-0.5 text-slate-500">{subtitle}</div>}
      {badge}
    </div>
    {isActive && <div className="w-1.5 h-1.5 rounded-full bg-blue-500 shadow-[0_0_8px_rgba(59,130,246,0.35)]"></div>}
  </button>
);

const InputField = ({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) => (
  <div className="col-span-12 lg:col-span-6">
    <label className="text-xs text-slate-500">{label}</label>
    <input
      className="w-full dv-input rounded-md px-3 py-2 text-sm bg-white border border-slate-200 text-slate-700 focus-ring"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  </div>
);
