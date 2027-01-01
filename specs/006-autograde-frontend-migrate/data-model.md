# Data Model: Autograde Frontend Migration

## Entities

### Autograde Task
Represents a single autograde run initiated by an administrator.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `id` | string | required, unique | Task identifier |
| `type` | string | required | `crawl` or `grade` |
| `status` | string | required | `pending`, `running`, `success`, `failed`, `canceled` |
| `start_time` | datetime | required | Task start timestamp |
| `end_time` | datetime | optional | Task completion timestamp |
| `error_message` | string | optional | User-friendly error summary |
| `result_summary_id` | string | optional | Reference to summary results |

**State transitions**: `pending` → `running` → (`success` | `failed` | `canceled`).

### Course
Represents a course context for crawl or grading.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `id` | string | required, unique | Course identifier |
| `name` | string | required | Course name |
| `term` | string | optional | Term or semester |

### Assignment
Represents a specific assignment within a course/class.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `id` | string | required, unique | Assignment identifier |
| `course_id` | string | required | Parent course |
| `class_id` | string | optional | Teaching class identifier |
| `title` | string | required | Assignment title |
| `due_at` | datetime | optional | Due time |

### Grading Configuration
Represents the set of grading options selected for a run.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `id` | string | required, unique | Configuration identifier |
| `name` | string | required | Human-readable label |
| `parameters` | object | required | Key-value grading options |

### Result Summary
Represents aggregated results for a completed task.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `id` | string | required, unique | Summary identifier |
| `task_id` | string | required | Associated task |
| `total_count` | integer | required | Total items processed |
| `success_count` | integer | required | Successful items |
| `failure_count` | integer | required | Failed items |
| `average_score` | number | optional | Average score across items |
| `output_path` | string | optional | Location for detailed outputs |

### Result Item
Represents per-item output details for a completed task.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `id` | string | required, unique | Item identifier |
| `task_id` | string | required | Associated task |
| `assignment_id` | string | required | Associated assignment |
| `status` | string | required | `success` or `failed` |
| `score` | number | optional | Result score if available |
| `detail` | string | optional | User-facing detail text |

## Relationships

- A **Course** has many **Assignments**.
- An **Autograde Task** produces one **Result Summary** and many **Result Items**.
- A **Result Item** references a single **Assignment**.
- A **Grading Configuration** is selected by an **Autograde Task** (one-to-one per run).
