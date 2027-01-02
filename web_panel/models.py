from sqlalchemy import Boolean, Column, Integer, String, DateTime, Text, ForeignKey, LargeBinary
from sqlalchemy.sql import func
from sqlalchemy.orm import synonym
from .database import Base
import uuid

def generate_uuid():
    return str(uuid.uuid4())

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class Config(Base):
    __tablename__ = "configs"

    key = Column(String, primary_key=True, index=True)
    value = Column(String, nullable=False) # JSON serialized
    type = Column(String, nullable=False) # int, str, bool, list, dict
    description = Column(String, nullable=True)
    group = Column(String, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class Task(Base):
    __tablename__ = "tasks"

    id = Column(String, primary_key=True, default=generate_uuid)
    type = Column(String, nullable=False) # crawl, grade
    status = Column(String, nullable=False) # pending, running, success, failed
    start_time = Column(DateTime(timezone=True), server_default=func.now())
    end_time = Column(DateTime(timezone=True), nullable=True)
    log_path = Column(String, nullable=True)
    error_message = Column(String, nullable=True)


class TaskMeta(Base):
    __tablename__ = "task_metadata"

    task_id = Column(String, ForeignKey("tasks.id"), primary_key=True)
    assignment_id = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class ChaoxingSession(Base):
    __tablename__ = "chaoxing_sessions"

    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    login_method = Column(String, nullable=False)
    cookies_json = Column(Text, nullable=False)
    status = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=True)

class Course(Base):
    __tablename__ = "courses"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    course_url = Column(String, nullable=True)
    fetched_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class CourseClass(Base):
    __tablename__ = "classes"

    id = Column(String, primary_key=True)
    course_id = Column(String, ForeignKey("courses.id"), index=True, nullable=False)
    name = Column(String, nullable=False)
    fetched_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class Assignment(Base):
    __tablename__ = "assignments"

    id = Column(String, primary_key=True)
    class_id = Column(String, ForeignKey("classes.id"), index=True, nullable=False)
    title = Column(String, nullable=False)
    status = Column(String, nullable=False, default="unknown")
    due_at = Column(DateTime(timezone=True), nullable=True)
    review_url = Column(Text, nullable=True)
    pending_count = Column(Integer, nullable=True)
    upload_status = Column(String, nullable=False, default="未上传")
    uploaded_at = Column(DateTime(timezone=True), nullable=True)
    upload_error = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class ClassAssignmentCache(Base):
    __tablename__ = "class_assignment_cache"

    class_id = Column(String, ForeignKey("classes.id"), primary_key=True)
    fetched_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class CrawlJob(Base):
    __tablename__ = "crawl_jobs"

    id = Column(String, primary_key=True, default=generate_uuid)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    status = Column(String, nullable=False)
    selection_json = Column(Text, nullable=False)
    retry_limit = Column(Integer, nullable=False, default=3)
    start_time = Column(DateTime(timezone=True), server_default=func.now())
    end_time = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)

class CrawlJobItem(Base):
    __tablename__ = "crawl_job_items"

    id = Column(String, primary_key=True, default=generate_uuid)
    job_id = Column(String, ForeignKey("crawl_jobs.id"), index=True, nullable=False)
    assignment_id = Column(String, ForeignKey("assignments.id"), index=True, nullable=False)
    status = Column(String, nullable=False)
    attempt_count = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    error_message = synonym("last_error")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class CrawlResult(Base):
    __tablename__ = "crawl_results"

    id = Column(String, primary_key=True, default=generate_uuid)
    job_id = Column(String, ForeignKey("crawl_jobs.id"), index=True, nullable=False)
    assignment_id = Column(String, ForeignKey("assignments.id"), index=True, nullable=False)
    fetched_at = Column(DateTime(timezone=True), server_default=func.now())
    payload_json = Column(Text, nullable=False)
    summary = Column(Text, nullable=True)
    content_hash = Column(String, nullable=True)


class ImportTemplate(Base):
    __tablename__ = "import_templates"

    id = Column(String, primary_key=True, default=generate_uuid)
    assignment_id = Column(String, ForeignKey("assignments.id"), index=True, nullable=False)
    job_id = Column(String, ForeignKey("crawl_jobs.id"), index=True, nullable=True)
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=True)
    content = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class UploadRecord(Base):
    __tablename__ = "upload_records"

    id = Column(String, primary_key=True, default=generate_uuid)
    assignment_id = Column(String, ForeignKey("assignments.id"), index=True, nullable=False)
    status = Column(String, nullable=False)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)
    attempt_no = Column(Integer, nullable=False, default=1)


class PlagiarismReview(Base):
    __tablename__ = "plagiarism_reviews"

    id = Column(String, primary_key=True, default=generate_uuid)
    assignment_ids_json = Column(Text, nullable=False)
    image_similarity = Column(Boolean, nullable=False, default=False)
    review_json = Column(Text, nullable=False)
    decision_json = Column(Text, nullable=True)
    status = Column(String, nullable=False, default="draft")
    upload_task_id = Column(String, ForeignKey("tasks.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Migration(Base):
    __tablename__ = "applied_migrations"
    key = Column(String, primary_key=True)


class GradingRubric(Base):
    __tablename__ = "grading_rubrics"

    id = Column(String, primary_key=True, default=generate_uuid)
    course_id = Column(String, ForeignKey("courses.id"), nullable=False, index=True)
    assignment_id = Column(String, ForeignKey("assignments.id"), nullable=False, unique=True)
    question_fingerprint = Column(String, index=True, nullable=False)
    title = Column(String, nullable=False)
    teacher_note = Column(Text, nullable=False, default="")
    question_notes_json = Column(Text, nullable=False)
    precheck_json = Column(Text, nullable=False)
    ai_patterns_json = Column(Text, nullable=False)
    rubric_json = Column(Text, nullable=False)
    rubric_markdown = Column(Text, nullable=False)
    anchors_json = Column(Text, nullable=False)
    status = Column(String, nullable=False, default="draft")
    source_rubric_id = Column(String, ForeignKey("grading_rubrics.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime, nullable=False)
    __mapper_args__ = {"version_id_col": updated_at, "version_id_generator": False}


class GradeRequest(Base):
    """Task-local switches and pinned rubric version survive queueing and retries."""
    __tablename__ = "grade_requests"
    task_id = Column(String, ForeignKey("tasks.id"), primary_key=True)
    options_json = Column(Text, nullable=False)
