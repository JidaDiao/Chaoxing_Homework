from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session
from typing import Any, Dict, List, Optional, Set

from .. import crud, schemas, dependencies, models
from ..config_provider import config_provider
from ..services.storage_manager import cache_lock, trim_cache
from ..services.workspaces import child
import tempfile
from ..services.assignment_stats import with_review_counts
from ..services.chaoxing_client import chaoxing_client
from ..services.plagiarism_detector import PlagiarismDetector, keyword_rule
from ..services.task_manager import task_manager
import hashlib
import mimetypes
import os
import json
from pathlib import Path
from urllib.parse import urlparse

import requests

router = APIRouter(
    tags=["CourseCrawl"],
    dependencies=[Depends(dependencies.get_current_user)],
)

IMAGE_PROXY_REFERER = "https://mooc1.chaoxing.com/"
IMAGE_PROXY_TIMEOUT_SECONDS = 15
IMAGE_PROXY_HOST_SUFFIXES = (".chaoxing.com", ".cldisk.com")


def _allowed_review_image_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host:
        return False
    return any(host.endswith(suffix) for suffix in IMAGE_PROXY_HOST_SUFFIXES)


def _review_image_cache_paths(url: str) -> tuple[Path, Path]:
    root = Path(config_provider.get("data_root_dir", "./homework") or "./homework").resolve()
    cache_root = child(root, "_image_cache")
    cache_root.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
        suffix = ".img"
    return child(cache_root, f"{key}{suffix}"), child(cache_root, f"{key}.json")


def _image_content_type(content: bytes, fallback: Optional[str] = None) -> str:
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"GIF87a") or content.startswith(b"GIF89a"):
        return "image/gif"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    if fallback and fallback.startswith("image/"):
        return "image/jpeg" if fallback == "image/jpg" else fallback
    return "application/octet-stream"


def _cached_image_media_type(path: Path, meta_path: Path) -> str:
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        meta = {}
    content_type = meta.get("content_type") if isinstance(meta, dict) else None
    if isinstance(content_type, str) and content_type.startswith("image/"):
        return content_type
    return mimetypes.guess_type(str(path))[0] or "application/octet-stream"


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


@router.post("/chaoxing/session/password", response_model=schemas.SessionStatus)
async def login_with_password(
    payload: schemas.PasswordLoginRequest,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    return await chaoxing_client.login_with_password(
        db,
        user_id=current_user.id,
        username=payload.username,
        password=payload.password,
    )


@router.get("/chaoxing/session/qr", response_model=schemas.QRCodePayload)
async def get_qr_code():
    return await chaoxing_client.start_qr_login()


@router.post("/chaoxing/session/qr/confirm", response_model=schemas.SessionStatus)
async def confirm_qr_login(
    payload: schemas.QRConfirmRequest,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    return await chaoxing_client.confirm_qr_login(db, current_user.id, payload.qr_id)


@router.delete("/chaoxing/session", status_code=status.HTTP_204_NO_CONTENT)
async def logout_session(
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    await chaoxing_client.logout(db, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/courses", response_model=List[schemas.Course])
async def list_courses(
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
    refresh: bool = False,
):
    try:
        return await chaoxing_client.list_courses(db, current_user.id, refresh=refresh)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("/courses/{course_id}/classes", response_model=List[schemas.CourseClass])
async def list_classes(
    course_id: str,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
    refresh: bool = False,
):
    try:
        return await chaoxing_client.list_classes(
            db, current_user.id, course_id, refresh=refresh
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("/classes/{class_id}/assignments", response_model=List[schemas.Assignment])
async def list_assignments(
    class_id: str,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
    refresh: bool = False,
):
    try:
        rows = await chaoxing_client.list_assignments(
            db, current_user.id, class_id, refresh=refresh
        )
        return with_review_counts(db, rows)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("/assignments/{assignment_id}/template")
def download_import_template(
    assignment_id: str,
    db: Session = Depends(dependencies.get_db),
):
    template = crud.get_import_template_by_assignment(db, assignment_id)
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="模板不存在")
    filename = template.filename or f"{assignment_id}.xls"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    content = bytes(template.content) if template.content is not None else b""
    media_type = template.content_type or "application/octet-stream"
    return Response(content=content, media_type=media_type, headers=headers)


@router.post(
    "/assignments/{assignment_id}/upload-template",
    response_model=schemas.UploadTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_import_template(
    assignment_id: str,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    admin_user = os.getenv("ADMIN_USER", "admin")
    if current_user.username != admin_user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可上传")
    assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="作业不存在")
    if assignment.status != "graded":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="仅已批改作业可上传")
    if not assignment.review_url:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="作业链接缺失")
    template = crud.get_import_template_by_assignment(db, assignment_id)
    if not template:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="模板不存在")
    task = await task_manager.start_task("upload", db, assignment_id=assignment_id)
    return schemas.UploadTriggerResponse(
        assignment_id=assignment_id,
        task_id=task.id,
        status=task.status,
    )


@router.post(
    "/assignments/upload-templates",
    response_model=schemas.UploadBatchResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_import_templates(
    payload: schemas.UploadBatchRequest,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    admin_user = os.getenv("ADMIN_USER", "admin")
    if current_user.username != admin_user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可上传")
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


@router.post(
    "/assignments/plagiarism-review",
    response_model=schemas.PlagiarismReviewResponse,
)
def review_plagiarism_groups(
    payload: schemas.PlagiarismReviewRequest,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    admin_user = os.getenv("ADMIN_USER", "admin")
    if current_user.username != admin_user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可查看")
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


@router.get(
    "/assignments/plagiarism-reviews",
    response_model=List[schemas.PlagiarismReviewListItem],
)
def list_plagiarism_reviews(
    limit: int = Query(80, ge=1, le=300),
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    admin_user = os.getenv("ADMIN_USER", "admin")
    if current_user.username != admin_user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可查看")
    reviews = (
        db.query(models.PlagiarismReview)
        .order_by(models.PlagiarismReview.updated_at.desc(), models.PlagiarismReview.created_at.desc())
        .limit(limit)
        .all()
    )
    return [_review_list_item(review) for review in reviews]


@router.get("/assignments/plagiarism-image")
def get_plagiarism_image(
    url: str = Query(..., min_length=1),
):
    if not _allowed_review_image_url(url):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不允许代理该图片地址")

    with cache_lock:
        try:
            cache_path, meta_path = _review_image_cache_paths(url)
        except ValueError as exc:
            raise HTTPException(409, "图片缓存路径不安全") from exc
        if cache_path.exists():
            content = cache_path.read_bytes()
            media_type = _cached_image_media_type(cache_path, meta_path)
            cache_path.touch()
            trim_cache(cache_path.parent.parent)
            return Response(
                content=content, media_type=media_type,
                headers={"Cache-Control": "public, max-age=604800"},
            )

    try:
        response = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Referer": IMAGE_PROXY_REFERER,
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            },
            timeout=IMAGE_PROXY_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"图片下载失败: {exc}") from exc

    content_type = _image_content_type(
        response.content,
        (response.headers.get("content-type") or "").split(";", 1)[0].lower(),
    )
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="远端返回的不是图片")

    with cache_lock:
        with tempfile.TemporaryDirectory(dir=cache_path.parent) as tmp:
            image = Path(tmp) / cache_path.name
            metadata = Path(tmp) / meta_path.name
            image.write_bytes(response.content)
            metadata.write_text(
                json.dumps({"content_type": content_type, "source_url": url}, ensure_ascii=False),
                encoding="utf-8",
            )
            image.replace(cache_path)
            metadata.replace(meta_path)
        trim_cache(cache_path.parent.parent)
    return Response(
        content=response.content,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=604800"},
    )


@router.get(
    "/assignments/plagiarism-review/{review_id}",
    response_model=schemas.PlagiarismReviewDetailResponse,
)
def get_plagiarism_review_detail(
    review_id: str,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    admin_user = os.getenv("ADMIN_USER", "admin")
    if current_user.username != admin_user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可查看")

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


@router.post(
    "/assignments/plagiarism-review/{review_id}/decision",
    response_model=schemas.PlagiarismReviewDecisionResponse,
)
def save_plagiarism_review_decision(
    review_id: str,
    payload: schemas.PlagiarismReviewDecisionRequest,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    admin_user = os.getenv("ADMIN_USER", "admin")
    if current_user.username != admin_user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可保存")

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


@router.post("/chaoxing/refresh", response_model=schemas.ChaoxingRefreshStatus)
async def refresh_chaoxing_data(
    current_user=Depends(dependencies.get_current_user),
):
    return await chaoxing_client.start_refresh(current_user.id)


@router.get("/chaoxing/refresh", response_model=schemas.ChaoxingRefreshStatus)
async def get_refresh_status(
    current_user=Depends(dependencies.get_current_user),
):
    return chaoxing_client.get_refresh_state(current_user.id)


@router.get("/crawl/jobs", response_model=List[schemas.CrawlJob])
def list_crawl_jobs(db: Session = Depends(dependencies.get_db)):
    return crud.list_crawl_jobs(db)


@router.post("/crawl/jobs", response_model=schemas.CrawlJob, status_code=status.HTTP_201_CREATED)
async def create_crawl_job(
    payload: schemas.CrawlJobCreate,
    db: Session = Depends(dependencies.get_db),
    current_user=Depends(dependencies.get_current_user),
):
    try:
        return await task_manager.start_crawl_job(payload.selection, current_user.id, db)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


@router.get("/crawl/jobs/{job_id}", response_model=schemas.CrawlJob)
def get_crawl_job(job_id: str, db: Session = Depends(dependencies.get_db)):
    job = crud.get_crawl_job(db, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return job


@router.get("/crawl/jobs/{job_id}/progress", response_model=schemas.CrawlJobProgress)
def get_crawl_job_progress(job_id: str, db: Session = Depends(dependencies.get_db)):
    job = crud.get_crawl_job(db, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    items = crud.list_crawl_job_items(db, job_id)
    total = len(items)
    completed = 0
    failed = 0
    running = 0
    pending = 0
    for item in items:
        if item.status == "success":
            completed += 1
        elif item.status == "failed":
            failed += 1
        elif item.status == "running":
            running += 1
        else:
            pending += 1
    done = completed + failed
    percent = (done / total * 100) if total else 0.0
    return schemas.CrawlJobProgress(
        job_id=job_id,
        total=total,
        completed=completed,
        failed=failed,
        running=running,
        pending=pending,
        percent=round(percent, 2),
    )


@router.get("/crawl/jobs/{job_id}/items", response_model=List[schemas.CrawlJobItem])
def list_crawl_job_items(job_id: str, db: Session = Depends(dependencies.get_db)):
    job = crud.get_crawl_job(db, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return crud.list_crawl_job_items(db, job_id)
