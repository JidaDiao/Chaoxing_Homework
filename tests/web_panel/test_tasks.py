from web_panel import database, models
from web_panel.main import startup_event


def test_task_lifecycle(client):
    res = client.post("/tasks/", json={"type": "crawl"})
    assert res.status_code == 202
    task = res.json()
    assert task["type"] == "crawl" and task["status"] == "running"
    queued = client.post("/tasks/", json={"type": "grade"})
    assert queued.status_code == 202 and queued.json()["status"] == "pending"
    assert any(t["id"] == task["id"] for t in client.get("/tasks/").json())
    stream = client.get(f"/tasks/{task['id']}/logs")
    assert stream.status_code == 200 and "text/event-stream" in stream.headers["content-type"]
    client.portal.call(_finish_tasks)


async def _finish_tasks():
    import asyncio
    from web_panel.services.task_manager import task_manager

    while task_manager._task_futures:
        await asyncio.wait_for(asyncio.gather(*task_manager._task_futures.values()), timeout=5)


def test_restart_recovers_running_tasks(client):
    with database.SessionLocal() as db:
        records = [
            models.Task(type="grade"),
            models.CrawlJob(user_id=1, selection_json="{}"),
            models.CrawlJobItem(job_id="j", assignment_id="a"),
        ]
        for row in records:
            row.status = "running"
        db.add_all(records)
        db.commit()
        startup_event()
        for row in records:
            db.refresh(row)
            assert row.status == "failed" and row.error_message == "服务重启导致任务中断"
