# Chaoxing Homework Control Panel

A web-based interface for managing the Chaoxing Homework grading system.

## Features

- **Configuration Management**: View and edit system settings (LLM, Crawler, Grading, Network).
- **Task Management**: Start and monitor crawling and grading tasks with real-time logs.
- **Authentication**: Secure login for administrators.
- **Course Crawl Flow**: Login to Chaoxing, fetch courses/classes/assignments, and launch crawl jobs.
- **Autograde UI**: Access a dedicated autograde page to configure, launch, and monitor runs.

## Setup

1. **Install Dependencies**:
   ```bash
   uv sync --frozen
   ```

2. **Set Initial Credentials**:
   Set environment variables for the first run (optional, defaults to `admin` / `admin`):
   ```bash
   export ADMIN_USER="admin"
   export ADMIN_PASSWORD="secure_password"
   ```

## Running the Panel

Start the server using Uvicorn:

```bash
.venv/bin/uvicorn web_panel.main:app --host 127.0.0.1 --no-proxy-headers
```

Access the dashboard at [http://127.0.0.1:8000](http://127.0.0.1:8000).
Autograde UI is available at [http://127.0.0.1:8000/autograde](http://127.0.0.1:8000/autograde).

## Local storage and authentication

- Set a strong `ADMIN_PASSWORD` before the first launch. Startup creates a missing account only. Changing the variable does not reset an existing password.
- The login form uses `POST /token`. Requests may use a Bearer token or the HttpOnly cookie. `GET /auth/me` checks the session. `POST /auth/logout` clears the cookie. Discard the token locally on logout. A separately held token remains valid until expiry.
- Keep `DISABLE_AUTH` unset behind a reverse proxy. Setting it to `true` only bypasses login for a direct loopback peer with no forwarding headers.
- Set `SECRET_KEY` for JWT signing and a separate high-entropy `ENCRYPTION_KEY` for stored credentials. Otherwise the service creates `jwt.key` and `storage.key` under `WEB_PANEL_DATA_DIR` (default `~/.local/share/chaoxing`). Keep these keys private and back them up separately. Changing the storage key without re-encryption makes stored credentials unreadable.
- The default database is `sqlite:///./web_panel.db`. Override it via `DATABASE_URL`. `DATA_ROOT_DIR` seeds the initial homework directory and `LOG_DIR` controls task logs. Use a single service process per database because startup marks running jobs as interrupted.
- `write_grading_comments` enables a maximum of 500 characters in 作业批语. Ambiguous name matches, conflicting IDs and answers flagged for manual review leave the template row untouched.

## Development

- **Backend**: FastAPI (Python)
- **Frontend**: HTML/JS + Bootstrap (Jinja2 Templates)
- **Database**: SQLite (`web_panel.db`)

## Course Crawl API (Summary)

- `POST /chaoxing/session/password`
- `GET /chaoxing/session/qr`
- `POST /chaoxing/session/qr/confirm`
- `GET /courses`
- `GET /courses/{course_id}/classes`
- `GET /classes/{class_id}/assignments`
- `POST /crawl/jobs`

### Running Tests

```bash
.venv/bin/pytest
```
