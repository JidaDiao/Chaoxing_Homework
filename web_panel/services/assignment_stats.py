"""Use the same latest answer and review flags on every assignment surface."""

import json

from sqlalchemy import func, select

from core.homework import student_info
from .. import models, schemas


def latest_results(db, assignment_ids=None, *, questions_only=False):
    result = models.CrawlResult
    query = select(
        result.id,
        func.row_number()
        .over(
            partition_by=result.assignment_id,
            order_by=(result.fetched_at.desc(), result.id.desc()),
        )
        .label("position"),
    )
    if assignment_ids is not None:
        query = query.where(result.assignment_id.in_(assignment_ids))
    ranked = query.subquery()
    column = result.payload_json
    if questions_only:
        # Return only stems and limits to the badge endpoint, never entire class submissions.
        from sqlalchemy import case
        column = case((func.json_valid(column), func.json_extract(column, '$."题目"')), else_=None)
    rows = (
        db.query(result.assignment_id, column)
        .join(ranked, result.id == ranked.c.id)
        .filter(ranked.c.position == 1)
    )
    for key, raw in rows.yield_per(16):
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            payload = {}
        payload = payload if isinstance(payload, dict) else {}
        yield key, {"题目": payload} if questions_only else payload


def review_counts(payload):
    count = 0
    attachment = False
    answers = payload.get("学生回答")
    if isinstance(answers, dict):
        meta = payload.get("student_meta")
        if not isinstance(meta, dict):
            meta = {}
        for name in answers:
            if name in meta and not isinstance(meta[name], dict):
                continue
            info = student_info({"学生回答": answers, "student_meta": meta}, name)
            if info["needs_manual_review"]:
                count += 1
                attachment |= info["has_attachment"]
    return count, attachment


def with_review_counts(db, assignments):
    rows = [schemas.Assignment.model_validate(item) for item in assignments]
    by_id = {item.id: item for item in rows}
    if rows:
        for key, payload in latest_results(db, list(by_id)):
            row = by_id[key]
            row.manual_review_count, row.has_attachment_manual_review = review_counts(payload)
    return rows
