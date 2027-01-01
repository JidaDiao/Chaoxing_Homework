# Data Model

## Database Schema (SQLite)

### Users Table (`users`)
Stores administrator credentials.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `id` | Integer | PK, Auto-increment | Unique user ID |
| `username` | String | Unique, Not Null | Login username |
| `hashed_password` | String | Not Null | Bcrypt hashed password |
| `created_at` | DateTime | Default Now | Creation timestamp |

### Configuration Table (`configs`)
Stores key-value pairs for application settings.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `key` | String | PK | Unique setting key (e.g., `max_workers`) |
| `value` | String | Not Null | JSON serialized value |
| `type` | String | Not Null | Data type (int, str, bool, list, dict) |
| `description` | String | Nullable | Helper text for UI |
| `group` | String | Not Null | Category (LLM, Crawler, Grading, Network) |
| `updated_at` | DateTime | On Update Now | Last modification time |

### Tasks Table (`tasks`)
Stores history of background jobs.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `id` | String | PK (UUID) | Unique task ID |
| `type` | String | Not Null | `crawl` or `grade` |
| `status` | String | Not Null | `pending`, `running`, `success`, `failed` |
| `start_time` | DateTime | Default Now | Execution start time |
| `end_time` | DateTime | Nullable | Execution end time |
| `log_path` | String | Nullable | Path to persistent log file (if any) |
| `error_message` | String | Nullable | Short error summary if failed |

## In-Memory Models (Pydantic)

### `ConfigUpdate`
- `key`: str
- `value`: Any

### `TaskCreate`
- `type`: str (Enum: crawl, grade)

### `TaskResponse`
- `id`: UUID
- `type`: str
- `status`: str
- `start_time`: datetime
- `duration`: Optional[timedelta]

### `UserLogin`
- `username`: str
- `password`: str
