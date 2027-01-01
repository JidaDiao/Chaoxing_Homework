# Data Model: Panel Course Crawl Flow

## Existing Tables (reference)

- **users**: id, username, hashed_password, created_at
- **configs**: key, value, type, description, group, updated_at
- **tasks**: id, type, status, start_time, end_time, log_path, error_message

## New/Extended Tables

### chaoxing_sessions

- **Fields**: id (uuid), user_id (int), login_method (password|qr), cookies_json (text), status (active|expired), created_at, updated_at, expires_at (nullable)
- **Relationships**: user_id → users.id
- **Uniqueness**: one active session per user
- **Lifecycle**: active → expired (on logout or invalid cookie)

### courses

- **Fields**: id (string, Chaoxing course id), name, fetched_at, updated_at
- **Relationships**: 1 course → many classes
- **Uniqueness**: id unique

### classes

- **Fields**: id (string, Chaoxing class id), course_id (string), name, fetched_at, updated_at
- **Relationships**: course_id → courses.id; 1 class → many assignments
- **Uniqueness**: id unique

### assignments

- **Fields**: id (string, Chaoxing assignment id), class_id (string), title, status (open|closed|unknown), due_at (nullable), updated_at
- **Relationships**: class_id → classes.id
- **Uniqueness**: id unique

### crawl_jobs

- **Fields**: id (uuid), status (pending|running|success|failed), selection_json (text), retry_limit (int, default 3), start_time, end_time, error_message (nullable)
- **Relationships**: 1 job → many crawl_job_items
- **Lifecycle**: pending → running → success|failed

### crawl_job_items

- **Fields**: id (uuid), job_id (uuid), assignment_id (string), status (pending|running|success|failed), attempt_count (int), last_error (nullable), updated_at
- **Relationships**: job_id → crawl_jobs.id; assignment_id → assignments.id
- **Lifecycle**: pending → running → success|failed (failed can be retried back to pending)

### crawl_results

- **Fields**: id (uuid), job_id (uuid), assignment_id (string), fetched_at, payload_json (text), summary (nullable), content_hash (nullable)
- **Relationships**: job_id → crawl_jobs.id; assignment_id → assignments.id
- **Uniqueness**: (assignment_id, job_id) unique

## Notes

- `selection_json` stores the chosen course/class/assignment tree for traceability.
- `payload_json` stores raw data needed by grading; `summary` is for quick UI display.
