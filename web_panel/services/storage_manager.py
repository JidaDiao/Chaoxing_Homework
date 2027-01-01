"""Only manage known cache files and task directories under the configured root."""

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import time
from threading import RLock

from sqlalchemy import text

from .. import models, schemas
from ..config_provider import config_provider
from .workspaces import child, successful_grades, workspace_lock


cache_lock = RLock()
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".img"}


def _limit(name, default):
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


def cache_limits():
    return _limit("IMAGE_CACHE_MAX_MB", 200) * 1024 * 1024, _limit("IMAGE_CACHE_MAX_FILES", 1000)


@dataclass(frozen=True)
class Entry:
    category: str
    path: Path
    size: int
    modified: float
    metadata: tuple[Path, ...] = ()

    def remove(self, root):
        folder = "_image_cache" if self.category == "image_cache" else "_tasks"
        parent = child(root, folder)
        if self.path != child(parent, self.path.name):
            raise ValueError("清理路径越界")
        if self.category == "image_cache":
            self.path.unlink()
            for meta in self.metadata:
                child(parent, meta.name).unlink(missing_ok=True)
        elif self.category == "empty_upload_dir":
            self.path.rmdir()
        elif self.category == "redundant_task_dir":
            shutil.rmtree(self.path)


def _entries(root, name):
    folder = root / name
    if folder.is_symlink() or not folder.is_dir():
        return
    for path in folder.iterdir():
        if not path.is_symlink() and path.resolve().parent == folder:
            yield path


def images(root):
    for path in _entries(root, "_image_cache"):
        if path.suffix.lower() not in IMAGE_SUFFIXES or not path.is_file():
            continue
        try:
            stat = path.stat()
            # Original panel builds used <hash>.json. Also accept both .meta conventions.
            metadata = tuple(
                p
                for p in (
                    path.with_suffix(".json"),
                    path.with_suffix(".meta"),
                    path.with_name(path.name + ".meta"),
                )
                if not p.is_symlink() and p.is_file()
            )
            size = stat.st_size + sum(p.stat().st_size for p in metadata)
            yield Entry("image_cache", path, size, stat.st_mtime, metadata)
        except FileNotFoundError:
            continue


def trim_cache(root):
    with cache_lock:
        max_bytes, max_files = cache_limits()
        entries = sorted(images(root), key=lambda e: (e.modified, e.path.name))
        size = sum(e.size for e in entries)
        for i, entry in enumerate(entries):
            if size <= max_bytes and len(entries) - i <= max_files:
                break
            entry.remove(root)
            size -= entry.size


def _measure(folder):
    size = 0
    modified = folder.stat().st_mtime
    safe = True
    empty = True
    for path in folder.rglob("*"):
        empty = False
        if path.is_symlink() or (path.is_dir() and path.is_mount()):
            safe = False
            continue
        stat = path.stat()
        modified = max(modified, stat.st_mtime)
        if path.is_file():
            size += stat.st_size
    return size, modified, safe, empty


def task_entries(db, root):
    # Same ordering as the grade reader. Unknown folders and unassociated
    # successes are kept even when the retention period is zero.
    latest = {}
    history = set()
    for task_id, assignment_id in successful_grades(db):
        if assignment_id in latest:
            history.add(task_id)
        else:
            latest[assignment_id] = task_id
    protected = set(latest.values())
    task = models.Task
    tasks = {key: (kind, state) for key, kind, state in db.query(task.id, task.type, task.status)}
    active = {key for key, (_, state) in tasks.items() if state in ("running", "pending")}
    job = models.CrawlJob
    active.update(key for (key,) in db.query(job.id).filter(job.status.in_(("running", "pending"))))
    protected.update(active)
    uploads = {k for k, (t, _) in tasks.items() if t == "upload"}
    for folder in _entries(root, "_tasks"):
        if not folder.is_dir() or folder.is_mount():
            continue
        key = folder.name
        size, mtime, safe, empty = _measure(folder)
        category = "protected"
        # Batch uploads use <task UUID>-<assignment ID>. IDs can contain hyphens.
        base = key.removeprefix("upload_")
        prefixes = {value[:i] for value in (key, base) for i, char in enumerate(value) if char == "-"}
        if safe and key not in protected and base not in protected and active.isdisjoint(prefixes):
            owner = (
                key if key in tasks else max(uploads.intersection(prefixes | {base}), key=len, default=None)
            )
            kind, state = tasks.get(owner, (None, None))
            if empty and (kind == "upload" or (owner is None and key.startswith("upload_"))):
                category = "empty_upload_dir"
            elif key in history or state in ("failed", "stopped"):
                category = "redundant_task_dir"
        yield Entry(category, folder, size, mtime)


def _snapshot(db, root, label):
    byte_limit, count_limit = cache_limits()
    stats = schemas.StorageStats(
        data_root_dir=label,
        image_cache_max_bytes=byte_limit,
        image_cache_max_files=count_limit,
    )
    candidates = []
    for entry in task_entries(db, root):
        stats.tasks_total_dirs += 1
        stats.tasks_total_bytes += entry.size
        if entry.category == "protected":
            stats.protected_dirs += 1
            continue
        if entry.category == "empty_upload_dir":
            stats.empty_upload_dirs += 1
        else:
            stats.redundant_history_dirs += 1
        candidates.append(entry)
    for entry in images(root):
        stats.image_cache_files += 1
        stats.image_cache_bytes += entry.size
        candidates.append(entry)
    stats.total_bytes = stats.image_cache_bytes + stats.tasks_total_bytes
    return stats, candidates


def inspect_storage(db, request=None):
    with workspace_lock, cache_lock:
        label = str(config_provider.get("data_root_dir", "./homework") or "./homework")
        root = Path(label).resolve()
        if request and not request.dry_run and db.get_bind().dialect.name == "sqlite":
            # Resume/start cannot turn a candidate into a live task during deletion.
            db.execute(text("BEGIN IMMEDIATE"))
        try:
            stats, entries = _snapshot(db, root, label)
            if request is None:
                return stats
            cutoff = time.time_ns() - request.retention_days * 86400 * 10**9
            enabled = {
                "image_cache": request.clean_image_cache,
                "empty_upload_dir": request.clean_empty_upload_dirs,
                "redundant_task_dir": request.clean_redundant_task_dirs,
            }
            items = []
            for entry in sorted(entries, key=lambda e: e.path):
                if not enabled[entry.category]:
                    continue
                if entry.category != "empty_upload_dir" and entry.modified * 10**9 > cutoff:
                    continue
                if not request.dry_run:
                    entry.remove(root)
                items.append(
                    schemas.StorageCleanupItem(
                        category=entry.category,
                        path=entry.path.relative_to(root).as_posix(),
                        bytes=entry.size,
                    )
                )
            return schemas.StorageCleanupResult(
                dry_run=request.dry_run,
                removed_empty_upload_dirs=sum(i.category == "empty_upload_dir" for i in items),
                removed_image_cache_files=sum(i.category == "image_cache" for i in items),
                removed_redundant_task_dirs=sum(i.category == "redundant_task_dir" for i in items),
                protected_skipped_dirs=stats.protected_dirs,
                reclaimed_bytes=sum(item.bytes for item in items),
                items=items,
                stats_after=stats if request.dry_run else _snapshot(db, root, label)[0],
            )
        finally:
            if request and not request.dry_run:
                db.rollback()
