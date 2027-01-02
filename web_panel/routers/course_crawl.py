from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session
from typing import List, Optional

from .. import crud, schemas, dependencies, models
from ..config_provider import config_provider
from ..services.storage_manager import cache_lock, trim_cache
from ..services.workspaces import child
import tempfile
from ..services.assignment_stats import with_review_counts
from ..services.chaoxing_client import chaoxing_client
from ..services import plagiarism_service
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
    return await plagiarism_service.submit_upload(payload, db)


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
    return plagiarism_service.review_plagiarism_groups(payload, db)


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
    return plagiarism_service.list_plagiarism_reviews(limit, db)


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

    return plagiarism_service.get_plagiarism_review_detail(review_id, db)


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

    return plagiarism_service.save_plagiarism_review_decision(review_id, payload, db)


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
