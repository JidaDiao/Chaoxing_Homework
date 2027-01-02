import math
from dataclasses import dataclass
from typing import Any, Iterable, Set


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    error: str = ""


def validate_prepare_payload(payload: Any, expected_ids: Iterable[str], maximum=100) -> ValidationResult:
    if not isinstance(payload, dict):
        return ValidationResult(False, "payload must be a dict")
    if set(payload.keys()) != {"grading_standard", "student_scores"}:
        return ValidationResult(False, "payload must contain only grading_standard and student_scores")
    grading_standard = payload.get("grading_standard")
    if not isinstance(grading_standard, str) or not grading_standard.strip():
        return ValidationResult(False, "grading_standard must be a non-empty string")
    return _validate_student_scores(payload.get("student_scores"), expected_ids, maximum)


def validate_standard_payload(payload: Any) -> ValidationResult:
    if not isinstance(payload, dict):
        return ValidationResult(False, "payload must be a dict")
    if set(payload.keys()) != {"grading_standard"}:
        return ValidationResult(False, "payload must contain only grading_standard")
    grading_standard = payload.get("grading_standard")
    if not isinstance(grading_standard, str) or not grading_standard.strip():
        return ValidationResult(False, "grading_standard must be a non-empty string")
    return ValidationResult(True, "")


def validate_grade_payload(payload: Any, expected_ids: Iterable[str], maximum=100) -> ValidationResult:
    if not isinstance(payload, dict):
        return ValidationResult(False, "payload must be a dict")
    if set(payload.keys()) != {"student_scores"}:
        return ValidationResult(False, "payload must contain only student_scores")
    return _validate_student_scores(payload.get("student_scores"), expected_ids, maximum)


def _validate_student_scores(student_scores: Any, expected_ids: Iterable[str], maximum=100) -> ValidationResult:
    if not isinstance(student_scores, dict):
        return ValidationResult(False, "student_scores must be a dict")

    expected_set: Set[str] = {str(item) for item in expected_ids}
    actual_set: Set[str] = {str(item) for item in student_scores.keys()}
    if expected_set != actual_set:
        missing = expected_set - actual_set
        extra = actual_set - expected_set
        return ValidationResult(
            False,
            f"student_scores keys mismatch: missing={sorted(missing)}, extra={sorted(extra)}",
        )

    for student_id, detail in student_scores.items():
        if not isinstance(detail, dict):
            return ValidationResult(False, f"student_scores[{student_id}] must be an object")
        if set(detail.keys()) != {"score", "scoring_criteria"}:
            return ValidationResult(False, f"student_scores[{student_id}] must contain only score and scoring_criteria")

        score = detail.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            return ValidationResult(False, f"student_scores[{student_id}].score must be a number")
        if not math.isfinite(score) or score < 0 or score > maximum:
            return ValidationResult(False, f"student_scores[{student_id}].score out of range")

        criteria = detail.get("scoring_criteria")
        if not isinstance(criteria, str):
            return ValidationResult(False, f"student_scores[{student_id}].scoring_criteria must be a string")

    return ValidationResult(True, "")


def validate_questions(questions, limits):
    if not isinstance(questions, dict) or questions.keys() != limits.keys():
        raise ValueError("小题缺失或多余")
    for key, maximum in limits.items():
        item = questions[key]
        if not isinstance(item, dict) or item.keys() != {"score", "matched_items", "deductions", "reason"}:
            raise ValueError("小题字段错误")
        score = item["score"]
        if type(score) not in (int, float) or not 0 <= score <= maximum:
            raise ValueError("小题分数越界")
        if not isinstance(item["reason"], str) or not item["reason"].strip():
            raise ValueError("缺少理由")
        for field in ("matched_items", "deductions"):
            if not isinstance(item[field], list) or not all(isinstance(s, str) for s in item[field]):
                raise ValueError("命中项和扣分项必须为字符串列表")
    return questions


def validate_question_batch(payload, requests):
    rows = payload.get("student_scores") if isinstance(payload, dict) else None
    if not isinstance(rows, dict) or rows.keys() != requests.keys():
        raise ValueError("学生名单不符")
    return {
        name: validate_questions(rows[name].get("questions") if isinstance(rows[name], dict) else None, limits)
        for name, limits in requests.items()
    }


def summarize_questions(questions, rubric):
    from decimal import Decimal

    validate_questions(questions, rubric.limits())
    details = {}
    earned = available = total = Decimal(0)
    comments = []
    for key, rule in rubric.questions.items():
        item = questions[key]
        maximum = Decimal(str(rule.max_score))
        total += maximum
        if rule.grading_mode != "skipped_redistribute":
            available += maximum
            earned += Decimal(str(item["score"]))
        details[key] = {**item, "max_score": rule.max_score, "grading_mode": rule.grading_mode}
        comments.append(f"{key} {item['score']:g}/{rule.max_score:g} {item['reason']}")
    if available != total:
        earned = (earned * total / available).quantize(Decimal("0.000001"))
        comments.append(f"免做题按其余题分值比例重分配，折合 {float(earned):g} 分")
    return float(earned), "\n".join(comments), details
