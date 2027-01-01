# Chaoxing Homework Control Panel

FastAPI serves the React + Tailwind SPA at `/` and serves its Vite assets under `/static/autograde-pro/`.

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
From the repository root, `make web` runs the same service. Set `PORT` to change the port. The panel reads the project `.env` before initializing SQLite and keys. Explicit environment variables take priority. Tests set `FASTAPI_TESTING=1` to skip this step.

## Local storage and authentication

- Set a strong `ADMIN_PASSWORD` before the first launch. Startup creates a missing account only. Changing the variable does not reset an existing password.
- The login form uses `POST /token`. Requests may use a Bearer token or the HttpOnly cookie. `GET /auth/me` checks the session. `POST /auth/logout` clears the cookie. Discard the token locally on logout. A separately held token remains valid until expiry.
- Keep `DISABLE_AUTH` unset behind a reverse proxy. Setting it to `true` only bypasses login for a direct loopback peer with no forwarding headers.
- Set `SECRET_KEY` for JWT signing and a separate high-entropy `ENCRYPTION_KEY` for stored credentials. Otherwise the service creates `jwt.key` and `storage.key` under `WEB_PANEL_DATA_DIR` (default `~/.local/share/chaoxing`). Keep these keys private and back them up separately. Changing the storage key without re-encryption makes stored credentials unreadable.
- The default database is `sqlite:///./web_panel.db`. Override it via `DATABASE_URL`. `DATA_ROOT_DIR` seeds the initial homework directory and `LOG_DIR` controls task logs. Use a single service process per database because startup marks running jobs as interrupted.
- `write_grading_comments` enables a maximum of 500 characters in 作业批语. Ambiguous name matches, conflicting IDs and answers flagged for manual review leave the template row untouched.

## Development

- **Backend**: FastAPI (Python)
- **Frontend**: React, TypeScript, Tailwind and Vite in `src/autograde-pro/`
- **Database**: SQLite (`web_panel.db`)

## Course Crawl API (Summary)

- `POST /chaoxing/session/password`
- `GET /chaoxing/session/qr`
- `POST /chaoxing/session/qr/confirm`
- `GET /courses`
- `GET /courses/{course_id}/classes`
- `GET /classes/{class_id}/assignments`
- `POST /crawl/jobs`

## Metrics, scores and storage

Read endpoints require a signed-in user. Score changes and cleanup (including previews) require the administrator selected by `ADMIN_USER`. Missing authentication returns 401 and insufficient privileges return 403.

- `GET /dashboard/metrics?days=7` accepts 7–30 days. Summary totals cover all records. The daily series uses UTC completion dates with a start-date fallback and zeroes for missing dates. Each crawl job mirrored in the task table counts once.
- `GET /assignments/{assignment_id}/scores` lists students from the latest successful grade. The effective score for each student uses the manual override, then the normalized score, then the original score. Unscored students count toward the roster only. Scores below 60 and at least 90 are flagged. A missing assignment returns 404 and a missing workspace returns an empty overview.
- `PUT /assignments/{assignment_id}/scores` accepts a nonempty batch such as `{"overrides":[{"name":"张三","score":85,"scoring_criteria":"已核验","clear_manual_review":true}]}`. Use the exact student key from GET and a finite number from 0 to 100. An omitted or null comment retains the existing comment. Pending reviews stay out of Excel until cleared. The panel stores timestamps and changes in `manual_score_overrides.json` in the grade workspace. Upload penalties apply to a fresh copy only. Regrading creates a new workspace.
- `POST /assignments/plagiarism-review` accepts optional `required_keywords` and `assignment_required_keywords`. An assignment-specific list replaces the default list. Each rule is a case-sensitive regular expression checked on each non-attachment answer. Prefix a literal string with `literal:`. Unsupported expressions return 422. With no rules the panel applies no course-specific requirements.
- `GET /storage/stats` reports managed task and image-cache space, including paired image metadata. `IMAGE_CACHE_MAX_MB` and `IMAGE_CACHE_MAX_FILES` default to 200 MiB and 1,000 images. Oldest entries are evicted first.
- Preview `POST /storage/cleanup` with `{"dry_run":true,"retention_days":7}` before setting `dry_run` to false. The switches `clean_empty_upload_dirs`, `clean_image_cache` and `clean_redundant_task_dirs` default to true. Empty upload folders are eligible immediately. Retention applies to cached images and failed, stopped or superseded grade workspaces. Active and queued tasks, the latest successful grade per assignment and unrecognized directories are preserved. Preview counts describe candidates and `stats_after` shows actual disk state.

## Verification

Run from the repository root.

```bash
make test
make lint
make frontend-build
node --test src/autograde-pro/manual-review.smoke.mjs
```

The test suite uses a temporary SQLite database and temporary key, homework and log directories. It mocks external services. The frontend target runs `npm ci`, `npx tsc --noEmit` and `npm run build` in `src/autograde-pro/`. Commit the corresponding build under `src/static/autograde-pro/` with UI changes.
