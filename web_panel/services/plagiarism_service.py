"""Plagiarism review queries, evidence and decisions shared by HTTP and cx."""
import json
from typing import Any, Dict, List, Optional, Set

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .. import crud, models, schemas
from .plagiarism_detector import PlagiarismDetector, keyword_rule
from .task_manager import task_manager

def _review_assignment_key(assignment_ids: List[str]) -> str:
    return json.dumps(sorted({str(item) for item in assignment_ids if str(item)}), ensure_ascii=False)


def _load_review_decision(review: Optional[models.PlagiarismReview]) -> Optional[dict[str, Any]]:
    if not review or not review.decision_json:
        return None
    try:
        decision = json.loads(review.decision_json)
    except Exception:
        return None
    return decision if isinstance(decision, dict) else None


def _load_review_assignments(review: Optional[models.PlagiarismReview]) -> Optional[List[dict[str, Any]]]:
    if not review or not review.review_json:
        return None
    try:
        payload = json.loads(review.review_json)
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    assignments = payload.get("assignments")
    return assignments if isinstance(assignments, list) else None


def _latest_review_record(
    db: Session,
    assignment_ids: List[str],
    image_similarity: bool,
) -> Optional[models.PlagiarismReview]:
    return (
        db.query(models.PlagiarismReview)
        .filter(models.PlagiarismReview.assignment_ids_json == _review_assignment_key(assignment_ids))
        .filter(models.PlagiarismReview.image_similarity == bool(image_similarity))
        .order_by(models.PlagiarismReview.updated_at.desc(), models.PlagiarismReview.created_at.desc())
        .first()
    )


def _latest_review_decision(
    db: Session,
    assignment_ids: List[str],
    image_similarity: bool,
) -> Optional[dict[str, Any]]:
    review = (
        db.query(models.PlagiarismReview)
        .filter(models.PlagiarismReview.assignment_ids_json == _review_assignment_key(assignment_ids))
        .filter(models.PlagiarismReview.image_similarity == bool(image_similarity))
        .filter(models.PlagiarismReview.decision_json.isnot(None))
        .order_by(models.PlagiarismReview.updated_at.desc(), models.PlagiarismReview.created_at.desc())
        .first()
    )
    return _load_review_decision(review)


def _review_assignment_ids(review: models.PlagiarismReview) -> List[str]:
    try:
        values = json.loads(review.assignment_ids_json)
    except Exception:
        values = []
    return [str(item) for item in values] if isinstance(values, list) else []


def _score_map(review_assignment: dict[str, Any]) -> Dict[str, dict[str, Any]]:
    score_by_name: Dict[str, dict[str, Any]] = {}

    def add_scores(values: Any) -> None:
        if not isinstance(values, list):
            return
        for item in values:
            if isinstance(item, dict) and item.get("name"):
                score_by_name[str(item["name"])] = item

    add_scores(review_assignment.get("scores"))
    groups = review_assignment.get("groups")
    if isinstance(groups, list):
        for group in groups:
            if isinstance(group, dict):
                add_scores(group.get("scores"))
    return score_by_name


def _group_student_names(review_assignment: dict[str, Any]) -> Set[str]:
    names: Set[str] = set()
    groups = review_assignment.get("groups")
    if isinstance(groups, list):
        for group in groups:
            if not isinstance(group, dict):
                continue
            students = group.get("students")
            if isinstance(students, list):
                names.update(str(name) for name in students if str(name).strip())
    flags = review_assignment.get("individual_flags")
    if isinstance(flags, list):
        for item in flags:
            if isinstance(item, dict) and item.get("name"):
                names.add(str(item["name"]))
    return names


def _student_submissions(
    db: Session,
    assignment_id: str,
    review_assignment: dict[str, Any],
) -> List[dict[str, Any]]:
    crawl_result = crud.get_latest_crawl_result_by_assignment(db, assignment_id)
    if not crawl_result:
        return []
    try:
        payload = json.loads(crawl_result.payload_json)
    except Exception:
        payload = {}
    students_payload = payload.get("学生回答") if isinstance(payload, dict) else {}
    if not isinstance(students_payload, dict):
        students_payload = {}

    score_by_name = _score_map(review_assignment)
    names = sorted(_group_student_names(review_assignment))
    submissions: List[dict[str, Any]] = []
    for name in names:
        raw_answers = students_payload.get(name)
        answer_map = raw_answers if isinstance(raw_answers, dict) else {}
        answers: List[dict[str, Any]] = []
        for question_id in sorted(answer_map.keys()):
            raw_answer = answer_map.get(question_id)
            if not isinstance(raw_answer, dict):
                raw_answer = {}
            text_parts = [str(part or "") for part in raw_answer.get("text") or []]
            images = [str(url) for url in raw_answer.get("images") or [] if url]
            answers.append(
                {
                    "question_id": str(question_id),
                    "text": text_parts,
                    "images": images,
                }
            )
        meta = score_by_name.get(name, {})
        submissions.append(
            {
                "name": name,
                "current_score": meta.get("current_score"),
                "empty_answer_count": meta.get("empty_answer_count") or 0,
                "hard_flags": meta.get("hard_flags") or [],
                "image_count": meta.get("image_count") or sum(len(item["images"]) for item in answers),
                "answers": answers,
            }
        )
    return submissions


def _review_list_item(review: models.PlagiarismReview) -> dict[str, Any]:
    assignments = _load_review_assignments(review) or []
    assignment_titles = [
        str(item.get("assignment_title") or item.get("assignment_id"))
        for item in assignments
        if isinstance(item, dict)
    ]
    group_count = 0
    flagged_students: Set[str] = set()
    for assignment in assignments:
        if not isinstance(assignment, dict):
            continue
        groups = assignment.get("groups")
        if isinstance(groups, list):
            group_count += len(groups)
            for group in groups:
                if isinstance(group, dict) and isinstance(group.get("students"), list):
                    flagged_students.update(str(name) for name in group["students"] if str(name).strip())
    decision = _load_review_decision(review) or {}
    selected_groups = decision.get("selected_group_keys") if isinstance(decision, dict) else []
    return {
        "id": review.id,
        "assignment_ids": _review_assignment_ids(review),
        "assignment_titles": assignment_titles,
        "assignment_count": len(assignments) or len(_review_assignment_ids(review)),
        "group_count": group_count,
        "flagged_student_count": len(flagged_students),
        "selected_group_count": len(selected_groups) if isinstance(selected_groups, list) else 0,
        "image_similarity": bool(review.image_similarity),
        "status": review.status,
        "upload_task_id": review.upload_task_id,
        "created_at": review.created_at,
        "updated_at": review.updated_at,
    }


def review_plagiarism_groups(payload, db):
    if not payload.assignment_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="未选择作业")

    assignment_ids = list(dict.fromkeys(payload.assignment_ids))
    rules = {key: (payload.assignment_required_keywords or {}).get(key, payload.required_keywords) or []
             for key in assignment_ids}
    try:
        for values in rules.values():
            for rule in values:
                keyword_rule(rule)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    cache_rules = {key: values for key, values in rules.items() if values}
    if not payload.force_refresh:
        cached_review = _latest_review_record(db, assignment_ids, payload.image_similarity)
        cached_assignments = _load_review_assignments(cached_review)
        if (cached_review and cached_assignments is not None
                and json.loads(cached_review.review_json).get("rules", {}) == cache_rules):
            return schemas.PlagiarismReviewResponse(
                review_id=cached_review.id,
                assignments=cached_assignments,
                saved_decision=_load_review_decision(cached_review)
                or _latest_review_decision(db, assignment_ids, payload.image_similarity),
            )

    detector = PlagiarismDetector()
    reviews = []
    for assignment_id in assignment_ids:
        assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
        if not assignment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"作业不存在: {assignment_id}")
        crawl_result = crud.get_latest_crawl_result_by_assignment(db, assignment_id)
        if not crawl_result:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"缺少爬取结果: {assignment_id}")
        try:
            assignment_payload = json.loads(crawl_result.payload_json)
        except Exception:
            assignment_payload = {}
        scores = task_manager._load_latest_scores(assignment_id, db)
        reviews.append(
            detector.build_review(
                assignment_id=assignment_id,
                assignment_title=assignment.title,
                payload=assignment_payload if isinstance(assignment_payload, dict) else {},
                scores=scores,
                image_similarity=payload.image_similarity,
                required_keywords=rules[assignment_id],
            )
        )

    saved_decision = _latest_review_decision(db, assignment_ids, payload.image_similarity)
    review_record = models.PlagiarismReview(
        assignment_ids_json=_review_assignment_key(assignment_ids),
        image_similarity=bool(payload.image_similarity),
        review_json=json.dumps({"assignments": reviews, "rules": cache_rules}, ensure_ascii=False),
        decision_json=json.dumps(saved_decision, ensure_ascii=False) if saved_decision else None,
        status="draft",
    )
    db.add(review_record)
    db.commit()
    db.refresh(review_record)

    return schemas.PlagiarismReviewResponse(
        review_id=review_record.id,
        assignments=reviews,
        saved_decision=saved_decision,
    )


def list_plagiarism_reviews(limit, db):
    reviews = (
        db.query(models.PlagiarismReview)
        .order_by(models.PlagiarismReview.updated_at.desc(), models.PlagiarismReview.created_at.desc())
        .limit(limit)
        .all()
    )
    return [_review_list_item(review) for review in reviews]


def get_plagiarism_review_detail(review_id, db):
    review = db.query(models.PlagiarismReview).filter(models.PlagiarismReview.id == review_id).first()
    if not review:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="复核记录不存在")

    assignments = _load_review_assignments(review) or []
    comparison_assignments: List[dict[str, Any]] = []
    for assignment in assignments:
        if not isinstance(assignment, dict):
            continue
        assignment_id = str(assignment.get("assignment_id") or "")
        item = dict(assignment)
        item["students"] = _student_submissions(db, assignment_id, assignment)
        comparison_assignments.append(item)

    return schemas.PlagiarismReviewDetailResponse(
        review_id=review.id,
        assignment_ids=_review_assignment_ids(review),
        image_similarity=bool(review.image_similarity),
        status=review.status,
        upload_task_id=review.upload_task_id,
        created_at=review.created_at,
        updated_at=review.updated_at,
        saved_decision=_load_review_decision(review),
        assignments=comparison_assignments,
    )


def save_plagiarism_review_decision(review_id, payload, db):
    review = db.query(models.PlagiarismReview).filter(models.PlagiarismReview.id == review_id).first()
    if not review:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="复核记录不存在")

    decision = {
        "selected_group_keys": payload.selected_group_keys,
        "plagiarism_penalties": payload.plagiarism_penalties,
        "penalty_mode": payload.penalty_mode,
        "penalty_amount": payload.penalty_amount,
    }
    review.decision_json = json.dumps(decision, ensure_ascii=False)
    review.status = payload.status or "draft"
    db.commit()
    db.refresh(review)
    return schemas.PlagiarismReviewDecisionResponse(
        review_id=review.id,
        status=review.status,
        updated_at=review.updated_at,
    )


async def submit_upload(payload, db):
    if not payload.assignment_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="未选择作业")

    assignment_ids = list(dict.fromkeys(payload.assignment_ids))
    assignments = (
        db.query(models.Assignment)
        .filter(models.Assignment.id.in_(assignment_ids))
        .all()
    )
    found_ids = {assignment.id for assignment in assignments}
    missing_ids = [assignment_id for assignment_id in assignment_ids if assignment_id not in found_ids]
    if missing_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"作业不存在: {', '.join(missing_ids)}",
        )

    invalid_ids = [assignment.id for assignment in assignments if assignment.status != "graded"]
    if invalid_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"包含未批改作业: {', '.join(invalid_ids)}",
        )

    missing_links = [assignment.id for assignment in assignments if not assignment.review_url]
    if missing_links:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"作业链接缺失: {', '.join(missing_links)}",
        )

    missing_templates = []
    for assignment in assignments:
        if not crud.get_import_template_by_assignment(db, assignment.id):
            missing_templates.append(assignment.id)
    if missing_templates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"模板不存在: {', '.join(missing_templates)}",
        )

    task_payload = {
        "assignment_ids": assignment_ids,
        "plagiarism_penalties": payload.plagiarism_penalties or {},
    }
    task = await task_manager.start_task(
        "upload",
        db,
        assignment_id=json.dumps(task_payload, ensure_ascii=False),
    )
    if payload.plagiarism_review_id:
        review = (
            db.query(models.PlagiarismReview)
            .filter(models.PlagiarismReview.id == payload.plagiarism_review_id)
            .first()
        )
        if review:
            review.upload_task_id = task.id
            if review.status == "draft":
                review.status = "submitted"
            db.commit()
    return schemas.UploadBatchResponse(
        task_id=task.id,
        status=task.status,
        total=len(assignment_ids),
    )


