import type { CommonPattern, Precheck, QuestionRubric, RubricResponse, RubricUpdate } from '../types';

export const rounded = (value: number) => Number(value.toFixed(2));
export const percent = (value: number) => `${rounded(value * 100)}%`;

export function differences(current: Precheck, source: Precheck) {
  // Fingerprints match by position, but question keys may differ across classes.
  return current.question_order.flatMap((qid, i) => {
    const here = current.questions[qid];
    const there = source.questions[source.question_order[i]];
    if (!here || !there) return [];
    return (['blank_rate', 'image_only_rate'] as const).map(metric => ({
      qid, label: metric === 'blank_rate' ? '空白率' : '仅交截图',
      from: percent(there[metric]), to: percent(here[metric]),
      delta: rounded(Math.abs(here[metric] - there[metric]) * 100),
    }));
  }).filter(d => d.delta > 0).sort((a, b) => b.delta - a.delta);
}

export function ruleError(text: string) {
  const vague = text.match(/酌情|左右|适当|视情况|大致|基本/);
  if (!text.trim()) return '请填写规则内容';
  return vague ? `含模糊措辞「${vague[0]}」，请改成可判定的条件` : '';
}

export function validateQuestion(q: QuestionRubric) {
  const sum = q.items.reduce((total, row) => total + (Number.isFinite(row.points) ? row.points : 0), 0);
  const diff = sum - q.max_score;
  const errors: Record<string, string> = {};
  if (q.grading_mode === 'standard') {
    q.items.forEach(({ description, points }, i) => {
      const error = description.trim() ? ruleError(description) : '请填写得分项描述';
      if (error) errors['description' + i] = error;
      if (!Number.isFinite(points) || points < 0 || (!points && q.max_score > 0)) errors['points' + i] = '分值需大于 0';
    });
    for (const field of ['accepted_variants', 'deduction_rules'] as const) {
      q[field].forEach((text, i) => {
        const error = ruleError(text);
        if (error) errors[field + i] = error;
      });
    }
    if (Math.abs(diff) > 0.01 + Number.EPSILON * Math.max(sum, q.max_score)) {
      errors.sum = `分项合计 ${rounded(sum)} / ${q.max_score} · ${diff > 0 ? '超' : '差'} ${rounded(Math.abs(diff))} 分`;
    }
  }
  return { sum: rounded(sum), errors };
}

export const isOral = (p: CommonPattern) => p.type === 'suspected_oral_rule';
export const isExemption = (p: CommonPattern) => isOral(p) && !p.id.startsWith('scan:image:');

export function decide(draft: RubricResponse, pattern: CommonPattern, decision: CommonPattern['decision']) {
  const { qid, suggestion, type } = pattern;
  const questions = draft.rubric.questions;
  const q = { ...questions[qid] };
  const accepted = decision === 'accepted';
  let question_notes = draft.question_notes;
  if (isExemption(pattern)) {
    q.grading_mode = accepted ? 'skipped_full_credit' : 'standard';
  } else if (type === 'stem_ref_conflict') {
    const note = question_notes[qid] || '';
    const line = pattern.id.startsWith('scan:conflict:') ? pattern.description + '，' + suggestion : suggestion;
    if (accepted && !note.split('\n').includes(line)) {
      question_notes = { ...question_notes, [qid]: [note, line].filter(Boolean).join('\n') };
    } else if (!accepted && pattern.decision === 'accepted') {
      question_notes = { ...question_notes, [qid]: note.split('\n').filter(v => v !== line).join('\n') };
    }
  } else {
    const field = type === 'common_mistake' ? 'deduction_rules' : 'accepted_variants';
    const value = pattern.id.startsWith('scan:image:') ? '接受截图作答' : suggestion;
    if (accepted && !q[field].includes(value)) q[field] = [...q[field], value];
    if (!accepted && pattern.decision === 'accepted') q[field] = q[field].filter(v => v !== value);
  }
  return {
    ...draft, question_notes,
    rubric: { questions: { ...questions, [qid]: q } },
    common_patterns: draft.common_patterns.map(p => p.id === pattern.id ? { ...p, decision } : p),
  };
}

export function updateBody(draft: RubricResponse, saved: RubricResponse, regenerate: boolean): RubricUpdate {
  const changed = draft.common_patterns.filter((p, i) => p.decision !== saved.common_patterns[i].decision);
  const body = {
    expected_updated_at: saved.updated_at, teacher_note: draft.teacher_note, question_notes: draft.question_notes,
    accept_patterns: changed.filter(p => p.decision === 'accepted').map(p => p.id),
    reject_patterns: changed.filter(p => p.decision === 'rejected').map(p => p.id),
  };
  if (regenerate) return { ...body, regenerate: true };
  // The service checks hidden items too. Never send invalid edits for skipped questions.
  const questions = Object.fromEntries(Object.entries(draft.rubric.questions).map(([key, q]) => {
    if (q.grading_mode !== 'standard' && Object.keys(validateQuestion({ ...q, grading_mode: 'standard' }).errors).length) {
      return [key, { ...saved.rubric.questions[key], grading_mode: q.grading_mode }];
    }
    return [key, q];
  }));
  return { ...body, rubric: { questions } };
}
