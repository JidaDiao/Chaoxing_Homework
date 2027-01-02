from .security_utils import encrypt, decrypt, is_encrypted
from sqlalchemy.orm import Session
from datetime import datetime
from . import models, schemas
from passlib.context import CryptContext
import json
from typing import Any, List, Optional

# Use PBKDF2 to avoid bcrypt backend quirks while keeping secure hashing
pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")

def get_password_hash(password):
    return pwd_context.hash(password)

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_user(db: Session, username: str):
    return db.query(models.User).filter(models.User.username == username).first()

def create_user(db: Session, user: schemas.UserCreate):
    hashed_password = get_password_hash(user.password)
    db_user = models.User(username=user.username, hashed_password=hashed_password)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

SECRET_KEYS = {"api_key", "password"}
MASK = "********"


def _stored(key, value):
    raw = json.dumps(value)
    return encrypt(raw) if key in SECRET_KEYS else raw


def config_value(config):
    raw = decrypt(config.value) if config.key in SECRET_KEYS else config.value
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def session_cookies(session):
    return json.loads(decrypt(session.cookies_json))


def get_config(db: Session, key: str):
    return db.get(models.Config, key)


def get_configs(db: Session, skip: int = 0, limit: int = 100):
    return db.query(models.Config).offset(skip).limit(limit).all()

def create_config(db: Session, config: schemas.ConfigCreate):
    # Serialize value to JSON string for storage
    value_str = _stored(config.key, config.value)
    db_config = models.Config(
        key=config.key,
        value=value_str,
        type=config.type,
        description=config.description,
        group=config.group
    )
    db.add(db_config)
    db.commit()
    db.refresh(db_config)
    return db_config

def update_config(db: Session, key: str, value: Any):
    db_config = db.query(models.Config).filter(models.Config.key == key).first()
    if db_config and not (key in SECRET_KEYS and value == MASK):
        db_config.value = _stored(key, value)
        db.commit()
        db.refresh(db_config)
    return db_config

def update_configs(db: Session, updates: List[schemas.ConfigUpdate]):
    updated_configs = []
    for update in updates:
        # Check if config exists
        db_config = db.query(models.Config).filter(models.Config.key == update.key).first()
        if db_config:
            if update.key not in SECRET_KEYS or update.value != MASK:
                db_config.value = _stored(update.key, update.value)
            elif not is_encrypted(db_config.value):
                db_config.value = encrypt(db_config.value)
            updated_configs.append(db_config)
    
    if updated_configs:
        db.commit()
        for config in updated_configs:
            db.refresh(config)
            
    return updated_configs

def delete_config(db: Session, key: str) -> Optional[models.Config]:
    config = db.query(models.Config).filter(models.Config.key == key).first()
    if not config:
        return None
    db.delete(config)
    db.commit()
    return config

def upsert_chaoxing_session(
    db: Session,
    user_id: int,
    login_method: str,
    cookies: List[dict],
    status: str,
    expires_at: Optional[datetime] = None,
):
    session = (
        db.query(models.ChaoxingSession)
        .filter(models.ChaoxingSession.user_id == user_id)
        .first()
    )
    cookies_json = encrypt(json.dumps(cookies, ensure_ascii=False))
    if session:
        session.login_method = login_method
        session.cookies_json = cookies_json
        session.status = status
        session.expires_at = expires_at
        db.commit()
        db.refresh(session)
        return session

    session = models.ChaoxingSession(
        user_id=user_id,
        login_method=login_method,
        cookies_json=cookies_json,
        status=status,
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session

def get_active_chaoxing_session(db: Session, user_id: int) -> Optional[models.ChaoxingSession]:
    return (
        db.query(models.ChaoxingSession)
        .filter(models.ChaoxingSession.user_id == user_id)
        .filter(models.ChaoxingSession.status == "active")
        .first()
    )

def expire_chaoxing_session(db: Session, user_id: int) -> None:
    session = (
        db.query(models.ChaoxingSession)
        .filter(models.ChaoxingSession.user_id == user_id)
        .first()
    )
    if session:
        if not is_encrypted(session.cookies_json):
            session.cookies_json = encrypt(session.cookies_json)
        session.status = "expired"
        db.commit()

def upsert_course(db: Session, course_id: str, name: str, course_url: Optional[str] = None):
    course = db.query(models.Course).filter(models.Course.id == course_id).first()
    if course:
        course.name = name
        course.course_url = course_url or course.course_url
        course.fetched_at = datetime.utcnow()
        db.commit()
        db.refresh(course)
        return course
    course = models.Course(id=course_id, name=name, course_url=course_url)
    db.add(course)
    db.commit()
    db.refresh(course)
    return course

def get_course(db: Session, course_id: str) -> Optional[models.Course]:
    return db.query(models.Course).filter(models.Course.id == course_id).first()

def list_courses(db: Session) -> List[models.Course]:
    return db.query(models.Course).order_by(models.Course.name.asc()).all()

def list_courses_with_results(db: Session) -> List[models.Course]:
    return (
        db.query(models.Course)
        .join(models.CourseClass, models.CourseClass.course_id == models.Course.id)
        .join(models.Assignment, models.Assignment.class_id == models.CourseClass.id)
        .join(models.CrawlResult, models.CrawlResult.assignment_id == models.Assignment.id)
        .distinct()
        .order_by(models.Course.name.asc())
        .all()
    )

def upsert_class(db: Session, class_id: str, course_id: str, name: str):
    class_item = db.query(models.CourseClass).filter(models.CourseClass.id == class_id).first()
    if class_item:
        class_item.name = name
        class_item.course_id = course_id
        class_item.fetched_at = datetime.utcnow()
        db.commit()
        db.refresh(class_item)
        return class_item
    class_item = models.CourseClass(id=class_id, course_id=course_id, name=name)
    db.add(class_item)
    db.commit()
    db.refresh(class_item)
    return class_item

def get_class(db: Session, class_id: str) -> Optional[models.CourseClass]:
    return db.query(models.CourseClass).filter(models.CourseClass.id == class_id).first()

def list_classes(db: Session, course_id: str) -> List[models.CourseClass]:
    return (
        db.query(models.CourseClass)
        .filter(models.CourseClass.course_id == course_id)
        .order_by(models.CourseClass.name.asc())
        .all()
    )

def list_classes_with_results(db: Session, course_id: str) -> List[models.CourseClass]:
    return (
        db.query(models.CourseClass)
        .join(models.Assignment, models.Assignment.class_id == models.CourseClass.id)
        .join(models.CrawlResult, models.CrawlResult.assignment_id == models.Assignment.id)
        .filter(models.CourseClass.course_id == course_id)
        .distinct()
        .order_by(models.CourseClass.name.asc())
        .all()
    )

def update_course(
    db: Session,
    course_id: str,
    name: Optional[str] = None,
    course_url: Optional[str] = None,
) -> Optional[models.Course]:
    course = db.query(models.Course).filter(models.Course.id == course_id).first()
    if not course:
        return None
    if name is not None:
        course.name = name
    if course_url is not None:
        course.course_url = course_url
    db.commit()
    db.refresh(course)
    return course

def update_class(
    db: Session,
    class_id: str,
    name: Optional[str] = None,
) -> Optional[models.CourseClass]:
    class_item = db.query(models.CourseClass).filter(models.CourseClass.id == class_id).first()
    if not class_item:
        return None
    if name is not None:
        class_item.name = name
    db.commit()
    db.refresh(class_item)
    return class_item

def update_assignment(
    db: Session,
    assignment_id: str,
    title: Optional[str] = None,
    status: Optional[str] = None,
    due_at: Optional[datetime] = None,
    review_url: Optional[str] = None,
    pending_count: Optional[int] = None,
) -> Optional[models.Assignment]:
    assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
    if not assignment:
        return None
    if title is not None:
        assignment.title = title
    if status is not None:
        assignment.status = status
    if due_at is not None:
        assignment.due_at = due_at
    if review_url is not None:
        assignment.review_url = review_url
    if pending_count is not None:
        assignment.pending_count = pending_count
    db.commit()
    db.refresh(assignment)
    return assignment

def update_assignment_upload_status(
    db: Session,
    assignment_id: str,
    status: str,
    uploaded_at: Optional[datetime],
    upload_error: Optional[str],
) -> Optional[models.Assignment]:
    assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
    if not assignment:
        return None
    assignment.upload_status = status
    assignment.uploaded_at = uploaded_at
    assignment.upload_error = upload_error
    db.commit()
    db.refresh(assignment)
    return assignment

def upsert_assignment(
    db: Session,
    assignment_id: str,
    class_id: str,
    title: str,
    status: str,
    due_at: Optional[datetime],
    review_url: Optional[str],
    pending_count: Optional[int] = None,
    *, commit: bool = True,
):
    fields = dict(title=title, due_at=due_at, review_url=review_url, pending_count=pending_count)
    if db.get_bind().dialect.name == "sqlite":
        from sqlalchemy import func
        from sqlalchemy.dialects.sqlite import insert

        table = models.Assignment
        stmt = insert(table).values(id=assignment_id, class_id=class_id, status=status or "unknown", **fields)
        db.execute(stmt.on_conflict_do_update(
            index_elements=[table.id],
            set_={**fields, "review_url": func.coalesce(stmt.excluded.review_url, table.review_url),
                  "status": func.coalesce(func.nullif(table.status, ""), stmt.excluded.status),
                  "updated_at": func.now()},
            where=table.class_id == class_id,
        ))
    else:
        assignment = db.get(models.Assignment, assignment_id)
        if assignment is None:
            db.add(models.Assignment(id=assignment_id, class_id=class_id, status=status or "unknown", **fields))
        elif assignment.class_id == class_id:
            assignment.title = title
            assignment.due_at = due_at
            assignment.review_url = review_url or assignment.review_url
            assignment.pending_count = pending_count
            assignment.status = assignment.status or status or "unknown"
    if commit:
        db.commit()
    else:
        db.flush()
    assignment = db.get(models.Assignment, assignment_id, populate_existing=True)
    if assignment.class_id != class_id:
        raise ValueError("作业编号已属于其他班级")
    return assignment


def refresh_assignments(db: Session, class_id: str, assignments: list[dict]):
    """Publish class rows and their freshness timestamp in one transaction."""
    try:
        stored = {}
        for item in assignments:
            stored[item["id"]] = upsert_assignment(
                db, assignment_id=item["id"], class_id=class_id, title=item["title"],
                status=item.get("status") or "unknown", due_at=item.get("due_at"),
                review_url=item.get("review_url"), pending_count=item.get("pending_count"), commit=False,
            )
        upsert_assignment_cache(db, class_id)
        return list(stored.values())
    except Exception:
        db.rollback()
        raise


def list_assignments(db: Session, class_id: str) -> List[models.Assignment]:
    return (
        db.query(models.Assignment)
        .filter(models.Assignment.class_id == class_id)
        .order_by(models.Assignment.title.asc())
        .all()
    )

def list_assignments_with_results(db: Session, class_id: str) -> List[models.Assignment]:
    return (
        db.query(models.Assignment)
        .join(models.CrawlResult, models.CrawlResult.assignment_id == models.Assignment.id)
        .filter(models.Assignment.class_id == class_id)
        .distinct()
        .order_by(models.Assignment.title.asc())
        .all()
    )

def create_upload_record(
    db: Session,
    assignment_id: str,
    status: str,
    started_at: datetime,
    finished_at: Optional[datetime],
    error_message: Optional[str],
    attempt_no: int,
) -> models.UploadRecord:
    record = models.UploadRecord(
        assignment_id=assignment_id,
        status=status,
        started_at=started_at,
        finished_at=finished_at,
        error_message=error_message,
        attempt_no=attempt_no,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record

def list_upload_records(db: Session, assignment_id: str) -> List[models.UploadRecord]:
    return (
        db.query(models.UploadRecord)
        .filter(models.UploadRecord.assignment_id == assignment_id)
        .order_by(models.UploadRecord.started_at.desc())
        .all()
    )

def get_assignment_cache(db: Session, class_id: str) -> Optional[models.ClassAssignmentCache]:
    return (
        db.query(models.ClassAssignmentCache)
        .filter(models.ClassAssignmentCache.class_id == class_id)
        .first()
    )

def upsert_assignment_cache(db: Session, class_id: str) -> models.ClassAssignmentCache:
    if db.get_bind().dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert

        table = models.ClassAssignmentCache
        stamp = datetime.utcnow()
        stmt = insert(table).values(class_id=class_id, fetched_at=stamp)
        db.execute(stmt.on_conflict_do_update(index_elements=[table.class_id], set_={"fetched_at": stamp}))
        db.commit()
        return db.get(table, class_id)
    cache_item = (
        db.query(models.ClassAssignmentCache)
        .filter(models.ClassAssignmentCache.class_id == class_id)
        .first()
    )
    if cache_item:
        cache_item.fetched_at = datetime.utcnow()
        db.commit()
        db.refresh(cache_item)
        return cache_item
    cache_item = models.ClassAssignmentCache(class_id=class_id)
    db.add(cache_item)
    db.commit()
    db.refresh(cache_item)
    return cache_item

def resolve_assignment_ids(
    db: Session,
    selection: schemas.Selection,
) -> List[str]:
    assignment_ids = set(selection.assignment_ids or [])
    class_ids = set(selection.class_ids or [])
    course_ids = set(selection.course_ids or [])

    if course_ids:
        class_ids.update(
            row.id
            for row in db.query(models.CourseClass)
            .filter(models.CourseClass.course_id.in_(course_ids))
            .all()
        )

    if class_ids:
        assignment_ids.update(
            row.id
            for row in db.query(models.Assignment)
            .filter(models.Assignment.class_id.in_(class_ids))
            .all()
        )

    return list(assignment_ids)

def create_crawl_job(
    db: Session,
    user_id: int,
    selection_json: str,
    retry_limit: int = 3,
):
    job = models.CrawlJob(
        user_id=user_id,
        status="running",
        selection_json=selection_json,
        retry_limit=retry_limit,
        start_time=datetime.utcnow(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job

def list_crawl_jobs(db: Session) -> List[models.CrawlJob]:
    return db.query(models.CrawlJob).order_by(models.CrawlJob.start_time.desc()).all()

def get_crawl_job(db: Session, job_id: str) -> Optional[models.CrawlJob]:
    return db.query(models.CrawlJob).filter(models.CrawlJob.id == job_id).first()

def get_running_crawl_job(db: Session) -> Optional[models.CrawlJob]:
    return db.query(models.CrawlJob).filter(models.CrawlJob.status == "running").first()

def create_crawl_job_item(db: Session, job_id: str, assignment_id: str):
    item = models.CrawlJobItem(
        job_id=job_id,
        assignment_id=assignment_id,
        status="pending",
        attempt_count=0,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item

def list_crawl_job_items(db: Session, job_id: str) -> List[models.CrawlJobItem]:
    return (
        db.query(models.CrawlJobItem)
        .filter(models.CrawlJobItem.job_id == job_id)
        .order_by(models.CrawlJobItem.updated_at.asc())
        .all()
    )

def upsert_task_meta(
    db: Session,
    task_id: str,
    assignment_id: Optional[str],
):
    meta = db.query(models.TaskMeta).filter(models.TaskMeta.task_id == task_id).first()
    if meta:
        meta.assignment_id = assignment_id
        db.commit()
        db.refresh(meta)
        return meta
    meta = models.TaskMeta(task_id=task_id, assignment_id=assignment_id)
    db.add(meta)
    db.commit()
    db.refresh(meta)
    return meta

def get_task_meta(
    db: Session,
    task_id: str,
) -> Optional[models.TaskMeta]:
    return db.query(models.TaskMeta).filter(models.TaskMeta.task_id == task_id).first()

def list_crawl_results(db: Session, job_id: str) -> List[models.CrawlResult]:
    return (
        db.query(models.CrawlResult)
        .filter(models.CrawlResult.job_id == job_id)
        .order_by(models.CrawlResult.fetched_at.asc())
        .all()
    )

def get_latest_crawl_result_by_assignment(
    db: Session,
    assignment_id: str,
) -> Optional[models.CrawlResult]:
    return (
        db.query(models.CrawlResult)
        .filter(models.CrawlResult.assignment_id == assignment_id)
        .order_by(models.CrawlResult.fetched_at.desc(), models.CrawlResult.id.desc())
        .first()
    )

def update_crawl_job(db: Session, job: models.CrawlJob, status: str, error_message: Optional[str]):
    job.status = status
    job.error_message = error_message
    job.end_time = datetime.utcnow()
    db.commit()
    db.refresh(job)
    return job

def update_crawl_job_item(
    db: Session,
    item: models.CrawlJobItem,
    status: str,
    attempt_count: int,
    last_error: Optional[str],
):
    item.status = status
    item.attempt_count = attempt_count
    item.last_error = last_error
    db.commit()
    db.refresh(item)
    return item

def upsert_crawl_result(
    db: Session,
    job_id: str,
    assignment_id: str,
    payload_json: str,
    summary: Optional[str],
    content_hash: Optional[str],
):
    result = (
        db.query(models.CrawlResult)
        .filter(models.CrawlResult.job_id == job_id)
        .filter(models.CrawlResult.assignment_id == assignment_id)
        .first()
    )
    if result:
        result.payload_json = payload_json
        result.summary = summary
        result.content_hash = content_hash
        result.fetched_at = datetime.utcnow()
        db.commit()
        db.refresh(result)
        return result
    result = models.CrawlResult(
        job_id=job_id,
        assignment_id=assignment_id,
        payload_json=payload_json,
        summary=summary,
        content_hash=content_hash,
    )
    db.add(result)
    db.commit()
    db.refresh(result)
    return result

def upsert_import_template(
    db: Session,
    assignment_id: str,
    job_id: Optional[str],
    filename: str,
    content_type: Optional[str],
    content: bytes,
):
    template = (
        db.query(models.ImportTemplate)
        .filter(models.ImportTemplate.assignment_id == assignment_id)
        .first()
    )
    if template:
        template.job_id = job_id
        template.filename = filename
        template.content_type = content_type
        template.content = content
        db.commit()
        db.refresh(template)
        return template
    template = models.ImportTemplate(
        assignment_id=assignment_id,
        job_id=job_id,
        filename=filename,
        content_type=content_type,
        content=content,
    )
    db.add(template)
    db.commit()
    db.refresh(template)
    return template

def get_import_template_by_assignment(
    db: Session,
    assignment_id: str,
) -> Optional[models.ImportTemplate]:
    return (
        db.query(models.ImportTemplate)
        .filter(models.ImportTemplate.assignment_id == assignment_id)
        .first()
    )

def list_import_templates_by_job(
    db: Session,
    job_id: str,
) -> List[models.ImportTemplate]:
    return (
        db.query(models.ImportTemplate)
        .filter(models.ImportTemplate.job_id == job_id)
        .order_by(models.ImportTemplate.created_at.asc())
        .all()
    )

def _delete_grading_data(db, ids):
    rubric = models.GradingRubric
    sources = db.query(rubric.id).filter(rubric.assignment_id.in_(ids))
    db.query(rubric).filter(rubric.source_rubric_id.in_(sources)).update(
        {"source_rubric_id": None}, synchronize_session=False
    )
    db.query(rubric).filter(rubric.assignment_id.in_(ids)).delete(synchronize_session=False)
    tasks = db.query(models.TaskMeta.task_id).filter(models.TaskMeta.assignment_id.in_(ids))
    db.query(models.GradeRequest).filter(models.GradeRequest.task_id.in_(tasks)).delete(synchronize_session=False)


def delete_assignment_tree(db: Session, assignment_id: str) -> bool:
    assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
    if not assignment:
        return False
    _delete_grading_data(db, [assignment_id])
    db.query(models.ImportTemplate).filter(
        models.ImportTemplate.assignment_id == assignment_id
    ).delete(synchronize_session=False)
    db.query(models.CrawlResult).filter(
        models.CrawlResult.assignment_id == assignment_id
    ).delete(synchronize_session=False)
    db.query(models.CrawlJobItem).filter(
        models.CrawlJobItem.assignment_id == assignment_id
    ).delete(synchronize_session=False)
    db.query(models.TaskMeta).filter(
        models.TaskMeta.assignment_id == assignment_id
    ).delete(synchronize_session=False)
    db.query(models.UploadRecord).filter(
        models.UploadRecord.assignment_id == assignment_id
    ).delete(synchronize_session=False)
    db.query(models.Assignment).filter(
        models.Assignment.id == assignment_id
    ).delete(synchronize_session=False)
    db.commit()
    return True

def delete_class_tree(db: Session, class_id: str) -> bool:
    class_item = db.query(models.CourseClass).filter(models.CourseClass.id == class_id).first()
    if not class_item:
        return False
    assignment_ids = [
        row.id
        for row in db.query(models.Assignment.id)
        .filter(models.Assignment.class_id == class_id)
        .all()
    ]
    if assignment_ids:
        _delete_grading_data(db, assignment_ids)
        db.query(models.ImportTemplate).filter(
            models.ImportTemplate.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.CrawlResult).filter(
            models.CrawlResult.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.CrawlJobItem).filter(
            models.CrawlJobItem.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.TaskMeta).filter(
            models.TaskMeta.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.UploadRecord).filter(
            models.UploadRecord.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.Assignment).filter(
            models.Assignment.id.in_(assignment_ids)
        ).delete(synchronize_session=False)
    db.query(models.ClassAssignmentCache).filter(
        models.ClassAssignmentCache.class_id == class_id
    ).delete(synchronize_session=False)
    db.query(models.CourseClass).filter(
        models.CourseClass.id == class_id
    ).delete(synchronize_session=False)
    db.commit()
    return True

def delete_course_tree(db: Session, course_id: str) -> bool:
    course = db.query(models.Course).filter(models.Course.id == course_id).first()
    if not course:
        return False
    class_ids = [
        row.id
        for row in db.query(models.CourseClass.id)
        .filter(models.CourseClass.course_id == course_id)
        .all()
    ]
    assignment_ids: List[str] = []
    if class_ids:
        assignment_ids = [
            row.id
            for row in db.query(models.Assignment.id)
            .filter(models.Assignment.class_id.in_(class_ids))
            .all()
        ]
    if assignment_ids:
        _delete_grading_data(db, assignment_ids)
        db.query(models.ImportTemplate).filter(
            models.ImportTemplate.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.CrawlResult).filter(
            models.CrawlResult.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.CrawlJobItem).filter(
            models.CrawlJobItem.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.TaskMeta).filter(
            models.TaskMeta.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.UploadRecord).filter(
            models.UploadRecord.assignment_id.in_(assignment_ids)
        ).delete(synchronize_session=False)
        db.query(models.Assignment).filter(
            models.Assignment.id.in_(assignment_ids)
        ).delete(synchronize_session=False)
    if class_ids:
        db.query(models.ClassAssignmentCache).filter(
            models.ClassAssignmentCache.class_id.in_(class_ids)
        ).delete(synchronize_session=False)
        db.query(models.CourseClass).filter(
            models.CourseClass.id.in_(class_ids)
        ).delete(synchronize_session=False)
    db.query(models.Course).filter(
        models.Course.id == course_id
    ).delete(synchronize_session=False)
    db.commit()
    return True
