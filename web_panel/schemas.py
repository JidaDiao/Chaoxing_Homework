from pydantic import BaseModel, ConfigDict, Field
from typing import Literal, Annotated, Optional, Any, List, Union
from datetime import datetime

from grader.rubric_schema import CommonPatternItem, StructuredRubric

class UserBase(BaseModel):
    username: str

class UserCreate(UserBase):
    password: str

class User(UserBase):
    id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class ConfigBase(BaseModel):
    key: str
    value: Union[str, int, float, bool, List[Any], dict]
    type: str
    description: Optional[str] = None
    group: str

class ConfigCreate(ConfigBase):
    pass

class ConfigUpdate(BaseModel):
    key: str
    value: Any

class Config(ConfigBase):
    is_secret: bool = False
    configured: bool = False
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

class TaskBase(BaseModel):
    type: str

class TaskCreate(TaskBase):
    auto_approve: bool = Field(False, strict=True)
    auto_accept_oral: bool = Field(False, strict=True)
    rubric_id: str | None = None
    assignment_id: Optional[str] = None

class Task(TaskBase):
    id: str
    status: str
    start_time: datetime
    end_time: Optional[datetime] = None
    log_path: Optional[str] = None
    error_message: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class TaskResult(BaseModel):
    task_id: str
    result_path: str
    files: List[str]

class UploadTriggerResponse(BaseModel):
    assignment_id: str
    task_id: str
    status: str

class UploadBatchRequest(BaseModel):
    assignment_ids: List[str]
    plagiarism_penalties: Optional[dict[str, dict[str, Any]]] = None
    plagiarism_review_id: Optional[str] = None

KeywordList = Annotated[list[str], Field(max_length=64)]


class PlagiarismReviewRequest(BaseModel):
    assignment_ids: List[str]
    image_similarity: bool = False
    force_refresh: bool = False
    required_keywords: Optional[KeywordList] = None
    assignment_required_keywords: Optional[dict[str, KeywordList]] = None

class PlagiarismEvidence(BaseModel):
    type: str
    label: str
    detail: str
    confidence: str

class PlagiarismStudentScore(BaseModel):
    name: str
    current_score: Optional[float] = None
    empty_answer_count: int = 0
    hard_flags: List[str] = []
    image_count: int = 0

class PlagiarismGroup(BaseModel):
    group_id: str
    students: List[str]
    student_count: int
    confidence: str
    risk_score: int
    evidence: List[PlagiarismEvidence]
    scores: List[PlagiarismStudentScore]

class AssignmentPlagiarismReview(BaseModel):
    assignment_id: str
    assignment_title: str
    student_count: int
    groups: List[PlagiarismGroup]
    individual_flags: List[PlagiarismStudentScore]

class PlagiarismReviewResponse(BaseModel):
    review_id: Optional[str] = None
    assignments: List[AssignmentPlagiarismReview]
    saved_decision: Optional[dict[str, Any]] = None

class PlagiarismReviewDecisionRequest(BaseModel):
    selected_group_keys: List[str] = []
    plagiarism_penalties: dict[str, dict[str, Any]] = {}
    penalty_mode: str = "cap"
    penalty_amount: float = 59
    status: str = "draft"

class PlagiarismReviewDecisionResponse(BaseModel):
    review_id: str
    status: str
    updated_at: Optional[datetime] = None

class PlagiarismReviewListItem(BaseModel):
    id: str
    assignment_ids: List[str]
    assignment_titles: List[str]
    assignment_count: int
    group_count: int
    flagged_student_count: int
    selected_group_count: int = 0
    image_similarity: bool
    status: str
    upload_task_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

class PlagiarismAnswerItem(BaseModel):
    question_id: str
    text: List[str] = []
    images: List[str] = []

class PlagiarismStudentSubmission(BaseModel):
    name: str
    current_score: Optional[float] = None
    empty_answer_count: int = 0
    hard_flags: List[str] = []
    image_count: int = 0
    answers: List[PlagiarismAnswerItem] = []

class AssignmentPlagiarismComparison(AssignmentPlagiarismReview):
    students: List[PlagiarismStudentSubmission] = []

class PlagiarismReviewDetailResponse(BaseModel):
    review_id: str
    assignment_ids: List[str]
    image_similarity: bool
    status: str
    upload_task_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    saved_decision: Optional[dict[str, Any]] = None
    assignments: List[AssignmentPlagiarismComparison]

class UploadBatchResponse(BaseModel):
    task_id: str
    status: str
    total: int

class TaskProgress(BaseModel):
    task_id: str
    status: str
    total: int
    completed: int
    percent: float
    message: Optional[str] = None

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    username: Optional[str] = None

class PasswordLoginRequest(BaseModel):
    username: str
    password: str

class QRConfirmRequest(BaseModel):
    qr_id: str

class QRCodePayload(BaseModel):
    qr_id: str
    image_base64: str

class SessionStatus(BaseModel):
    status: str
    expires_at: Optional[datetime] = None

class ChaoxingRefreshStatus(BaseModel):
    status: str
    courses: int
    classes: int
    assignments: int
    errors: Optional[List[str]] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

class Course(BaseModel):
    id: str
    name: str
    course_url: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class CourseClass(BaseModel):
    id: str
    course_id: str
    name: str

    model_config = ConfigDict(from_attributes=True)

class Assignment(BaseModel):
    manual_review_count: Optional[int] = 0
    has_attachment_manual_review: Optional[bool] = False
    id: str
    class_id: str
    title: str
    status: str
    due_at: Optional[datetime] = None
    review_url: Optional[str] = None
    pending_count: Optional[int] = None
    upload_status: Optional[str] = None
    uploaded_at: Optional[datetime] = None
    upload_error: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class CourseUpdate(BaseModel):
    name: Optional[str] = None
    course_url: Optional[str] = None

class CourseClassUpdate(BaseModel):
    name: Optional[str] = None

class AssignmentUpdate(BaseModel):
    title: Optional[str] = None
    status: Optional[str] = None
    due_at: Optional[datetime] = None
    review_url: Optional[str] = None
    pending_count: Optional[int] = None

class UploadRecord(BaseModel):
    id: str
    assignment_id: str
    status: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    error_message: Optional[str] = None
    attempt_no: int

    model_config = ConfigDict(from_attributes=True)

class StudentSummary(BaseModel):
    student_id: Optional[str] = None
    has_attachment: bool = False
    needs_manual_review: bool = False
    attachment_count: int = 0
    name: str
    answer_count: int

class StudentDetail(BaseModel):
    student_id: Optional[str] = None
    has_attachment: bool = False
    needs_manual_review: bool = False
    attachments: List[dict] = Field(default_factory=list)
    name: str
    answers: dict

class StudentUpdate(BaseModel):
    name: Optional[str] = None
    answers: dict

class AssignmentPayload(BaseModel):
    payload: dict

class Selection(BaseModel):
    course_ids: Optional[List[str]] = None
    class_ids: Optional[List[str]] = None
    assignment_ids: Optional[List[str]] = None

class CrawlJobCreate(BaseModel):
    selection: Selection

class CrawlJob(BaseModel):
    id: str
    status: str
    start_time: datetime
    end_time: Optional[datetime] = None
    error_message: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class CrawlJobItem(BaseModel):
    id: str
    job_id: str
    assignment_id: str
    status: str
    attempt_count: int
    last_error: Optional[str] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class CrawlJobProgress(BaseModel):
    job_id: str
    total: int
    completed: int
    failed: int
    running: int
    pending: int
    percent: float


class DashboardSummary(BaseModel):
    total_tasks: int = 0
    running_tasks: int = 0
    pending_tasks: int = 0
    success_tasks: int = 0
    failed_tasks: int = 0
    crawled_assignments: int = 0
    graded_assignments: int = 0
    uploaded_assignments: int = 0
    manual_review_assignments: int = 0


class DailyTrend(BaseModel):
    date: str
    crawl_success: int = 0
    crawl_failed: int = 0
    grade_success: int = 0
    grade_failed: int = 0
    upload_success: int = 0
    upload_failed: int = 0
    total_success: int = 0
    total_failed: int = 0


class DashboardMetrics(BaseModel):
    days: int
    summary: DashboardSummary
    daily_trends: list[DailyTrend]


class ScoreOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, pattern=r"\S")
    score: float = Field(strict=True, ge=0, le=100, allow_inf_nan=False)
    scoring_criteria: str | None = None
    clear_manual_review: bool = Field(False, strict=True)


class ScoreUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    overrides: list[ScoreOverride] = Field(min_length=1)


class Mark(BaseModel):
    score: float
    matched_items: list[str]
    deductions: list[str]
    reason: str


class QuestionScore(Mark):
    max_score: float
    grading_mode: Literal["standard", "skipped_full_credit", "skipped_redistribute"]


class StudentScoreItem(BaseModel):
    question_scores: dict[str, QuestionScore] | None = None
    name: str
    student_id: str | None
    original_score: float | None
    normalized_score: float | None
    manual_score: float | None
    final_score: float | None
    scoring_criteria: str | None
    has_attachment: bool
    needs_manual_review: bool
    is_manual_override: bool
    updated_at: datetime | None
    anomalies: list[str]


class HistogramBucket(BaseModel):
    bucket: str
    count: int = 0


class AssignmentScoreSummary(BaseModel):
    scored_count: int
    total_students: int
    mean: float
    median: float
    max_score: float
    min_score: float
    manual_override_count: int
    manual_review_count: int
    histogram: list[HistogramBucket]


class AssignmentScoresResponse(BaseModel):
    assignment_id: str
    assignment_title: str
    has_scores: bool
    updated_at: datetime | None
    summary: AssignmentScoreSummary
    students: list[StudentScoreItem]


class StorageStats(BaseModel):
    data_root_dir: str
    tasks_total_dirs: int = 0
    empty_upload_dirs: int = 0
    redundant_history_dirs: int = 0
    protected_dirs: int = 0
    image_cache_files: int = 0
    image_cache_bytes: int = 0
    image_cache_max_bytes: int
    image_cache_max_files: int
    tasks_total_bytes: int = 0
    total_bytes: int = 0


class StorageCleanupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dry_run: bool = True
    retention_days: int = Field(7, ge=0)
    clean_empty_upload_dirs: bool = True
    clean_image_cache: bool = True
    clean_redundant_task_dirs: bool = True


class StorageCleanupItem(BaseModel):
    category: str
    path: str
    bytes: int


class StorageCleanupResult(BaseModel):
    dry_run: bool
    removed_empty_upload_dirs: int
    removed_image_cache_files: int
    removed_redundant_task_dirs: int
    protected_skipped_dirs: int
    reclaimed_bytes: int
    items: list[StorageCleanupItem]
    stats_after: StorageStats


class RubricPrepare(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    teacher_note: str | None = None
    question_notes: dict[str, str] | None = None
    reuse_parallel: bool = False
    reuse_from: str | None = None
    regenerate: bool = False
    expected_updated_at: str | None = None


class RubricUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    teacher_note: str | None = None
    question_notes: dict[str, str] | None = None
    accept_patterns: list[str] = []
    reject_patterns: list[str] = []
    rubric: StructuredRubric | None = None
    regenerate: bool = False
    expected_updated_at: str | None = None


class RubricTransition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_updated_at: str | None = None

class FrequentAnswer(BaseModel):
    text: str
    count: int


class QuestionStats(BaseModel):
    blank_count: int
    blank_rate: float
    abnormal_blank: bool
    image_only_count: int
    image_only_rate: float
    format_deviation: bool
    conflicts: list[str]
    frequent_answers: list[FrequentAnswer]


class Precheck(BaseModel):
    student_count: int
    question_order: list[str]
    questions: dict[str, QuestionStats]


class ParallelRubric(BaseModel):
    id: str
    assignment_id: str
    title: str
    class_name: str
    precheck: Precheck


class RubricBadge(BaseModel):
    status: Literal["none", "draft", "locked", "reusable"]
    rubric_id: str | None
    reusable_id: str | None


class FrozenAnchor(BaseModel):
    answers: dict[str, dict[str, Any]]
    questions: dict[str, Mark]


class RubricResponse(BaseModel):
    id: str | None
    course_id: str
    assignment_id: str
    title: str
    status: Literal["none", "draft", "locked"]
    question_fingerprint: str
    precheck: Precheck
    parallel: list[ParallelRubric]
    oral_rule_alert: list[str]
    teacher_note: str | None = None
    question_notes: dict[str, str] | None = None
    rubric: StructuredRubric | None = None
    rubric_markdown: str | None = None
    anchors: list[FrozenAnchor] | None = None
    common_patterns: list[CommonPatternItem] | None = None
    source_rubric_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
