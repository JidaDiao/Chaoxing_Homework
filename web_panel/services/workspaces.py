"""Shared workspace boundaries for grading, uploads, score edits and cleanup."""

from pathlib import Path
from threading import RLock

from .. import models
from ..config_provider import config_provider


# The panel runs one process. Serialize filesystem publishes and snapshots across
# its worker threads. SQLite also serializes writes when task status can change.
workspace_lock = RLock()


def data_root():
    return Path(config_provider.get("data_root_dir", "./homework") or "./homework").resolve()


def child(directory: Path, name: str) -> Path:
    path = directory / name
    if (
        not name
        or name in (".", "..")
        or path.name != name
        or path.is_symlink()
        or path.resolve().parent != directory.resolve()
    ):
        raise ValueError("工作目录或文件路径不安全")
    return path


def task_directory(task_id: str):
    return child(child(data_root(), "_tasks"), task_id)


def successful_grades(db):
    task, meta = models.Task, models.TaskMeta
    return (
        db.query(task.id, meta.assignment_id)
        .join(meta, meta.task_id == task.id)
        .filter(task.type == "grade", task.status == "success", meta.assignment_id.isnot(None))
        .order_by(task.end_time.desc(), task.start_time.desc(), task.id.desc())
    )


def latest_workspace(db, assignment_id: str):
    row = successful_grades(db).filter(models.TaskMeta.assignment_id == assignment_id).first()
    if row:
        directory = task_directory(row.id)
        if directory.is_dir():
            return directory
    return None
