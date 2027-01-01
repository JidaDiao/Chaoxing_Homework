
export interface CurrentUser {
  username: string;
  auth_disabled: boolean;
}

export interface ConfigItem {
  is_secret?: boolean;
  configured?: boolean;
  key: string;
  value: any;
  type: 'str' | 'int' | 'float' | 'bool' | 'list';
  group: 'LLM' | 'Grading' | 'Crawler' | 'Network' | 'Storage' | 'Retention';
  description: string;
}

export interface Task {
  id: string;
  type: 'crawl' | 'grade' | 'upload';
  status: 'running' | 'success' | 'failed' | 'stopped' | 'pending';
  start_time: string;
  end_time?: string | null;
  error_message?: string | null;
  result_path?: string;
  retry_of?: string;
}

export interface TaskResult {
  task_id: string;
  result_path: string;
  files: string[];
}

export interface TaskProgress {
  task_id: string;
  status: string;
  total: number;
  completed: number;
  percent: number;
  message?: string | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
}

export type LogMessage = {
  timestamp: string;
  level: 'INFO' | 'WARN' | 'ERROR';
  message: string;
};

// --- Chaoxing / Crawler Types (Backend Alignment) ---

export interface ChaoxingCourse {
  id: string;
  name: string;
  course_url?: string;
  teacher?: string;
}

export interface ChaoxingClass {
  id: string;
  course_id: string;
  name: string;
}

export interface ChaoxingAssignment {
  id: string;
  class_id: string;
  name: string;
  title?: string;
  status: string; // 允许任意字符串状态
  publish_time?: string;
  due_at?: string;
  review_url?: string;
  pending_count?: number | null;
  upload_status?: string | null;
  uploaded_at?: string | null;
  upload_error?: string | null;
  manual_review_count?: number | null;
  has_attachment_manual_review?: boolean | null;
}

export interface ChaoxingRefreshStatus {
  status: 'idle' | 'running' | 'ok' | 'partial' | 'failed';
  courses: number;
  classes: number;
  assignments: number;
  errors?: string[];
  started_at?: string;
  finished_at?: string;
}

export interface CrawlJob {
  id: string;
  status: 'running' | 'success' | 'completed' | 'failed' | 'pending';
  start_time: string;
  end_time?: string | null;
  error_message?: string | null;
}

export interface CrawlItem {
  id: string; // 数据库主键或唯一标识
  job_id: string;
  assignment_id: string;
  status: string;
  attempt_count: number;
  last_error?: string;
  updated_at?: string;
}

export interface CrawlJobRequest {
  selection: {
    course_ids: string[];
    class_ids: string[];
    assignment_ids: string[];
  }
}

interface DataStudent {
  name: string;
  student_id?: string | null;
  has_attachment?: boolean;
  needs_manual_review?: boolean;
}

export interface DataStudentSummary extends DataStudent {
  attachment_count?: number;
  answer_count: number;
}

export interface DataStudentDetail extends DataStudent {
  attachments?: Array<{ name?: string; url?: string; type?: string }>;
  answers: Record<string, any>;
}

export interface PlagiarismEvidence {
  type: string;
  label: string;
  detail: string;
  confidence: 'hard' | 'strong' | 'weak' | string;
}

export interface PlagiarismStudentScore {
  name: string;
  current_score?: number | null;
  empty_answer_count: number;
  hard_flags: string[];
  image_count: number;
}

export interface PlagiarismGroup {
  group_id: string;
  students: string[];
  student_count: number;
  confidence: 'hard' | 'strong' | 'weak' | string;
  risk_score: number;
  evidence: PlagiarismEvidence[];
  scores: PlagiarismStudentScore[];
}

export interface AssignmentPlagiarismReview {
  assignment_id: string;
  assignment_title: string;
  student_count: number;
  groups: PlagiarismGroup[];
  individual_flags: PlagiarismStudentScore[];
}

export interface PlagiarismReviewResponse {
  review_id?: string | null;
  assignments: AssignmentPlagiarismReview[];
  saved_decision?: PlagiarismReviewDecision | null;
}

export interface PlagiarismPenalty {
  students: string[];
  mode: 'cap' | 'deduct';
  amount: number;
}

export interface PlagiarismReviewDecision {
  selected_group_keys: string[];
  plagiarism_penalties: Record<string, PlagiarismPenalty>;
  penalty_mode: 'cap' | 'deduct' | string;
  penalty_amount: number;
  status?: string;
}

export interface PlagiarismReviewListItem {
  id: string;
  assignment_ids: string[];
  assignment_titles: string[];
  assignment_count: number;
  group_count: number;
  flagged_student_count: number;
  selected_group_count: number;
  image_similarity: boolean;
  status: string;
  upload_task_id?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface PlagiarismAnswerItem {
  question_id: string;
  text: string[];
  images: string[];
}

export interface PlagiarismStudentSubmission {
  name: string;
  current_score?: number | null;
  empty_answer_count: number;
  hard_flags: string[];
  image_count: number;
  answers: PlagiarismAnswerItem[];
}

export interface AssignmentPlagiarismComparison extends AssignmentPlagiarismReview {
  students: PlagiarismStudentSubmission[];
}

export interface PlagiarismReviewDetail {
  review_id: string;
  assignment_ids: string[];
  image_similarity: boolean;
  status: string;
  upload_task_id?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  saved_decision?: PlagiarismReviewDecision | null;
  assignments: AssignmentPlagiarismComparison[];
}
