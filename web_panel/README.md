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
   pip install -r ../requirements.txt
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
uvicorn web_panel.main:app --reload
```

Access the dashboard at [http://127.0.0.1:8000](http://127.0.0.1:8000).
Autograde UI is available at [http://127.0.0.1:8000/autograde](http://127.0.0.1:8000/autograde).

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
PYTHONPATH=. pytest tests/web_panel/
```
