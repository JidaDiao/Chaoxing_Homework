from datetime import datetime
import os
from types import SimpleNamespace
import time

from web_panel import database, models
from web_panel.routers import course_crawl


def test_cleanup_preserves_latest_and_live_tasks(panel, tmp_path):
    root = tmp_path / "data"
    tasks = root / "_tasks"
    cache = root / "_image_cache"
    cache.mkdir(parents=True)
    (cache / "first.png").write_bytes(b"image")
    (cache / "first.meta").write_bytes(b"meta")
    (cache / "second.png").write_bytes(b"another")
    old = time.time() - 10 * 86400
    os.utime(cache / "first.png", (old, old))
    protected = {"latest", "other", "busy", "queue", "batch-a", "unknown", "upload_busy"}
    with database.SessionLocal() as db:
        for key, kind, state in [
            ("prior", "grade", "success"),
            ("latest", "grade", "success"),
            ("other", "grade", "success"),
            ("failed", "grade", "failed"),
            ("stop", "grade", "stopped"),
            ("busy", "grade", "running"),
            ("batch", "upload", "running"),
            ("queue", "grade", "pending"),
            ("upload_busy", "upload", "pending"),
            ("done", "upload", "success"),
        ]:
            db.add(
                models.Task(
                    id=key, type=kind, status=state, end_time=datetime(2026, 1, 1 if key == "prior" else 2)
                )
            )
            db.add(models.TaskMeta(task_id=key, assignment_id="b" if key == "other" else "a"))
        db.commit()
    for key in protected | {"prior", "failed", "stop", "done-b", "upload_old"}:
        folder = tasks / key
        folder.mkdir(parents=True)
        if key not in {"done-b", "upload_old", "upload_busy"}:
            (folder / "file").write_bytes(b"data")
    stats = panel.get("/storage/stats").json()
    assert stats["tasks_total_dirs"] == 12
    assert stats["protected_dirs"] == len(protected)
    assert stats["empty_upload_dirs"] == 2 and stats["redundant_history_dirs"] == 3
    assert stats["image_cache_files"] == 2 and stats["image_cache_bytes"] == 16
    assert stats["total_bytes"] == 52
    assert stats["image_cache_max_files"] == 1000 and stats["image_cache_max_bytes"] == 200 * 1024 * 1024
    for invalid in [{"retention_days": -1}, {"dry_run": "false"}, {"bad": 1}]:
        assert panel.post("/storage/cleanup", json=invalid).status_code == 422

    preview = panel.post("/storage/cleanup", json={}).json()
    assert preview["dry_run"] and preview["stats_after"] == stats
    assert preview["removed_empty_upload_dirs"] == 2
    assert preview["removed_image_cache_files"] == 1 and preview["removed_redundant_task_dirs"] == 0
    assert preview["reclaimed_bytes"] == 9 and (cache / "first.meta").exists()
    body = {"retention_days": 0, "dry_run": False, "clean_image_cache": False}
    removed = panel.post("/storage/cleanup", json=body).json()
    assert {item["path"] for item in removed["items"]} == {
        "_tasks/failed",
        "_tasks/stop",
        "_tasks/prior",
        "_tasks/upload_old",
        "_tasks/done-b",
    }
    assert removed["reclaimed_bytes"] == 12 and removed["protected_skipped_dirs"] == len(protected)
    assert removed["stats_after"] == panel.get("/storage/stats").json()
    assert {p.name for p in tasks.iterdir()} == protected
    assert panel.post("/storage/cleanup", json=body).json()["items"] == []
    cleanup = panel.post("/storage/cleanup", json={"dry_run": False}).json()
    assert cleanup["removed_image_cache_files"] == 1 and not (cache / "first.meta").exists()
    assert (cache / "second.png").exists()


def test_cleanup_refuses_linked_paths(panel, tmp_path):
    root = tmp_path / "data"
    directory = root / "_tasks" / "failed"
    directory.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "victim.png"
    victim.write_bytes(b"must survive")
    (root / "_image_cache").symlink_to(outside, target_is_directory=True)
    (directory / "link").symlink_to(outside, target_is_directory=True)
    (directory.parent / "upload_out").symlink_to(outside, target_is_directory=True)
    with database.SessionLocal() as db:
        db.add(models.Task(id="failed", type="grade", status="failed"))
        db.commit()
    result = panel.post("/storage/cleanup", json={"dry_run": False, "retention_days": 0})
    assert result.json()["items"] == [] and directory.exists()
    assert victim.read_bytes() == b"must survive"
    assert (
        panel.get("/assignments/plagiarism-image", params={"url": "https://p.chaoxing.com/x.png"}).status_code
        == 409
    )


def test_image_cache_eviction(panel, tmp_path, monkeypatch):
    cache = tmp_path / "data" / "_image_cache"
    monkeypatch.setenv("IMAGE_CACHE_MAX_FILES", "1")
    response = SimpleNamespace(headers={}, content=b"\x89PNG\r\n\x1a\nmock", raise_for_status=lambda: None)
    monkeypatch.setattr(course_crawl.requests, "get", lambda *args, **kwargs: response)

    def fetch(name):
        result = panel.get("/assignments/plagiarism-image", params={"url": "https://p.chaoxing.com/" + name})
        assert result.content == response.content

    fetch("first.png")
    (first,) = cache.glob("*.png")
    os.utime(first, (1, 1))
    fetch("next.png")
    assert not first.exists() and not first.with_suffix(".json").exists()
    assert len(list(cache.iterdir())) == 2
    monkeypatch.setenv("IMAGE_CACHE_MAX_MB", "1")
    response.content += b"x" * 1024 * 1024
    fetch("oversize.png")
    assert panel.get("/storage/stats").json()["image_cache_files"] == 0
    assert not list(cache.iterdir())
