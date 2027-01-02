import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { AssignmentPlagiarismReview, ChaoxingAssignment, ChaoxingClass, ChaoxingCourse, PlagiarismPenalty } from '../types';
import type { RubricStatus } from '../types';
import { RubricReviewPanel } from './RubricReviewPanel';
import { RubricStatusBadge } from './RubricStatusBadge';
import { api, UnauthorizedError } from '../services/api';
import { ManualReviewBadge, needsReview } from './ManualReviewBadge';
import { Button } from './ui/Button';
import { ScoreReviewPanel } from './ScoreReviewPanel';
import { UploadStatusBadge } from './UploadStatusBadge';

type PenaltyMode = 'cap' | 'deduct';

const normalizeStudentNames = (value: string | string[]): string[] => {
  const rawItems = Array.isArray(value) ? value : [value];
  const names = rawItems.flatMap(item => String(item ?? '').split(/[\n,，、\s]+/));
  return Array.from(new Set(names.map(name => name.trim()).filter(Boolean)));
};

export const GradeHomeworkView: React.FC<Pick<React.ComponentProps<typeof ScoreReviewPanel>, 'onEditState'>> = ({ onEditState }) => {
  const [scoreAssignmentId, setScoreAssignmentId] = useState<string>();
  const [activeCourseId, setActiveCourseId] = useState<string | null>(null);
  const [activeClassId, setActiveClassId] = useState<string | null>(null);
  const [courses, setCourses] = useState<ChaoxingCourse[]>([]);
  const [classes, setClasses] = useState<ChaoxingClass[]>([]);
  const [assignments, setAssignments] = useState<ChaoxingAssignment[]>([]);
  const [selection, setSelection] = useState<Map<string, ChaoxingAssignment>>(new Map());
  const [isUploading, setIsUploading] = useState(false);
  const [reviewAssignments, setReviewAssignments] = useState<AssignmentPlagiarismReview[]>([]);
  const [activeReviewId, setActiveReviewId] = useState<string | null>(null);
  const [showPenaltyReview, setShowPenaltyReview] = useState(false);
  const [selectedPenaltyGroups, setSelectedPenaltyGroups] = useState<Set<string>>(new Set());
  const [penaltyMode, setPenaltyMode] = useState<PenaltyMode>('cap');
  const [penaltyAmount, setPenaltyAmount] = useState(59);
  const [imageSimilarityEnabled, setImageSimilarityEnabled] = useState(false);
  const [exemptStudentNames, setExemptStudentNames] = useState<string[]>([]);
  const [exemptStudentDraft, setExemptStudentDraft] = useState('');
  const [isSavingExemptStudents, setIsSavingExemptStudents] = useState(false);
  const selectedAssignmentsInView = assignments.filter(a => selection.has(a.id));
  const isAllAssignmentsSelected = assignments.length > 0 && selectedAssignmentsInView.length === assignments.length;
  // A selection can span classes. Prefer refreshed rows when returning to a class.
  const visibleById = new Map<string, ChaoxingAssignment>(assignments.map(a => [a.id, a]));
  const selected = Array.from<ChaoxingAssignment>(selection.values()).map(a => visibleById.get(a.id) ?? a);
  const selectedIds = selected.map(a => a.id);
  const selectedAssignment = selected.length === 1 ? selected[0] : null;
  const flagged = selected.filter(needsReview);
  const reviewCount = flagged.every(a => (a.manual_review_count ?? 0) > 0)
    ? flagged.reduce((total, a) => total + (a.manual_review_count ?? 0), 0)
    : null;

  const resolveAssignmentStatus = (assignment: ChaoxingAssignment) => {
    const rawStatus = assignment.status && String(assignment.status).trim().length > 0 && assignment.status !== 'unknown'
      ? assignment.status
      : '';
    return rawStatus ? rawStatus : (assignment.pending_count === 0 ? 'graded' : 'ungraded');
  };
  const invalidUploadAssignments = selected.filter(
    assignment => resolveAssignmentStatus(assignment) !== 'graded'
  );
  const canUpload = selection.size > 0 && invalidUploadAssignments.length === 0;

  useEffect(() => {
    api.dataGetCourses().then(setCourses).catch(console.error);
  }, []);

  useEffect(() => {
    let cancelled = false;
    api.getPlagiarismExemptStudents().then((names) => {
      if (cancelled) return;
      setExemptStudentNames(names);
      setExemptStudentDraft(names.join('\n'));
    }).catch(console.error);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    if (activeCourseId) {
      const requestedCourseId = activeCourseId;
      setClasses([]);
      setActiveClassId('');
      setSelection(new Map());
      api.dataGetClasses(requestedCourseId).then((data) => {
        if (!cancelled && requestedCourseId === activeCourseId) {
          setClasses(data);
        }
      }).catch(console.error);
    } else {
      setClasses([]);
      setActiveClassId('');
      setSelection(new Map());
    }
    return () => {
      cancelled = true;
    };
  }, [activeCourseId]);

  useEffect(() => {
    let cancelled = false;
    if (activeClassId) {
      const requestedClassId = activeClassId;
      setAssignments([]);
      api.dataGetAssignments(requestedClassId).then((data) => {
        if (!cancelled && requestedClassId === activeClassId) {
          applyAssignments(data);
        }
      }).catch(console.error);
    } else {
      setAssignments([]);
      setSelection(new Map());
    }
    return () => {
      cancelled = true;
    };
  }, [activeClassId]);

  const [autoApprove, setAutoApprove] = useState(() => {
    try { return localStorage.getItem('autograde.autoApprove') === 'true'; } catch { return false; }
  });
  const [generating, setGenerating] = useState(new Set<string>());
  const [starting, setStarting] = useState(false);
  const [badges, setBadges] = useState<Record<string, RubricStatus>>({});
  const [badgeError, setBadgeError] = useState(false);
  const [reload, setReload] = useState(0);
  const [queue, setQueue] = useState<{ rows: ChaoxingAssignment[]; index: number; created: number; failed: number }>();
  const current = queue?.rows[queue.index];

  useEffect(() => {
    if (!assignments.length) return;
    const controller = new AbortController();
    setBadgeError(false);
    api.rubricStatuses(assignments.map(a => a.id), controller.signal).then(states => {
      if (!controller.signal.aborted) setBadges(previous => ({ ...previous, ...states }));
    }).catch(e => {
      if (!controller.signal.aborted && !(e instanceof UnauthorizedError)) setBadgeError(true);
    });
    return () => controller.abort();
  }, [assignments, reload]);

  function finishReview(created: boolean) {
    const count = queue.created + Number(created);
    const index = queue.index + Number(created);
    if (created && index < queue.rows.length) {
      setQueue({ ...queue, index, created: count });
      return;
    }
    setQueue(undefined);
    void refreshAssignments();
    if (count || queue.failed || queue.rows.length > 1) {
      alert(`已创建 ${count} 份，剩余 ${queue.rows.length - index} 份未确认，创建失败 ${queue.failed} 份`);
    }
  }

  const handleStartGrade = async () => {
    if (!selection.size || starting) return;
    setStarting(true);
    try {
      // Recheck the entire selection, including assignments from other classes.
      const states = autoApprove ? {} : await api.rubricStatuses(selectedIds);
      const immediate = selected.filter(a => autoApprove || states[a.id]?.status === 'locked');
      const rows = autoApprove ? [] : selected.filter(a => states[a.id]?.status !== 'locked');
      const results = await Promise.allSettled(immediate.map(a => api.createTask('grade', a.id,
        autoApprove ? { auto_approve: true } : { rubric_id: states[a.id].rubric_id })));
      const failures = results.flatMap((result, i) => result.status === 'rejected'
        ? [immediate[i].name + ' · ' + result.reason.message] : []);
      const created = immediate.length - failures.length;
      if (failures.length) alert(`已创建 ${created} 份，创建失败 ${failures.length} 份\n${failures.join('\n')}`);
      if (rows.length) setQueue({ rows, index: 0, created, failed: failures.length });
      else {
        if (!failures.length) alert('批改任务已创建，请前往【任务管理】查看进度');
        setReload(n => n + 1);
      }
    } catch (e) {
      if (!(e instanceof UnauthorizedError)) alert('读取批改标准失败，请重试。' + e.message);
    } finally {
      setStarting(false);
    }
  };

  const applyAssignments = (data: ChaoxingAssignment[]) => {
    setAssignments(data);
    setSelection(previous => {
      const next = new Map(previous);
      for (const row of data) if (next.has(row.id)) next.set(row.id, row);
      return next;
    });
  };

  const classRef = React.useRef(activeClassId);
  useEffect(() => { classRef.current = activeClassId; }, [activeClassId]);

  const refreshAssignments = async () => {
    if (!activeClassId) return;
    try {
      const data = await api.dataGetAssignments(activeClassId);
      if (classRef.current === activeClassId) applyAssignments(data);
    } catch (e) {
      console.error(e);
    }
  };

  const handleUploadTemplate = async () => {
    if (selection.size === 0) {
      alert('请选择作业进行上传');
      return;
    }
    if (invalidUploadAssignments.length > 0) {
      const invalidNames = invalidUploadAssignments.map(a => a.name).join('、');
      alert(`包含未批改作业，无法上传：${invalidNames}`);
      return;
    }
    setIsUploading(true);
    try {
      const review = await api.reviewPlagiarismGroups(selectedIds, imageSimilarityEnabled);
      const exemptNames = await api.getPlagiarismExemptStudents();
      setExemptStudentNames(exemptNames);
      setExemptStudentDraft(exemptNames.join('\n'));
      const groups = review.assignments.flatMap(item => item.groups);
      if (groups.length === 0) {
        await submitUpload(selectedIds, {}, review.review_id || null);
      } else {
        setReviewAssignments(review.assignments);
        setActiveReviewId(review.review_id || null);
        const saved = review.saved_decision;
        setSelectedPenaltyGroups(new Set<string>(saved?.selected_group_keys || []));
        if (saved?.penalty_mode === 'cap' || saved?.penalty_mode === 'deduct') {
          setPenaltyMode(saved.penalty_mode);
        }
        if (typeof saved?.penalty_amount === 'number') {
          setPenaltyAmount(saved.penalty_amount);
        }
        setShowPenaltyReview(true);
      }
    } catch (e: any) {
      alert(e.message || '上传失败');
    } finally {
      setIsUploading(false);
    }
  };

  const submitUpload = async (
    ids: string[],
    penalties: Record<string, PlagiarismPenalty>,
    reviewId?: string | null,
  ) => {
    await api.uploadAssignmentTemplates(ids, penalties, reviewId);
    alert(`上传任务已创建（${ids.length} 个作业），请前往【任务管理】查看进度`);
    await refreshAssignments();
  };

  const buildSelectedPenalties = (): Record<string, PlagiarismPenalty> => {
    const penalties: Record<string, PlagiarismPenalty> = {};
    const exemptNames = new Set(exemptStudentNames);
    reviewAssignments.forEach((assignment) => {
      const students = new Set<string>();
      assignment.groups.forEach((group) => {
        if (selectedPenaltyGroups.has(`${assignment.assignment_id}:${group.group_id}`)) {
          group.students.forEach((name) => {
            const studentName = String(name).trim();
            if (studentName && !exemptNames.has(studentName)) {
              students.add(studentName);
            }
          });
        }
      });
      if (students.size > 0) {
        penalties[assignment.assignment_id] = {
          students: Array.from(students),
          mode: penaltyMode,
          amount: penaltyAmount,
        };
      }
    });
    return penalties;
  };

  const persistExemptStudents = async (names: string[]) => {
    const normalized = normalizeStudentNames(names);
    setIsSavingExemptStudents(true);
    try {
      await api.updatePlagiarismExemptStudents(normalized);
      setExemptStudentNames(normalized);
      setExemptStudentDraft(normalized.join('\n'));
    } finally {
      setIsSavingExemptStudents(false);
    }
  };

  const handleSaveExemptStudents = async () => {
    try {
      await persistExemptStudents(normalizeStudentNames(exemptStudentDraft));
    } catch (e: any) {
      alert(e.message || '保存豁免名单失败');
    }
  };

  const handleAddExemptStudent = async (name: string) => {
    const [studentName] = normalizeStudentNames(name);
    if (!studentName || isSavingExemptStudents) return;
    const draftNames = normalizeStudentNames(exemptStudentDraft);
    if (exemptStudentNames.includes(studentName) && draftNames.includes(studentName)) return;
    const nextNames = normalizeStudentNames([...draftNames, studentName]);
    try {
      await persistExemptStudents(nextNames);
    } catch (e: any) {
      alert(e.message || '加入豁免名单失败');
    }
  };

  const saveReviewDecision = async (status: 'draft' | 'uploaded' | 'skipped') => {
    if (!activeReviewId) return;
    await api.savePlagiarismReviewDecision(activeReviewId, {
      selected_group_keys: Array.from(selectedPenaltyGroups),
      plagiarism_penalties: buildSelectedPenalties(),
      penalty_mode: penaltyMode,
      penalty_amount: penaltyAmount,
      status,
    });
  };

  useEffect(() => {
    if (!showPenaltyReview || !activeReviewId) return;
    const timer = window.setTimeout(() => {
      saveReviewDecision('draft').catch(console.error);
    }, 400);
    return () => window.clearTimeout(timer);
  }, [showPenaltyReview, activeReviewId, selectedPenaltyGroups, penaltyMode, penaltyAmount, reviewAssignments, exemptStudentNames]);

  const handleConfirmPenaltyUpload = async () => {
    setIsUploading(true);
    try {
      const penalties = buildSelectedPenalties();
      await saveReviewDecision('uploaded');
      await submitUpload(selectedIds, penalties, activeReviewId);
      setShowPenaltyReview(false);
      setReviewAssignments([]);
      setSelectedPenaltyGroups(new Set<string>());
      setActiveReviewId(null);
    } catch (e: any) {
      alert(e.message || '上传失败');
    } finally {
      setIsUploading(false);
    }
  };

  const handleSkipPenaltyUpload = async () => {
    setIsUploading(true);
    try {
      if (activeReviewId) {
        await api.savePlagiarismReviewDecision(activeReviewId, {
          selected_group_keys: Array.from(selectedPenaltyGroups),
          plagiarism_penalties: {},
          penalty_mode: penaltyMode,
          penalty_amount: penaltyAmount,
          status: 'skipped',
        }).catch(() => undefined);
      }
      await submitUpload(selectedIds, {}, activeReviewId);
      setShowPenaltyReview(false);
      setReviewAssignments([]);
      setSelectedPenaltyGroups(new Set<string>());
      setActiveReviewId(null);
    } catch (e: any) {
      alert(e.message || '上传失败');
    } finally {
      setIsUploading(false);
    }
  };

  const togglePenaltyGroup = (assignmentId: string, groupId: string) => {
    const key = `${assignmentId}:${groupId}`;
    const next = new Set(selectedPenaltyGroups);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    setSelectedPenaltyGroups(next);
  };

  const replacePenaltyGroups = (keys: Set<string>) => {
    setSelectedPenaltyGroups(new Set(keys));
  };

  const toggleAssignmentSelection = (assignment: ChaoxingAssignment) => {
    const { id } = assignment;
    const next = new Map(selection);
    if (next.has(id)) next.delete(id);
    else next.set(id, assignment);
    setSelection(next);
  };

  const toggleAllAssignments = () => {
    const next = new Map(selection);
    if (isAllAssignmentsSelected) {
      assignments.forEach(a => next.delete(a.id));
    } else {
      assignments.forEach(a => next.set(a.id, a));
    }
    setSelection(next);
  };

  if (scoreAssignmentId) {
    return <ScoreReviewPanel assignmentId={scoreAssignmentId} onEditState={onEditState}
      onBack={() => setScoreAssignmentId(undefined)}
      onSaved={async result => {
        // Keep the selection accurate even if refreshing the class fails after a successful PUT.
        applyAssignments(assignments.map(row => row.id === scoreAssignmentId ? {
          ...row,
          manual_review_count: result.summary.manual_review_count,
          has_attachment_manual_review: result.students.some(s => s.needs_manual_review && s.has_attachment),
        } : row));
        if (activeClassId) applyAssignments(await api.dataGetAssignments(activeClassId));
      }} />;
  }

  return (
    <div className="md:h-full flex flex-col max-w-[1600px] mx-auto md:p-4 gap-6">
      {current && <RubricReviewPanel key={current.id} assignmentId={current.id}
        className={classes.find(c => c.id === current.class_id)?.name} position={queue.index + 1} total={queue.rows.length}
        onGenerating={busy => {
          setGenerating(previous => {
            const next = new Set(previous);
            if (busy) next.add(current.id);
            else next.delete(current.id);
            return next;
          });
          if (!busy) setReload(n => n + 1);
        }}
        onClose={() => finishReview(false)} onCreated={() => finishReview(true)} />}
      <div className="gb-card p-6 flex flex-col md:flex-row justify-between items-start md:items-center gap-4 bg-gradient-to-r from-white to-slate-50">
        <div>
          <h2 className="text-xl font-bold text-slate-900 flex items-center gap-2">
            <svg className="w-6 h-6 text-emerald-600" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>
            作业批改
          </h2>
          <p className="text-slate-500 text-sm mt-1">仅显示数据库已存在的数据，选择作业后创建批改任务。</p>
        </div>
      </div>

      <div className="flex-1 grid grid-cols-1 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.5fr)] xl:grid-cols-3 gap-4 md:min-h-[250px] auto-rows-[16rem] md:auto-rows-fr">
        <SelectionColumn title="课程列表" count={courses.length} showSelectAll={false}>
          {courses.map(c => (
            <SelectionItem
              key={c.id}
              title={c.name}
              subtitle={c.course_url ? 'Link Available' : c.teacher}
              isActive={activeCourseId === c.id}
              onClick={() => setActiveCourseId(c.id)}
              showCheckbox={false}
            />
          ))}
        </SelectionColumn>

        <SelectionColumn
          title="班级列表"
          count={classes.length}
          emptyText={activeCourseId ? '该课程暂无班级' : '请先选择左侧课程'}
          showSelectAll={false}
        >
          {classes.map(c => (
            <SelectionItem
              key={c.id}
              title={c.name}
              isActive={activeClassId === c.id}
              onClick={() => setActiveClassId(c.id)}
              showCheckbox={false}
            />
          ))}
        </SelectionColumn>

        <SelectionColumn
          title="作业列表"
          count={assignments.length}
          selectedCount={selectedAssignmentsInView.length}
          emptyText={activeClassId ? '该班级暂无作业' : '请先选择中间班级'}
          onSelectAll={toggleAllAssignments}
          isAllSelected={isAllAssignmentsSelected}
          showSelectAll
        >
          {assignments.map(a => {
            const inferredStatus = resolveAssignmentStatus(a);
            return (
              <div key={a.id} className="border-b last:border-0 pb-1">
                <SelectionItem
                  title={a.name}
                  subtitle={
                    `状态: ${inferredStatus}${
                      a.pending_count !== undefined && a.pending_count !== null
                        ? ` · 未批改 ${a.pending_count}`
                        : ''
                    }`
                  }
                  statusColor={
                    inferredStatus === 'graded' ? 'text-emerald-600' :
                    inferredStatus === 'ungraded' ? 'text-amber-600' :
                    inferredStatus === 'pending' ? 'text-blue-600' : 'text-slate-500'
                  }
                  rubricBadge={badges[a.id] && (inferredStatus !== 'graded' || badges[a.id].rubric_id) &&
                    <RubricStatusBadge title={a.name} status={generating.has(a.id) ? 'generating' : badges[a.id].status}
                      onOpen={() => !starting && !generating.has(a.id) && setQueue({ rows: [a], index: 0, created: 0, failed: 0 })} />}
                  reviewBadge={needsReview(a) && (
                    <ManualReviewBadge
                      hasAttachment={a.has_attachment_manual_review === true}
                      count={a.manual_review_count}
                    />
                  )}
                  statusBadge={<UploadStatusBadge status={a.upload_status} uploadedAt={a.uploaded_at} />}
                  isSelected={selection.has(a.id)}
                  onCheck={() => toggleAssignmentSelection(a)}
                  showCheckbox
                  onClick={() => toggleAssignmentSelection(a)}
                />
                {inferredStatus === 'graded' && (
                  <Button size="sm" variant="ghost" className="ml-4 max-md:min-h-11"
                    disabled={isUploading || starting} onClick={() => setScoreAssignmentId(a.id)}>
                    <span className="text-primary">成绩分布与微调</span>
                  </Button>
                )}
              </div>
            );
          })}
        </SelectionColumn>
      </div>

      <div className="min-h-16 py-2 gb-card flex flex-wrap gap-2 items-center justify-between px-6 bg-white border-t border-slate-200 shadow-sm">
        <div className="text-sm text-slate-600">
          已选择 <span className="text-slate-900 font-bold">{selection.size}</span> 份作业
          {badgeError && <Button variant="ghost" size="xs" onClick={() => setReload(n => n + 1)}>标准状态读取失败，重试</Button>}
          {!!selection.size && !autoApprove && selectedIds.every(id => badges[id]) && <p className="text-xs text-slate-600">
            {selectedIds.filter(id => badges[id].status !== 'locked').length} 份需先确认标准 · {selectedIds.filter(id => badges[id].status !== 'locked' && badges[id].reusable_id).length} 份可复用
          </p>}
          {flagged.length > 0 && (
            <span className="ml-3">
              <ManualReviewBadge
                hasAttachment={flagged.some(a => a.has_attachment_manual_review === true)}
                count={reviewCount}
              />
              {flagged.length > 1 && reviewCount && <span className="text-xs text-amber-900"> 按人次统计</span>}
            </span>
          )}
          {invalidUploadAssignments.length > 0 && (
            <span className="ml-3 text-amber-600">
              包含 {invalidUploadAssignments.length} 个未批改作业，上传已禁用
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <div className="max-md:w-full">
            <label className="flex gap-2 items-center text-xs text-slate-700 max-md:min-h-11">
              <input type="checkbox" className="w-4 h-4 accent-blue-600" checked={autoApprove} disabled={starting}
                aria-describedby={autoApprove ? 'auto-hint' : undefined} onChange={e => {
                  setAutoApprove(e.target.checked);
                  try { localStorage.setItem('autograde.autoApprove', String(e.target.checked)); } catch { /* Tab only. */ }
                }} />
              跳过确认，直接全自动批改
            </label>
            {autoApprove && <p id="auto-hint" className="mt-1 text-[11px] leading-4 text-amber-800 md:max-w-[19rem]">
              等价写法等低风险共性自动采纳。疑似口头免做只预警，仍按原题评分。
            </p>}
          </div>
          <label className="hidden md:flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={imageSimilarityEnabled}
              onChange={(event) => setImageSimilarityEnabled(event.target.checked)}
            />
            深度图片相似
          </label>
          <Button
            variant="secondary"
            disabled={!canUpload || starting}
            onClick={handleUploadTemplate}
            className="px-6"
            isLoading={isUploading}
          >
            {selection.size === 1 && selectedAssignment?.upload_status === '上传失败'
              ? '重试上传'
              : '上传成绩'}
          </Button>
          <Button
            variant="primary"
            disabled={!selection.size || isUploading || selectedIds.some(id => generating.has(id))}
            isLoading={starting}
            onClick={handleStartGrade}
            className="px-8"
          >
            {autoApprove ? '全自动批改' : '开始批改'}
          </Button>
        </div>
      </div>

      {showPenaltyReview && (
        <PenaltyReviewPanel
          assignments={reviewAssignments}
          selectedGroups={selectedPenaltyGroups}
          penaltyMode={penaltyMode}
          penaltyAmount={penaltyAmount}
          exemptStudentNames={exemptStudentNames}
          exemptStudentDraft={exemptStudentDraft}
          isSubmitting={isUploading}
          isSavingExemptStudents={isSavingExemptStudents}
          onToggleGroup={togglePenaltyGroup}
          onReplaceGroups={replacePenaltyGroups}
          onModeChange={setPenaltyMode}
          onAmountChange={setPenaltyAmount}
          onExemptStudentDraftChange={setExemptStudentDraft}
          onSaveExemptStudents={handleSaveExemptStudents}
          onAddExemptStudent={handleAddExemptStudent}
          onCancel={() => setShowPenaltyReview(false)}
          onConfirm={handleConfirmPenaltyUpload}
          onSkipPenalty={handleSkipPenaltyUpload}
        />
      )}
    </div>
  );
};

const PenaltyReviewPanel: React.FC<{
  assignments: AssignmentPlagiarismReview[];
  selectedGroups: Set<string>;
  penaltyMode: PenaltyMode;
  penaltyAmount: number;
  exemptStudentNames: string[];
  exemptStudentDraft: string;
  isSubmitting: boolean;
  isSavingExemptStudents: boolean;
  onToggleGroup: (assignmentId: string, groupId: string) => void;
  onReplaceGroups: (keys: Set<string>) => void;
  onModeChange: (mode: PenaltyMode) => void;
  onAmountChange: (amount: number) => void;
  onExemptStudentDraftChange: (value: string) => void;
  onSaveExemptStudents: () => void;
  onAddExemptStudent: (name: string) => void;
  onCancel: () => void;
  onConfirm: () => void;
  onSkipPenalty: () => void;
}> = ({
  assignments,
  selectedGroups,
  penaltyMode,
  penaltyAmount,
  exemptStudentNames,
  exemptStudentDraft,
  isSubmitting,
  isSavingExemptStudents,
  onToggleGroup,
  onReplaceGroups,
  onModeChange,
  onAmountChange,
  onExemptStudentDraftChange,
  onSaveExemptStudents,
  onAddExemptStudent,
  onCancel,
  onConfirm,
  onSkipPenalty,
}) => {
  const groupCount = assignments.reduce((total, item) => total + item.groups.length, 0);
  const selectedCount = selectedGroups.size;
  const groupKeys = (confidences?: Set<string>) => {
    const keys = new Set<string>();
    assignments.forEach((assignment) => {
      assignment.groups.forEach((group) => {
        if (!confidences || confidences.has(group.confidence)) {
          keys.add(`${assignment.assignment_id}:${group.group_id}`);
        }
      });
    });
    return keys;
  };
  const confidenceCounts = assignments.reduce(
    (counts, assignment) => {
      assignment.groups.forEach((group) => {
        const confidence = group.confidence === 'hard' || group.confidence === 'strong' ? group.confidence : 'weak';
        counts[confidence] += 1;
      });
      return counts;
    },
    { hard: 0, strong: 0, weak: 0 },
  );
  const exemptSet = new Set(exemptStudentNames);

  if (typeof document === 'undefined') {
    return null;
  }

  return createPortal(
    <div className="fixed inset-0 z-50 bg-slate-950/40 flex items-center justify-center p-4">
      <div className="w-full max-w-5xl max-h-[88vh] bg-white rounded-lg border border-slate-200 shadow-2xl flex flex-col overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-start justify-between gap-4">
          <div>
            <h3 className="text-base font-semibold text-slate-900">上传前抄袭组确认</h3>
            <p className="text-sm text-slate-600 mt-1">
              已找到 {groupCount} 个疑似组，默认不扣分。勾选和惩罚方式会自动保存，最终上传时才会应用。
            </p>
          </div>
          <Button variant="ghost" size="sm" onClick={onCancel} disabled={isSubmitting}>关闭</Button>
        </div>

        <div className="px-5 py-3 border-b border-slate-200 bg-slate-50 flex flex-wrap items-center gap-3">
          <span className="text-sm font-medium text-slate-700">惩罚方式</span>
          <select
            className="gb-input rounded px-3 py-2 text-sm"
            value={penaltyMode}
            onChange={(event) => onModeChange(event.target.value as PenaltyMode)}
          >
            <option value="cap">封顶</option>
            <option value="deduct">扣分</option>
          </select>
          <input
            className="gb-input rounded px-3 py-2 text-sm w-24"
            type="number"
            min={0}
            max={100}
            value={penaltyAmount}
            onChange={(event) => onAmountChange(Number(event.target.value))}
          />
          <span className="text-xs text-slate-500">
            当前选择 {selectedCount} 组；封顶表示最终分不高于该值，扣分表示在当前模板分上扣除。
          </span>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-500">
              硬 {confidenceCounts.hard} · 强 {confidenceCounts.strong} · 弱 {confidenceCounts.weak}
            </span>
            <Button size="xs" variant="secondary" onClick={() => onReplaceGroups(groupKeys())} disabled={isSubmitting || groupCount === 0}>
              全选全部
            </Button>
            <Button size="xs" variant="secondary" onClick={() => onReplaceGroups(groupKeys(new Set(['hard'])))} disabled={isSubmitting || confidenceCounts.hard === 0}>
              只选硬证据
            </Button>
            <Button size="xs" variant="secondary" onClick={() => onReplaceGroups(groupKeys(new Set(['hard', 'strong'])))} disabled={isSubmitting || confidenceCounts.hard + confidenceCounts.strong === 0}>
              选硬/强证据
            </Button>
            <Button size="xs" variant="ghost" onClick={() => onReplaceGroups(new Set())} disabled={isSubmitting || selectedCount === 0}>
              清空
            </Button>
          </div>
        </div>

        <div className="px-5 py-3 border-b border-slate-200 bg-white">
          <div className="rounded-lg border border-emerald-100 bg-emerald-50/60 p-3 grid gap-3 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-start">
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-semibold text-slate-900">全局豁免学生</span>
                <span className="text-xs rounded-full bg-white px-2 py-0.5 text-emerald-700 border border-emerald-100">
                  已生效 {exemptStudentNames.length} 人
                </span>
              </div>
              <p className="text-xs text-slate-600">
                名单内学生即使出现在已勾选抄袭组里，也不会被本次或以后任意作业的抄袭惩罚影响。
              </p>
              <textarea
                className="gb-input w-full min-h-20 rounded px-3 py-2 text-sm"
                value={exemptStudentDraft}
                onChange={(event) => onExemptStudentDraftChange(event.target.value)}
                placeholder="每行一个学生姓名"
                disabled={isSubmitting || isSavingExemptStudents}
              />
            </div>
            <Button
              size="sm"
              variant="secondary"
              onClick={onSaveExemptStudents}
              isLoading={isSavingExemptStudents}
              disabled={isSubmitting}
              className="lg:mt-7"
            >
              保存全局名单
            </Button>
          </div>
        </div>

        <div className="flex-1 overflow-auto p-5 space-y-5">
          {assignments.map((assignment) => (
            <section key={assignment.assignment_id} className="space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <h4 className="text-sm font-semibold text-slate-900">{assignment.assignment_title}</h4>
                  <p className="text-xs text-slate-500">{assignment.student_count} 人 · {assignment.groups.length} 个疑似组</p>
                </div>
              </div>

              {assignment.groups.map((group) => {
                const key = `${assignment.assignment_id}:${group.group_id}`;
                const checked = selectedGroups.has(key);
                return (
                  <div
                    key={group.group_id}
                    role="button"
                    tabIndex={0}
                    onClick={() => onToggleGroup(assignment.assignment_id, group.group_id)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault();
                        onToggleGroup(assignment.assignment_id, group.group_id);
                      }
                    }}
                    className={`block rounded-lg border p-4 cursor-pointer transition-colors ${
                      checked ? 'border-blue-300 bg-blue-50' : 'border-slate-200 bg-white hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-start gap-3">
                      <input
                        type="checkbox"
                        className="mt-1 h-4 w-4"
                        checked={checked}
                        onClick={(event) => event.stopPropagation()}
                        onChange={() => onToggleGroup(assignment.assignment_id, group.group_id)}
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-slate-900">{group.student_count} 人疑似同组</span>
                          <span className="text-xs rounded-full bg-slate-100 px-2 py-0.5 text-slate-700">风险 {group.risk_score}</span>
                          <span className="text-xs rounded-full bg-amber-50 px-2 py-0.5 text-amber-700">
                            {group.confidence === 'hard' ? '硬证据' : group.confidence === 'strong' ? '强证据' : '弱证据'}
                          </span>
                        </div>
                        <p className="text-sm text-slate-700 mt-2 break-words">{group.students.join('、')}</p>
                        <div className="mt-3 grid gap-2 md:grid-cols-2">
                          {group.evidence.map((evidence, index) => (
                            <div key={`${evidence.type}-${index}`} className="rounded border border-slate-200 bg-white px-3 py-2">
                              <div className="text-xs font-medium text-slate-900">{evidence.label}</div>
                              <div className="text-xs text-slate-500 mt-1">{evidence.detail}</div>
                            </div>
                          ))}
                        </div>
                        <div className="mt-3 flex flex-wrap gap-2">
                          {group.scores.map((score) => {
                            const studentName = String(score.name).trim();
                            const isExempt = exemptSet.has(studentName);
                            return (
                              <span
                                key={score.name}
                                className={`text-xs rounded px-2 py-1 flex items-center gap-1.5 ${
                                  isExempt ? 'bg-emerald-50 text-emerald-700 border border-emerald-100' : 'bg-slate-100 text-slate-700'
                                }`}
                              >
                                <span>{score.name}: {score.current_score ?? '未批改'}</span>
                                {isExempt ? (
                                  <span className="font-medium">已豁免</span>
                                ) : (
                                  <button
                                    type="button"
                                    className="rounded bg-white px-1.5 py-0.5 text-blue-700 border border-blue-100 hover:bg-blue-50 disabled:text-slate-400 disabled:border-slate-200"
                                    disabled={isSubmitting || isSavingExemptStudents}
                                    onClick={(event) => {
                                      event.preventDefault();
                                      event.stopPropagation();
                                      onAddExemptStudent(studentName);
                                    }}
                                  >
                                    豁免
                                  </button>
                                )}
                              </span>
                            );
                          })}
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </section>
          ))}
        </div>

        <div className="px-5 py-4 border-t border-slate-200 flex items-center justify-end gap-3 bg-white">
          <Button variant="secondary" onClick={onCancel} disabled={isSubmitting}>取消上传</Button>
          <Button variant="ghost" onClick={onSkipPenalty} isLoading={isSubmitting}>
            不扣抄袭分，继续上传
          </Button>
          <Button variant="primary" onClick={onConfirm} isLoading={isSubmitting} disabled={selectedCount === 0}>
            按勾选组上传
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  );
};

const SelectionColumn: React.FC<{
  title: string;
  count: number;
  children: React.ReactNode;
  emptyText?: string;
  selectedCount?: number;
  onSelectAll?: () => void;
  isAllSelected?: boolean;
  showSelectAll?: boolean;
}> = ({ title, count, children, emptyText, selectedCount = 0, onSelectAll, isAllSelected, showSelectAll = false }) => (
  <div className="flex flex-col gb-card h-full overflow-hidden bg-white">
    <div className="px-4 py-3 border-b border-slate-200 flex justify-between items-center bg-slate-50">
      <div className="flex items-center gap-2">
        {showSelectAll ? (
          <input
            type="checkbox"
            className="rounded bg-white border-slate-300 accent-blue-600"
            checked={!!isAllSelected}
            onChange={onSelectAll}
          />
        ) : null}
        <span className="text-xs font-bold text-slate-600 uppercase tracking-wide">{title}</span>
      </div>
      <span className="text-[10px] bg-slate-100 text-slate-600 px-1.5 py-0.5 rounded">
        {showSelectAll ? `${selectedCount}/${count}` : count}
      </span>
    </div>
    <div className="flex-1 overflow-y-auto p-2 space-y-1 custom-scrollbar relative">
      {count === 0 ? (
        <div className="absolute inset-0 flex items-center justify-center text-slate-400 text-xs italic">
          {emptyText || '无数据'}
        </div>
      ) : children}
    </div>
  </div>
);

const SelectionItem: React.FC<{
  title: string;
  subtitle?: string;
  isActive?: boolean;
  isSelected?: boolean;
  statusColor?: string;
  statusBadge?: React.ReactNode;
  reviewBadge?: React.ReactNode;
  rubricBadge?: React.ReactNode;
  onClick: () => void;
  onCheck?: () => void;
  showCheckbox?: boolean;
}> = ({ title, subtitle, isActive, isSelected = false, statusColor, statusBadge, reviewBadge, rubricBadge, onClick, onCheck, showCheckbox = false }) => (
  <div
    className={`
      flex items-center gap-3 p-3 rounded cursor-pointer transition-all border
      ${isActive ? 'bg-blue-50 border-blue-200' : 'bg-white border-transparent hover:bg-slate-50 hover:border-slate-200'}
    `}
    role={showCheckbox ? undefined : 'button'}
    tabIndex={showCheckbox ? undefined : 0}
    onKeyDown={e => {
      if (!showCheckbox && (e.key === 'Enter' || e.key === ' ')) {
        e.preventDefault();
        onClick();
      }
    }}
    onClick={onClick}
  >
    {showCheckbox ? (
      <input
        type="checkbox"
        aria-label={title}
        onClick={e => e.stopPropagation()}
        checked={isSelected}
        onChange={(e) => { e.stopPropagation(); onCheck?.(); }}
        className="w-4 h-4 rounded bg-white border-slate-300 accent-emerald-600 shrink-0"
      />
    ) : null}
    <div className="flex-1 min-w-0">
      <div className={`text-sm font-medium truncate ${isActive ? 'text-blue-700' : 'text-slate-700'}`}>{title}</div>
      {subtitle && <div className={`text-xs truncate mt-0.5 ${statusColor || 'text-slate-500'}`}>{subtitle}</div>}
      {(reviewBadge || rubricBadge) && <div className="mt-1 flex flex-wrap gap-1.5">{reviewBadge}{rubricBadge}</div>}
    </div>
    {statusBadge ? <div className="shrink-0">{statusBadge}</div> : null}
    {isActive && <div className="w-1.5 h-1.5 rounded-full bg-blue-500 shadow-[0_0_8px_rgba(59,130,246,0.35)]"></div>}
  </div>
);
