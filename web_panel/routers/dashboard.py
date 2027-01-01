from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, literal, select, union_all
from sqlalchemy.orm import Session

from .. import dependencies, models, schemas
from ..services.assignment_stats import latest_results, review_counts

router = APIRouter(tags=["Dashboard"], dependencies=[Depends(dependencies.get_current_user)])


@router.get("/dashboard/metrics", response_model=schemas.DashboardMetrics)
def dashboard_metrics(days: int = Query(7, ge=7, le=30), db: Session = Depends(dependencies.get_db)):
    today = datetime.now(timezone.utc).date()
    first = today - timedelta(days=days - 1)
    trends = {(first + timedelta(days=i)).isoformat(): {} for i in range(days)}

    # Crawl jobs also have a Task with the same ID. Include legacy unmirrored jobs.
    task, job = models.Task, models.CrawlJob
    executions = union_all(
        select(task.type, task.status, func.coalesce(task.end_time, task.start_time).label("ts")),
        select(literal("crawl"), job.status, func.coalesce(job.end_time, job.start_time)).where(
            ~select(task.id).where(task.id == job.id).exists()
        ),
    ).subquery()
    cols = executions.c
    totals = dict(db.query(cols.status, func.count()).group_by(cols.status).all())
    day = func.date(cols.ts)
    rows = (
        db.query(day, cols.type, cols.status, func.count())
        .filter(
            cols.type.in_(("crawl", "grade", "upload")),
            cols.status.in_(("success", "failed")),
            day.between(first.isoformat(), today.isoformat()),
        )
        .group_by(day, cols.type, cols.status)
    )
    for date, kind, status, count in rows:
        trend = trends[date]
        trend[f"{kind}_{status}"] = count
        total = f"total_{status}"
        trend[total] = trend.get(total, 0) + count

    summary = schemas.DashboardSummary(
        total_tasks=sum(totals.values()),
        running_tasks=totals.get("running", 0),
        pending_tasks=totals.get("pending", 0),
        success_tasks=totals.get("success", 0),
        failed_tasks=totals.get("failed", 0),
    )
    assignment = models.Assignment
    graded = set(db.scalars(select(assignment.id).where(assignment.status == "graded")))
    summary.uploaded_assignments = db.query(assignment).filter(assignment.upload_status == "已上传").count()
    for key, payload in latest_results(db):
        summary.crawled_assignments += 1
        if payload.get("graded") is True:
            graded.add(key)
        if review_counts(payload)[0]:
            summary.manual_review_assignments += 1
    summary.graded_assignments = len(graded)
    return schemas.DashboardMetrics(
        days=days,
        summary=summary,
        daily_trends=[schemas.DailyTrend(date=date, **values) for date, values in trends.items()],
    )
