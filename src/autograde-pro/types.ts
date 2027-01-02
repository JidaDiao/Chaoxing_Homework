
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

export type TrendDays = 7 | 14 | 30;

export interface DashboardMetricsSummary {
  total_tasks: number;
  running_tasks: number;
  pending_tasks: number;
  success_tasks: number;
  failed_tasks: number;
  crawled_assignments: number;
  graded_assignments: number;
  uploaded_assignments: number;
  manual_review_assignments: number;
}

export interface DashboardDailyTrend {
  date: string;
  crawl_success: number;
  crawl_failed: number;
  grade_success: number;
  grade_failed: number;
  upload_success: number;
  upload_failed: number;
  total_success: number;
  total_failed: number;
}

export interface DashboardMetrics {
  days: number;
  summary: DashboardMetricsSummary;
  daily_trends: DashboardDailyTrend[];
}

export interface ScoreHistogramBucket {
  bucket: string;
  count: number;
}

export interface AssignmentScoreSummary {
  scored_count: number;
  total_students: number;
  mean: number | null;
  median: number | null;
  max_score: number | null;
  min_score: number | null;
  manual_override_count: number;
  manual_review_count: number;
  histogram: ScoreHistogramBucket[];
}

export interface StudentScoreItem {
  question_scores?: Record<string, QuestionScore> | null;
  name: string;
  student_id?: string | null;
  original_score?: number | null;
  normalized_score?: number | null;
  manual_score?: number | null;
  final_score?: number | null;
  scoring_criteria?: string | null;
  has_attachment: boolean;
  needs_manual_review: boolean;
  is_manual_override: boolean;
  updated_at?: string | null;
  anomalies: string[];
}

export interface AssignmentScoresResponse {
  assignment_id: string;
  assignment_title: string;
  has_scores: boolean;
  updated_at?: string | null;
  summary: AssignmentScoreSummary;
  students: StudentScoreItem[];
}

export interface ScoreOverride {
  name: string;
  score: number;
  scoring_criteria?: string | null;
  clear_manual_review?: boolean;
}

export interface StorageStats {
  data_root_dir: string;
  tasks_total_dirs: number;
  empty_upload_dirs: number;
  redundant_history_dirs: number;
  protected_dirs: number;
  image_cache_files: number;
  image_cache_bytes: number;
  image_cache_max_bytes: number;
  image_cache_max_files: number;
  tasks_total_bytes: number;
  total_bytes: number;
}

export interface StorageCleanupRequest {
  dry_run: boolean;
  retention_days: number;
  clean_empty_upload_dirs: boolean;
  clean_image_cache: boolean;
  clean_redundant_task_dirs: boolean;
}

export interface StorageCleanupItem {
  category: string;
  path: string;
  bytes: number;
}

export interface StorageCleanupResult {
  dry_run: boolean;
  removed_empty_upload_dirs: number;
  removed_image_cache_files: number;
  removed_redundant_task_dirs: number;
  protected_skipped_dirs: number;
  reclaimed_bytes: number;
  items: StorageCleanupItem[];
  stats_after: StorageStats;
}

export type GradingMode = 'standard' | 'skipped_full_credit' | 'skipped_redistribute';
export interface QuestionScore {
  score: number;
  max_score: number;
  grading_mode: GradingMode;
  matched_items: string[];
  deductions: string[];
  reason: string;
}

export interface QuestionRubric {
  max_score: number;
  grading_mode: GradingMode;
  items: { description: string; points: number }[];
  accepted_variants: string[];
  deduction_rules: string[];
}

export interface CommonPattern {
  id: string;
  qid: string;
  type: 'suspected_oral_rule' | 'acceptable_variant' | 'common_mistake' | 'stem_ref_conflict';
  description: string;
  affected_count: number;
  affected_ratio: number;
  suggestion: string;
  decision: 'pending' | 'accepted' | 'rejected';
}

export interface QuestionStats {
  blank_rate: number;
  abnormal_blank: boolean;
  image_only_rate: number;
  format_deviation: boolean;
  conflicts: string[];
  frequent_answers: { text: string; count: number }[];
}
export interface Precheck {
  student_count: number;
  question_order: string[];
  questions: Record<string, QuestionStats>;
}

export interface RubricStatus {
  status: 'none' | 'draft' | 'locked' | 'reusable';
  rubric_id: string | null;
  reusable_id: string | null;
}

export interface RubricResponse {
  id: string | null;
  assignment_id: string;
  course_id: string;
  title: string;
  question_fingerprint: string;
  status: 'none' | 'draft' | 'locked';
  precheck: Precheck;
  parallel: { id: string; assignment_id: string; class_name: string; title: string; precheck: Precheck }[];
  oral_rule_alert: string[];
  teacher_note?: string;
  question_notes?: Record<string, string>;
  rubric?: { questions: Record<string, QuestionRubric> };
  common_patterns?: CommonPattern[];
  source_rubric_id?: string;
  updated_at?: string;
}

export interface RubricNotes {
  teacher_note?: string;
  question_notes?: Record<string, string>;
  expected_updated_at?: string;
}
export type RubricUpdate = RubricNotes & {
  accept_patterns: string[];
  reject_patterns: string[];
} & ({ regenerate: true; rubric?: never } | { rubric: RubricResponse['rubric']; regenerate?: never });
