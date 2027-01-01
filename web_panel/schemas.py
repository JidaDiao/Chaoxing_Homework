from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Any, List, Union
from datetime import datetime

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

class PlagiarismReviewRequest(BaseModel):
    assignment_ids: List[str]
    image_similarity: bool = False
    force_refresh: bool = False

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
