# Autograde UI Coverage Checklist

## Core Access

- [x] Admin login available
- [x] Autograde entry visible in dashboard navigation
- [x] Autograde page accessible only after admin auth

## Configuration

- [x] View configs (GET /configs)
- [x] Update configs (PUT /configs)

## Task Management

- [x] Task list (GET /tasks)
- [x] Start task (POST /tasks)
- [x] Single active task guard (409 handling)
- [x] Task detail page (GET /tasks/{task_id})
- [x] Cancel task (POST /tasks/{task_id}/cancel)
- [x] Retry task (POST /tasks/{task_id}/retry)
- [x] Resume task (POST /tasks/{task_id}/resume)

## Logs

- [x] Stream logs (GET /tasks/{task_id}/logs)
- [x] Download logs (GET /tasks/{task_id}/logs/download)
- [x] Clear logs (DELETE /tasks/{task_id}/logs)

## Results

- [x] Result summary view (GET /tasks/{task_id}/results)
- [x] Per-item result view (GET /tasks/{task_id}/results)
- [x] Download results (GET /tasks/{task_id}/results/download)

## Course Crawl & Selection

- [x] Login with password (POST /chaoxing/session/password)
- [x] Fetch QR code (GET /chaoxing/session/qr)
- [x] Confirm QR login (POST /chaoxing/session/qr/confirm)
- [x] Clear session (DELETE /chaoxing/session)
- [x] List courses (GET /courses)
- [x] List classes (GET /courses/{course_id}/classes)
- [x] List assignments (GET /classes/{class_id}/assignments)
- [x] Create crawl job (POST /crawl/jobs)
- [x] List crawl jobs (GET /crawl/jobs)
- [x] Crawl job detail (GET /crawl/jobs/{job_id})
- [x] Crawl job items (GET /crawl/jobs/{job_id}/items)
- [x] Crawl job progress (GET /crawl/jobs/{job_id}/progress)

## UX Rules

- [x] User-friendly error messages only
- [x] Visible status updates within 10 seconds
