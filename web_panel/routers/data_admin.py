from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from core.homework import attachment_info, student_info
from .. import crud, schemas, dependencies, models

router = APIRouter(
    prefix="/data",
    tags=["DataAdmin"],
    dependencies=[Depends(dependencies.get_current_user)],
)


def _load_assignment_payload(db: Session, assignment_id: str) -> tuple[models.CrawlResult, Dict[str, object]]:
    result = crud.get_latest_crawl_result_by_assignment(db, assignment_id)
    if not result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="作业数据不存在")
    try:
        payload = json.loads(result.payload_json)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if not isinstance(payload, dict):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="作业数据格式异常")
    return result, payload


@router.get("/courses", response_model=List[schemas.Course])
def list_courses(db: Session = Depends(dependencies.get_db)):
    return crud.list_courses_with_results(db)


@router.patch("/courses/{course_id}", response_model=schemas.Course)
def update_course(
    course_id: str,
    payload: schemas.CourseUpdate,
    db: Session = Depends(dependencies.get_db),
):
    course = crud.update_course(db, course_id, name=payload.name, course_url=payload.course_url)
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="课程不存在")
    return course


@router.delete("/courses/{course_id}")
def delete_course(course_id: str, db: Session = Depends(dependencies.get_db)):
    if not crud.delete_course_tree(db, course_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="课程不存在")
    return {"ok": True}


@router.get("/courses/{course_id}/classes", response_model=List[schemas.CourseClass])
def list_classes(course_id: str, db: Session = Depends(dependencies.get_db)):
    return crud.list_classes_with_results(db, course_id)


@router.get("/classes/{class_id}", response_model=schemas.CourseClass)
def get_class(class_id: str, db: Session = Depends(dependencies.get_db)):
    class_item = crud.get_class(db, class_id)
    if not class_item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="班级不存在")
    return class_item


@router.patch("/classes/{class_id}", response_model=schemas.CourseClass)
def update_class(
    class_id: str,
    payload: schemas.CourseClassUpdate,
    db: Session = Depends(dependencies.get_db),
):
    class_item = crud.update_class(db, class_id, name=payload.name)
    if not class_item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="班级不存在")
    return class_item


@router.delete("/classes/{class_id}")
def delete_class(class_id: str, db: Session = Depends(dependencies.get_db)):
    if not crud.delete_class_tree(db, class_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="班级不存在")
    return {"ok": True}


@router.get("/classes/{class_id}/assignments", response_model=List[schemas.Assignment])
def list_assignments(class_id: str, db: Session = Depends(dependencies.get_db)):
    assignments = crud.list_assignments_with_results(db, class_id)
    if not assignments:
        return []
    result = models.CrawlResult
    latest = (db.query(result.id)
              .filter(result.assignment_id == models.Assignment.id)
              .order_by(result.fetched_at.desc(), result.id.desc())
              .correlate(models.Assignment).limit(1).scalar_subquery())
    rows = (db.query(models.Assignment.id, result.payload_json)
            .join(result, result.id == latest).filter(models.Assignment.class_id == class_id))
    counts = {}
    for assignment_id, raw in rows:
        try:
            payload = json.loads(raw)
        except ValueError:
            continue
        if isinstance(payload, dict) and isinstance(payload.get("学生回答"), dict):
            infos = (student_info(payload, name) for name in payload["学生回答"])
            counts[assignment_id] = sum(i["needs_manual_review"] and i["has_attachment"] for i in infos)
    output = []
    for row in assignments:
        item = schemas.Assignment.model_validate(row)
        item.manual_review_count = counts.get(row.id, 0)
        item.has_attachment_manual_review = item.manual_review_count > 0
        output.append(item)
    return output


@router.get("/assignments/{assignment_id}", response_model=schemas.Assignment)
def get_assignment(assignment_id: str, db: Session = Depends(dependencies.get_db)):
    assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="作业不存在")
    return assignment


@router.patch("/assignments/{assignment_id}", response_model=schemas.Assignment)
def update_assignment(
    assignment_id: str,
    payload: schemas.AssignmentUpdate,
    db: Session = Depends(dependencies.get_db),
):
    assignment = crud.update_assignment(
        db,
        assignment_id,
        title=payload.title,
        status=payload.status,
        due_at=payload.due_at,
        review_url=payload.review_url,
        pending_count=payload.pending_count,
    )
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="作业不存在")
    return assignment


@router.delete("/assignments/{assignment_id}")
def delete_assignment(assignment_id: str, db: Session = Depends(dependencies.get_db)):
    if not crud.delete_assignment_tree(db, assignment_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="作业不存在")
    return {"ok": True}


@router.get("/assignments/{assignment_id}/payload", response_model=schemas.AssignmentPayload)
def get_assignment_payload(assignment_id: str, db: Session = Depends(dependencies.get_db)):
    _result, payload = _load_assignment_payload(db, assignment_id)
    return schemas.AssignmentPayload(payload=payload)


@router.put("/assignments/{assignment_id}/payload", response_model=schemas.AssignmentPayload)
def update_assignment_payload(
    assignment_id: str,
    payload: schemas.AssignmentPayload,
    db: Session = Depends(dependencies.get_db),
):
    result, _existing = _load_assignment_payload(db, assignment_id)
    result.payload_json = json.dumps(payload.payload, ensure_ascii=False)
    result.content_hash = hashlib.sha1(result.payload_json.encode("utf-8")).hexdigest()
    student_count = 0
    answers = payload.payload.get("学生回答") if isinstance(payload.payload, dict) else None
    if isinstance(answers, dict):
        student_count = len(answers)
    result.summary = f"{student_count} students"
    result.fetched_at = datetime.utcnow()
    db.commit()
    return schemas.AssignmentPayload(payload=payload.payload)


@router.get("/assignments/{assignment_id}/students", response_model=List[schemas.StudentSummary])
def list_students(assignment_id: str, db: Session = Depends(dependencies.get_db)):
    _result, payload = _load_assignment_payload(db, assignment_id)
    answers = payload.get("学生回答") or {}
    if not isinstance(answers, dict):
        return []
    output = []
    for name, answer in answers.items():
        answer_count = len(answer) if isinstance(answer, dict) else 0
        info = student_info(payload, name)
        info["attachment_count"] = len(info.pop("attachments"))
        output.append(schemas.StudentSummary(name=name, answer_count=answer_count, **info))
    return output


@router.get(
    "/assignments/{assignment_id}/students/{student_name}",
    response_model=schemas.StudentDetail,
)
def get_student_detail(assignment_id: str, student_name: str, db: Session = Depends(dependencies.get_db)):
    _result, payload = _load_assignment_payload(db, assignment_id)
    answers = payload.get("学生回答") or {}
    if not isinstance(answers, dict) or student_name not in answers:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="学生不存在")
    return schemas.StudentDetail(name=student_name, answers=answers[student_name], **student_info(payload, student_name))


@router.put(
    "/assignments/{assignment_id}/students/{student_name}",
    response_model=schemas.StudentDetail,
)
def update_student(
    assignment_id: str,
    student_name: str,
    payload: schemas.StudentUpdate,
    db: Session = Depends(dependencies.get_db),
):
    result, data = _load_assignment_payload(db, assignment_id)
    answers = data.get("学生回答") or {}
    if not isinstance(answers, dict) or student_name not in answers:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="学生不存在")
    target_name = payload.name or student_name
    if target_name != student_name:
        if target_name in answers:
            raise HTTPException(status_code=409, detail="学生已存在")
        meta = data.get("student_meta") or {}
        if student_name in meta:
            meta[target_name] = {**meta.pop(student_name), "name": target_name}
        answers.pop(student_name, None)
    info = attachment_info(payload.answers)
    meta = data.setdefault("student_meta", {}).setdefault(target_name, {})
    meta.update(has_attachment=info["has_attachment"], needs_manual_review=info["needs_manual_review"])
    meta.pop("grading_review", None)
    answers[target_name] = payload.answers
    data["学生回答"] = answers
    result.payload_json = json.dumps(data, ensure_ascii=False)
    result.content_hash = hashlib.sha1(result.payload_json.encode("utf-8")).hexdigest()
    result.summary = f"{len(answers)} students"
    result.fetched_at = datetime.utcnow()
    db.commit()
    return schemas.StudentDetail(name=target_name, answers=answers[target_name], **student_info(data, target_name))


@router.delete("/assignments/{assignment_id}/students/{student_name}")
def delete_student(assignment_id: str, student_name: str, db: Session = Depends(dependencies.get_db)):
    result, data = _load_assignment_payload(db, assignment_id)
    answers = data.get("学生回答") or {}
    if not isinstance(answers, dict) or student_name not in answers:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="学生不存在")
    answers.pop(student_name, None)
    (data.get("student_meta") or {}).pop(student_name, None)
    data["学生回答"] = answers
    result.payload_json = json.dumps(data, ensure_ascii=False)
    result.content_hash = hashlib.sha1(result.payload_json.encode("utf-8")).hexdigest()
    result.summary = f"{len(answers)} students"
    result.fetched_at = datetime.utcnow()
    db.commit()
    return {"ok": True}
