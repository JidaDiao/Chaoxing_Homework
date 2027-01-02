import asyncio
import hashlib
import json
import logging
import mimetypes
import re
import threading
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar, copy_context
from pathlib import Path
import uuid
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple

from sqlalchemy.orm import Session
from .. import models, schemas, crud, database
from ..config_provider import config_provider
from .logger import task_logger, QueueHandler
from core.browser import BrowserManager
from core.homework import compute_question_fingerprint, merge_results, question_keys
from .scores import ScoreBook
from .rubric_service import RubricService, Conflict, ConfirmationRequired
from .workspaces import child, task_directory, workspace_lock
from crawler.processor import HomeworkProcessor, UploadUnconfirmed
from grader.file_manager import FileManager

# Import real system components
import sys
sys.path.append(str(Path(__file__).resolve().parent.parent.parent))

from crawler.crawler import ChaoxingCrawler

# Setup root logger capture
root_logger = logging.getLogger()
foreground_task = ContextVar("foreground_task", default=False)
task_context_id: ContextVar[Optional[str]] = ContextVar("task_context_id", default=None)


class TaskLogFilter(logging.Filter):
    def __init__(self, task_id: str):
        super().__init__()
        self._task_id = task_id

    def filter(self, record: logging.LogRecord) -> bool:
        record_task_id = getattr(record, "task_id", None)
        if record_task_id:
            return record_task_id == self._task_id
        current = task_context_id.get()
        return current == self._task_id

class ConfigWrapper:
    """Wraps config_provider to look like an argparse Namespace"""
    def __getattr__(self, name):
        # In the original args, some are lists, some are ints, etc.
        # config_provider handles the JSON loading.
        return config_provider.get(name)

class TaskManager:
    _instance = None
    _lock = asyncio.Lock()
    _progress_lock = threading.Lock()
    _running_tasks: Dict[str, str] = {}
    _task_futures: Dict[str, asyncio.Task] = {}
    _current_crawl_job_id: Optional[str] = None
    _current_crawl_job_future: Optional[asyncio.Task] = None
    _progress: Dict[str, Dict[str, Any]] = {}
    _log_handlers: Dict[str, List[logging.Handler]] = {}
    _log_paths: Dict[str, str] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(TaskManager, cls).__new__(cls)
            cls._instance._blocking_executor = ThreadPoolExecutor(
                max_workers=4,
                thread_name_prefix="task-blocking",
            )
        return cls._instance

    def _grade_options(self, db, assignment_id, **options):
        service = RubricService(db, assignment_id)
        current = service.show()
        if options.get("rubric_id") and options["rubric_id"] != current["id"]:
            raise Conflict("标准不属于当前作业或题目已变化")
        if options.get("auto_accept_oral") and not options.get("auto_approve"):
            raise ValueError("auto_accept_oral 需要 auto_approve")
        if current["status"] != "locked" and not options.get("auto_approve"):
            raise ConfirmationRequired("请先审阅并锁定评分标准")
        if current["status"] == "locked" and options.get("note") not in (None, current["teacher_note"]):
            raise Conflict("修改补充说明需先解锁")
        return {**options, "rubric_id": current["id"], "version": current.get("updated_at"),
                "fingerprint": current["question_fingerprint"]}

    async def start_task(self, task_type: str, db: Session, assignment_id: Optional[str] = None, **options):
        async with self._lock:
            grade_options = None
            if task_type == "grade" and assignment_id:
                grade_options = self._grade_options(db, assignment_id, **options)
            start = self._can_start_grade_task() if task_type == "grade" else not self._running_tasks
            create = self._start_task_now if start else self._queue_task
            return await create(db, task_type, assignment_id, grade_options)

    def _locked_snapshot(self, task_id, assignment_id, config):
        with database.SessionLocal() as db:
            saved = db.get(models.GradeRequest, task_id)
            options = json.loads(saved.options_json) if saved else {}
            service = RubricService(db, assignment_id)
            if saved and (options["fingerprint"] != service.fp or
                          options["version"] != service.show().get("updated_at")):
                raise Conflict("排队期间题目或标准已变化，请重新发起批改")
            for key, field in (("batch_size", "llm_batch_size"), ("concurrency", "llm_concurrency")):
                if options.get(key):
                    setattr(config, field, options[key])
            snapshot = service.for_grading(**{key: options[key] for key in (
                "rubric_id", "auto_approve", "auto_accept_oral", "note"
            ) if key in options})
            if saved and options["version"] != snapshot["updated_at"]:
                options.update(version=snapshot["updated_at"], rubric_id=snapshot["id"])
                saved.options_json = json.dumps(options)
                db.commit()
            return snapshot

    async def wait_for_task(self, db, task_id):
        future = self._task_futures.get(task_id)
        if task_id == self._current_crawl_job_id:
            future = self._current_crawl_job_future
        if future:
            await future
        db.expire_all()
        return db.get(models.Task, task_id)

    def _attach_log_handlers(self, task_id: str) -> Tuple[List[logging.Handler], str]:
        log_dir = Path(os.getenv("LOG_DIR", "logs"))
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = str(log_dir / f"task-{task_id}.log")
        queue = task_logger.create_queue(task_id)
        formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        log_filter = TaskLogFilter(task_id)

        queue_handler = QueueHandler(queue)
        queue_handler.setFormatter(formatter)
        queue_handler.addFilter(log_filter)

        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        file_handler.addFilter(log_filter)

        root_logger.setLevel(logging.INFO)
        root_logger.addHandler(queue_handler)
        root_logger.addHandler(file_handler)

        self._log_handlers[task_id] = [queue_handler, file_handler]
        self._log_paths[task_id] = log_path
        return self._log_handlers[task_id], log_path

    def _detach_log_handlers(self, task_id: str) -> None:
        handlers = self._log_handlers.pop(task_id, [])
        for handler in handlers:
            try:
                root_logger.removeHandler(handler)
            except Exception:
                pass
            try:
                handler.close()
            except Exception:
                pass
        task_logger.remove_queue(task_id)

    def _resolve_grade_parallelism(self) -> int:
        backend = str(config_provider.get("llm_backend", "responses") or "responses")
        if backend != "responses":
            return 1
        return max(1, int(config_provider.get("llm_concurrency", 1) or 1))

    def _has_running_non_grade(self) -> bool:
        return any(task_type != "grade" for task_type in self._running_tasks.values())

    def _can_start_grade_task(self, running_grade: Optional[int] = None) -> bool:
        if self._has_running_non_grade():
            return False
        if running_grade is None:
            running_grade = sum(1 for task_type in self._running_tasks.values() if task_type == "grade")
        return running_grade < self._resolve_grade_parallelism()

    async def _queue_task(self, db: Session, task_type: str, assignment_id: Optional[str], options=None) -> models.Task:
        task_id = str(uuid.uuid4())
        db_task = models.Task(
            id=task_id,
            type=task_type,
            status="pending",
            start_time=datetime.utcnow(),
        )
        db.add(db_task)
        if assignment_id:
            db.add(models.TaskMeta(task_id=task_id, assignment_id=assignment_id))
        if options:
            db.add(models.GradeRequest(task_id=task_id, options_json=json.dumps(options)))
        db.commit()
        db.refresh(db_task)
        return db_task

    async def _start_task_now(self, db: Session, task_type: str, assignment_id: Optional[str], options=None) -> models.Task:
        task_id = str(uuid.uuid4())
        db_task = models.Task(
            id=task_id,
            type=task_type,
            status="running",
            start_time=datetime.utcnow(),
        )
        db.add(db_task)
        if assignment_id:
            db.add(models.TaskMeta(task_id=task_id, assignment_id=assignment_id))
        if options:
            db.add(models.GradeRequest(task_id=task_id, options_json=json.dumps(options)))
        db.commit()
        db.refresh(db_task)
        handlers, log_path = self._attach_log_handlers(task_id)
        db_task.log_path = log_path
        db.commit()
        db.refresh(db_task)
        self._running_tasks[task_id] = task_type
        self._task_futures[task_id] = asyncio.create_task(self._run_task(task_id, task_type, assignment_id))
        self._set_progress(task_id, "running", 0, 0, "任务初始化")
        return db_task

    async def _start_existing_task(self, db: Session, task: models.Task) -> None:
        task.status = "running"
        task.error_message = None
        task.end_time = None
        task.start_time = datetime.utcnow()
        db.commit()
        db.refresh(task)

        handlers, log_path = self._attach_log_handlers(task.id)
        task.log_path = log_path
        db.commit()
        db.refresh(task)

        meta = crud.get_task_meta(db, task.id)
        assignment_id = meta.assignment_id if meta else None

        self._running_tasks[task.id] = task.type
        self._task_futures[task.id] = asyncio.create_task(
            self._run_task(task.id, task.type, assignment_id)
        )
        self._set_progress(task.id, "running", 0, 0, "任务初始化")

    def _resolve_grade_root(self, task_id: str) -> Path:
        return task_directory(task_id)

    def _prepare_grade_workspace(self, assignment_id: str, task_id: str) -> Path:
        db = database.SessionLocal()
        try:
            crawl_result = crud.get_latest_crawl_result_by_assignment(db, assignment_id)
            if not crawl_result:
                raise RuntimeError("未找到该作业的爬取结果")
            template = crud.get_import_template_by_assignment(db, assignment_id)
            if not template:
                raise RuntimeError("未找到该作业的导入模板")

            workspace = self._resolve_grade_root(task_id)
            workspace.mkdir(parents=True, exist_ok=True)

            payload = None
            try:
                payload = json.loads(crawl_result.payload_json)
            except Exception:
                payload = crawl_result.payload_json
            answer_path = workspace / "answer.json"
            with open(answer_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)

            filename = template.filename or f"{assignment_id}.xls"
            template_path = child(workspace, filename)
            with open(template_path, "wb") as handle:
                handle.write(bytes(template.content))

            return workspace
        finally:
            db.close()

    def _prepare_upload_template(
        self,
        assignment_id: str,
        task_id: str,
        db: Optional[Session] = None,
    ) -> Path:
        if db is None:
            with database.SessionLocal() as session:
                return self._prepare_upload_template(assignment_id, task_id, session)
        with workspace_lock:
            template = crud.get_import_template_by_assignment(db, assignment_id)
            if not template:
                raise RuntimeError("未找到该作业的导入模板")
            book = ScoreBook(db, assignment_id)
            if not book.directory:
                raise RuntimeError("未找到该作业的批改结果文件，请先批改")
            source = book.template_path(db, assignment_id)
            workspace = self._resolve_grade_root(task_id)
            if workspace == book.directory:
                raise ValueError("上传工作目录与批改目录冲突")
            workspace.mkdir(parents=True, exist_ok=True)
            target = child(workspace, template.filename or source.name)
            if any(workspace.iterdir()) or target.suffix.lower() != ".xls":
                raise ValueError("上传目录非空或模板格式不正确")
            try:
                shutil.copy2(source, target)
                book.write_template(workspace)
                return target
            except Exception:
                self._discard_upload(target)
                raise

    @staticmethod
    def _discard_upload(path):
        if path is None:
            return
        with workspace_lock:
            try:
                if path.parent != task_directory(path.parent.name) or path.suffix.lower() != ".xls":
                    return
                child(path.parent, path.name).unlink(missing_ok=True)
                path.parent.rmdir()  # Only remove an empty, dedicated upload directory.
            except (OSError, ValueError) as exc:
                logging.warning("保留未清理的上传目录: %s", exc)

    def _set_progress(
        self,
        task_id: str,
        status: str,
        total: int,
        completed: int,
        message: Optional[str] = None,
    ) -> None:
        safe_total = max(0, int(total))
        safe_completed = max(0, min(int(completed), safe_total if safe_total else int(completed)))
        percent = round((safe_completed / safe_total * 100), 2) if safe_total else 0.0
        payload = {
            "task_id": task_id,
            "status": status,
            "total": safe_total,
            "completed": safe_completed,
            "percent": percent,
            "message": message,
        }
        with self._progress_lock:
            self._progress[task_id] = payload

    def get_progress(self, task_id: str) -> Dict[str, Any]:
        with self._progress_lock:
            return self._progress.get(
                task_id,
                {
                    "task_id": task_id,
                    "status": "idle",
                    "total": 0,
                    "completed": 0,
                    "percent": 0.0,
                    "message": None,
                },
            )

    async def start_crawl_job(self, selection: schemas.Selection, user_id: int, db: Session):
        async with self._lock:
            running_job = crud.get_running_crawl_job(db)
            if self._current_crawl_job_id is not None or running_job:
                if running_job:
                    self._ensure_crawl_task(db, running_job)
                raise Exception("爬取任务正在运行中。")

            assignment_ids = crud.resolve_assignment_ids(db, selection)
            if not assignment_ids:
                raise ValueError("未选择任何作业")

            selection_json = json.dumps(selection.model_dump(exclude_none=True), ensure_ascii=False)
            job = crud.create_crawl_job(db, user_id, selection_json, retry_limit=3)
            for assignment_id in assignment_ids:
                crud.create_crawl_job_item(db, job.id, assignment_id)

            self._current_crawl_job_id = job.id
            db_task = models.Task(
                id=job.id,
                type="crawl",
                status="running",
                start_time=job.start_time or datetime.utcnow(),
            )
            db.add(db_task)
            db.commit()
            db.refresh(db_task)
            handlers, log_path = self._attach_log_handlers(job.id)
            db_task.log_path = log_path
            db.commit()
            db.refresh(db_task)
            self._current_crawl_job_future = asyncio.create_task(self._run_crawl_job(job.id, user_id))
            return job

    @staticmethod
    def _check_stopped(task_id):
        with database.SessionLocal() as session:
            row = session.get(models.Task, task_id)
            if row is not None and row.status == "stopped":
                raise asyncio.CancelledError()

    async def _run_task(self, task_id: str, task_type: str, assignment_id: Optional[str]):
        token = task_context_id.set(task_id)
        logging.info(f"开始执行任务: {task_type} (ID: {task_id})")
        self._set_progress(task_id, "running", 0, 0, "任务启动")
        status = "failed"
        error_msg: Optional[str] = None

        try:
            if os.getenv("FASTAPI_TESTING") == "1":
                logging.info("测试模式：跳过真实任务执行，仅做状态流转。")
                await asyncio.sleep(float(os.getenv("FASTAPI_TESTING_TASK_DELAY", "0.25")))
                status = "success"
                error_msg = None
            else:
                config = ConfigWrapper()
                if task_type == "crawl":
                    crawler = ChaoxingCrawler(config)
                    await crawler.run()
                elif task_type == "grade":
                    # Lazy import to avoid requiring grader deps for crawl-only usage.
                    from grader.homework_grader import HomeworkGrader

                    def progress_callback(total: int, completed: int, state: str, message: Optional[str]) -> None:
                        self._set_progress(task_id, state, total, completed, message)

                    homework_dirs = None
                    snapshot = None
                    if assignment_id:
                        snapshot = await asyncio.to_thread(self._locked_snapshot, task_id, assignment_id, config)
                        workspace = self._prepare_grade_workspace(assignment_id, task_id)
                        payload = FileManager.import_json_file(str(workspace / "answer.json"))
                        if (compute_question_fingerprint(payload) != snapshot["question_fingerprint"]
                                or list(question_keys(payload)) != snapshot["precheck"]["question_order"]):
                            raise Conflict("题目已变化，请重新确认标准")
                        homework_dirs = [str(workspace)]
                    grader = HomeworkGrader(
                        config=config,
                        progress_callback=progress_callback,
                        homework_dirs=homework_dirs,
                        locked_rubric=snapshot,
                    )
                    loop = asyncio.get_running_loop()
                    ctx = copy_context()
                    await loop.run_in_executor(self._blocking_executor, ctx.run, grader.run)
                    self._check_stopped(task_id)
                    if assignment_id:
                        self._set_assignment_graded(assignment_id, True, workspace)
                elif task_type == "upload":
                    if not assignment_id:
                        raise ValueError("缺少作业ID")
                    assignment_ids, penalties = self._parse_upload_assignment_ids(assignment_id)
                    if isinstance(assignment_ids, list):
                        await self._run_upload_batch_task(task_id, assignment_ids, penalties)
                    else:
                        await self._run_upload_task(task_id, assignment_ids, penalties.get(assignment_ids))
                else:
                    raise ValueError("未知任务类型")
                status = "success"
                error_msg = None
            
            logging.info(f"任务执行成功: {task_type}")
        except asyncio.CancelledError:
            logging.info("任务已取消: %s", task_id)
            status = "stopped"
            error_msg = "Cancelled by user"
        except Exception as e:
            logging.error(f"任务执行失败: {e}")
            status = "failed"
            error_msg = str(e)

        finally:
            current_progress = self.get_progress(task_id)
            total = int(current_progress.get("total", 0) or 0)
            completed = int(current_progress.get("completed", 0) or 0)
            if status == "success":
                self._set_progress(task_id, "success", total, total if total else completed, "任务完成")
            elif status == "failed":
                self._set_progress(task_id, "failed", total, completed, error_msg)
            elif status == "stopped":
                self._set_progress(task_id, "stopped", total, completed, error_msg)

            self._detach_log_handlers(task_id)
            
            db = database.SessionLocal()
            try:
                task = db.query(models.Task).filter(models.Task.id == task_id).first()
                if task and task.status != "stopped":
                    task.status = status
                    task.end_time = datetime.utcnow()
                    task.error_message = error_msg
                    db.commit()
            finally:
                db.close()
            
            async with self._lock:
                self._running_tasks.pop(task_id, None)
                self._task_futures.pop(task_id, None)
            task_context_id.reset(token)
            if not foreground_task.get():
                await self._start_next_pending()

    def _set_assignment_graded(self, assignment_id: str, graded: bool, workspace: Optional[Path] = None) -> None:
        db = database.SessionLocal()
        try:
            assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
            if assignment:
                assignment.status = "graded" if graded else "ungraded"
            result = crud.get_latest_crawl_result_by_assignment(db, assignment_id)
            if result:
                payload = json.loads(result.payload_json)
                if workspace is not None:
                    source = FileManager.import_json_file(str(workspace / "answer.json"))
                    if any(source.get(k) != payload.get(k) for k in ("题目", "学生回答", "student_meta")):
                        raise RuntimeError("批改期间答卷已更新，请重新批改")
                    details = FileManager.import_json_file(str(workspace / "original_student_score.json"))
                    meta = payload.setdefault("student_meta", {})
                    for name, detail in details.items():
                        if detail.get("needs_manual_review"):
                            meta.setdefault(name, {})["grading_review"] = True
                        elif name in meta:
                            meta[name].pop("grading_review", None)
                payload["graded"] = bool(graded)
                result.payload_json = json.dumps(payload, ensure_ascii=False)
                result.content_hash = hashlib.sha1(result.payload_json.encode("utf-8")).hexdigest()
                answers = payload.get("学生回答") if isinstance(payload, dict) else None
                if isinstance(answers, dict):
                    result.summary = f"{len(answers)} students"
            db.commit()
        finally:
            db.close()

    def _parse_upload_assignment_ids(self, assignment_id: str) -> tuple[list[str] | str, Dict[str, Dict[str, Any]]]:
        try:
            payload = json.loads(assignment_id)
        except Exception:
            return assignment_id, {}
        if isinstance(payload, list):
            cleaned = [str(item) for item in payload if item]
            if cleaned:
                return cleaned, {}
        if isinstance(payload, dict):
            raw_ids = payload.get("assignment_ids")
            penalties = payload.get("plagiarism_penalties")
            if isinstance(raw_ids, list):
                cleaned = [str(item) for item in raw_ids if item]
                if cleaned:
                    return cleaned, self._normalize_penalty_payload(penalties)
        return assignment_id, {}

    def _normalize_penalty_payload(self, value: Any) -> Dict[str, Dict[str, Any]]:
        if not isinstance(value, dict):
            return {}
        normalized: Dict[str, Dict[str, Any]] = {}
        for assignment_id, raw_penalty in value.items():
            if not isinstance(raw_penalty, dict):
                continue
            students = raw_penalty.get("students")
            if not isinstance(students, list):
                continue
            cleaned_students = sorted({str(name).strip() for name in students if str(name).strip()})
            if not cleaned_students:
                continue
            mode = str(raw_penalty.get("mode") or "cap").strip()
            amount = raw_penalty.get("amount", 59)
            try:
                amount = float(amount)
            except (TypeError, ValueError):
                amount = 59.0
            normalized[str(assignment_id)] = {
                "students": cleaned_students,
                "mode": mode,
                "amount": amount,
            }
        return normalized

    def _load_latest_scores(self, assignment_id: str, db: Session) -> Dict[str, float]:
        with workspace_lock:
            return ScoreBook(db, assignment_id).values()

    def _apply_plagiarism_penalty(
        self,
        assignment_id: str,
        template_path: Path,
        penalty: Dict[str, Any],
        db: Session,
    ) -> None:
        students = penalty.get("students")
        if not isinstance(students, list) or not students:
            return
        exempt_students = self._plagiarism_exempt_students()
        students = [
            student_name
            for student in students
            if (student_name := str(student).strip()) and student_name not in exempt_students
        ]
        if not students:
            return
        with workspace_lock:
            book = ScoreBook(db, assignment_id) if db is not None else None
            scores = book.values() if book else self._load_latest_scores(assignment_id, db)
        if not scores:
            return

        mode = str(penalty.get("mode") or "cap")
        try:
            amount = float(penalty.get("amount", 59))
        except (TypeError, ValueError):
            amount = 59.0

        adjusted = dict(scores)
        for student in students:
            if student not in adjusted:
                continue
            current = adjusted[student]
            if mode == "deduct":
                adjusted[student] = max(0.0, current - amount)
            else:
                adjusted[student] = min(current, amount)

        if book:
            book.write_template(template_path.parent, adjusted)
        else:
            FileManager.save_grades(adjusted, base_dir=str(template_path.parent))

    def _plagiarism_exempt_students(self) -> set[str]:
        raw_value = config_provider.get("plagiarism_exempt_students", []) or []
        if isinstance(raw_value, str):
            values = re.split(r"[\n,，、\s]+", raw_value)
        elif isinstance(raw_value, list):
            values = raw_value
        else:
            values = []
        return {str(name).strip() for name in values if str(name).strip()}

    async def _run_upload_task(
        self,
        task_id: str,
        assignment_id: str,
        penalty: Optional[Dict[str, Any]] = None,
    ) -> None:
        logging.info("开始上传模板: %s", assignment_id)
        db = database.SessionLocal()
        browser: Optional[BrowserManager] = None
        template_path: Optional[Path] = None
        try:
            assignment = db.query(models.Assignment).filter(models.Assignment.id == assignment_id).first()
            if not assignment or not assignment.review_url:
                raise RuntimeError("作业不存在或链接缺失")
            if assignment.status != "graded":
                raise RuntimeError("仅已批改作业可上传")
            template = crud.get_import_template_by_assignment(db, assignment_id)
            if not template:
                raise RuntimeError("未找到该作业的导入模板")

            admin_user = os.getenv("ADMIN_USER", "admin")
            user = crud.get_user(db, admin_user)
            if not user:
                raise RuntimeError("管理员用户不存在")
            session = crud.get_active_chaoxing_session(db, user.id)
            if not session:
                raise RuntimeError("学习通会话不存在或已失效")

            cookies = crud.session_cookies(session)
            browser = self._create_browser()
            browser.set_cookies(cookies)
            await browser.start()

            template_path = self._prepare_upload_template(assignment_id, task_id, db)
            if penalty:
                self._apply_plagiarism_penalty(assignment_id, template_path, penalty, db)
            max_attempts = 2
            request_timeout = float(config_provider.get("request_timeout", 10) or 10)

            for attempt in range(1, max_attempts + 1):
                generation = browser.generation
                started_at = datetime.utcnow()
                self._set_progress(task_id, "running", max_attempts, attempt - 1, f"上传尝试 {attempt}/{max_attempts}")
                try:
                    async with browser.new_context() as context:
                        processor = HomeworkProcessor(
                            context,
                            max_concurrent=1,
                            request_timeout=request_timeout,
                        )
                        self._check_stopped(task_id)
                        result = await processor.upload_import_template(
                            assignment.review_url,
                            assignment_id,
                            template_path,
                        )
                    if result.get("status") != "uploaded":
                        raise RuntimeError(result.get("message") or "上传失败")
                    finished_at = datetime.utcnow()
                    crud.create_upload_record(
                        db,
                        assignment_id=assignment_id,
                        status="success",
                        started_at=started_at,
                        finished_at=finished_at,
                        error_message=None,
                        attempt_no=attempt,
                    )
                    crud.update_assignment_upload_status(
                        db,
                        assignment_id=assignment_id,
                        status="已上传",
                        uploaded_at=finished_at,
                        upload_error=None,
                    )
                    self._set_progress(task_id, "running", max_attempts, attempt, "上传完成")
                    return
                except Exception as exc:
                    finished_at = datetime.utcnow()
                    error_message = str(exc)
                    crud.create_upload_record(
                        db,
                        assignment_id=assignment_id,
                        status="failed",
                        started_at=started_at,
                        finished_at=finished_at,
                        error_message=error_message,
                        attempt_no=attempt,
                    )
                    crud.update_assignment_upload_status(
                        db,
                        assignment_id=assignment_id,
                        status="上传失败",
                        uploaded_at=finished_at,
                        upload_error=error_message,
                    )
                    logging.warning("模板上传失败 (attempt %s/%s): %s", attempt, max_attempts, error_message)
                    if attempt >= max_attempts or isinstance(exc, UploadUnconfirmed):
                        raise
                    await self._recover_driver(browser, generation, cookies, exc)
        finally:
            self._discard_upload(template_path)
            db.close()
            if browser:
                await browser.stop()

    @staticmethod
    async def _recover_driver(browser, generation, cookies, exc):
        # Playwright also reports "Target page, context or browser has been closed"
        # for a single closed page. A retry already opens a fresh context.
        message = str(exc).lower().replace("target page, context or browser has been closed", "")
        disconnected = ("connection closed", "browser has been closed", "browser disconnected")
        if not browser.is_alive() or any(part in message for part in disconnected):
            browser.set_cookies(cookies)
            await browser.restart(generation)

    async def _run_upload_batch_task(
        self,
        task_id: str,
        assignment_ids: List[str],
        penalties: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> None:
        logging.info("开始批量上传模板: %s", len(assignment_ids))
        db = database.SessionLocal()
        browser: Optional[BrowserManager] = None
        try:
            admin_user = os.getenv("ADMIN_USER", "admin")
            user = crud.get_user(db, admin_user)
            if not user:
                raise RuntimeError("管理员用户不存在")
            session = crud.get_active_chaoxing_session(db, user.id)
            if not session:
                raise RuntimeError("学习通会话不存在或已失效")

            cookies = crud.session_cookies(session)
            browser = self._create_browser()
            browser.set_cookies(cookies)
            await browser.start()

            assignment_ids = list(dict.fromkeys(assignment_ids))
            total = len(assignment_ids)
            if total == 0:
                return

            request_timeout = float(config_provider.get("request_timeout", 10) or 10)
            concurrency = int(config_provider.get("upload_concurrency", 3) or 3)
            concurrency = max(1, min(concurrency, total))
            semaphore = asyncio.Semaphore(concurrency)
            progress_lock = asyncio.Lock()
            completed = 0
            failed = 0

            self._set_progress(task_id, "running", total, 0, f"准备上传 {total} 个作业")

            async def run_upload(assignment_id: str) -> None:
                nonlocal completed, failed
                template_path: Optional[Path] = None
                db_local: Optional[Session] = None
                async with semaphore:
                    try:
                        db_local = database.SessionLocal()
                        assignment = (
                            db_local.query(models.Assignment)
                            .filter(models.Assignment.id == assignment_id)
                            .first()
                        )
                        if not assignment or not assignment.review_url:
                            raise RuntimeError("作业不存在或链接缺失")
                        if assignment.status != "graded":
                            raise RuntimeError("仅已批改作业可上传")
                        template = crud.get_import_template_by_assignment(db_local, assignment_id)
                        if not template:
                            raise RuntimeError("未找到该作业的导入模板")

                        template_path = self._prepare_upload_template(
                            assignment_id,
                            f"{task_id}-{assignment_id}",
                            db_local,
                        )
                        penalty = (penalties or {}).get(assignment_id)
                        if penalty:
                            self._apply_plagiarism_penalty(assignment_id, template_path, penalty, db_local)
                        max_attempts = 2
                        for attempt in range(1, max_attempts + 1):
                            generation = browser.generation
                            started_at = datetime.utcnow()
                            try:
                                async with browser.new_context() as context:
                                    # A concurrent restart may have completed while waiting for the context.
                                    generation = browser.generation
                                    processor = HomeworkProcessor(
                                        context,
                                        max_concurrent=1,
                                        request_timeout=request_timeout,
                                    )
                                    self._check_stopped(task_id)
                                    result = await processor.upload_import_template(
                                        assignment.review_url,
                                        assignment_id,
                                        template_path,
                                    )
                                if result.get("status") != "uploaded":
                                    raise RuntimeError(result.get("message") or "上传失败")
                                finished_at = datetime.utcnow()
                                crud.create_upload_record(
                                    db_local,
                                    assignment_id=assignment_id,
                                    status="success",
                                    started_at=started_at,
                                    finished_at=finished_at,
                                    error_message=None,
                                    attempt_no=attempt,
                                )
                                crud.update_assignment_upload_status(
                                    db_local,
                                    assignment_id=assignment_id,
                                    status="已上传",
                                    uploaded_at=finished_at,
                                    upload_error=None,
                                )
                                return
                            except Exception as exc:
                                finished_at = datetime.utcnow()
                                error_message = str(exc)
                                crud.create_upload_record(
                                    db_local,
                                    assignment_id=assignment_id,
                                    status="failed",
                                    started_at=started_at,
                                    finished_at=finished_at,
                                    error_message=error_message,
                                    attempt_no=attempt,
                                )
                                crud.update_assignment_upload_status(
                                    db_local,
                                    assignment_id=assignment_id,
                                    status="上传失败",
                                    uploaded_at=finished_at,
                                    upload_error=error_message,
                                )
                                logging.warning(
                                    "模板上传失败 (attempt %s/%s) assignment %s: %s",
                                    attempt,
                                    max_attempts,
                                    assignment_id,
                                    error_message,
                                )
                                if attempt >= max_attempts or isinstance(exc, UploadUnconfirmed):
                                    raise
                                await self._recover_driver(browser, generation, cookies, exc)
                    except Exception as exc:
                        failed += 1
                        logging.warning("批量上传失败: %s -> %s", assignment_id, exc)
                    finally:
                        self._discard_upload(template_path)
                        if db_local:
                            db_local.close()
                        async with progress_lock:
                            completed += 1
                            self._set_progress(
                                task_id,
                                "running",
                                total,
                                completed,
                                f"已完成 {completed}/{total}",
                            )

            await asyncio.gather(*(run_upload(assignment_id) for assignment_id in assignment_ids))
            if failed:
                raise RuntimeError(f"部分作业上传失败: {failed}/{total}")
        finally:
            if browser:
                await browser.stop()
            db.close()

    async def _start_next_pending(self) -> None:
        async with self._lock:
            db = database.SessionLocal()
            try:
                pending_tasks = (
                    db.query(models.Task)
                    .filter(models.Task.status == "pending")
                    .order_by(models.Task.start_time.asc())
                    .all()
                )
                if not pending_tasks:
                    return

                running_types = list(self._running_tasks.values())
                if any(task_type != "grade" for task_type in running_types):
                    return

                grade_limit = self._resolve_grade_parallelism()
                running_grade = sum(1 for task_type in running_types if task_type == "grade")

                for next_task in pending_tasks:
                    if next_task.type != "grade":
                        if self._running_tasks:
                            continue
                        await self._start_existing_task(db, next_task)
                        break

                    if not self._can_start_grade_task(running_grade=running_grade):
                        break

                    await self._start_existing_task(db, next_task)
                    running_grade += 1
                    if running_grade >= grade_limit:
                        break
            finally:
                db.close()

    async def cancel_task(self, task_id: str, db: Session):
        task = db.query(models.Task).filter(models.Task.id == task_id).first()
        if not task:
            raise Exception("任务不存在")
        if crud.get_crawl_job(db, task_id):
            return await self.cancel_crawl_job(task_id, db)
        if task.status not in ("running", "pending"):
            return task

        async with self._lock:
            future = self._task_futures.get(task_id)
            if future:
                future.cancel()
            else:
                task.status = "stopped"
                task.end_time = datetime.utcnow()
                task.error_message = "Cancelled by user"
                db.commit()
                db.refresh(task)
                task_logger.remove_queue(task_id)
                return task

        task.status = "stopped"
        task.end_time = datetime.utcnow()
        task.error_message = "Cancelled by user"
        db.commit()
        db.refresh(task)
        return task

    async def cancel_crawl_job(self, job_id: str, db: Session):
        job = crud.get_crawl_job(db, job_id)
        if not job:
            raise Exception("任务不存在")
        if job.status != "running":
            return db.query(models.Task).filter(models.Task.id == job_id).first()

        async with self._lock:
            if self._current_crawl_job_id == job_id and self._current_crawl_job_future:
                self._current_crawl_job_future.cancel()
            else:
                crud.update_crawl_job(db, job, "stopped", "Cancelled by user")

        items = crud.list_crawl_job_items(db, job_id)
        for item in items:
            if item.status in ("pending", "running"):
                crud.update_crawl_job_item(db, item, "stopped", item.attempt_count, "Cancelled by user")

        task = db.query(models.Task).filter(models.Task.id == job_id).first()
        if task:
            task.status = "stopped"
            task.end_time = datetime.utcnow()
            task.error_message = "Cancelled by user"
            db.commit()
            db.refresh(task)
            return task
        db_task = models.Task(
            id=job_id,
            type="crawl",
            status="stopped",
            start_time=job.start_time or datetime.utcnow(),
            end_time=datetime.utcnow(),
            error_message="Cancelled by user",
        )
        db.add(db_task)
        db.commit()
        db.refresh(db_task)
        return db_task

    def _ensure_crawl_task(self, db: Session, job: models.CrawlJob) -> None:
        task = db.query(models.Task).filter(models.Task.id == job.id).first()
        if task:
            return
        db_task = models.Task(
            id=job.id,
            type="crawl",
            status=job.status,
            start_time=job.start_time or datetime.utcnow(),
            end_time=job.end_time,
            error_message=job.error_message,
        )
        db.add(db_task)
        db.commit()

    async def resume_task(self, task_id: str, db: Session):
        async with self._lock:
            task = db.query(models.Task).filter(models.Task.id == task_id).first()
            if not task:
                raise Exception("任务不存在")
            if crud.get_crawl_job(db, task_id):
                return await self.resume_crawl_job(task_id, db)
            if task.status not in ("stopped", "failed"):
                raise Exception("任务状态不可恢复")
            if task.type == "grade":
                if self._has_running_non_grade():
                    task.status = "pending"
                    task.end_time = None
                    task.error_message = None
                    task.start_time = datetime.utcnow()
                    db.commit()
                    db.refresh(task)
                    return task
                if not self._can_start_grade_task():
                    task.status = "pending"
                    task.end_time = None
                    task.error_message = None
                    task.start_time = datetime.utcnow()
                    db.commit()
                    db.refresh(task)
                    return task
            elif task.type == "upload":
                if self._running_tasks:
                    task.status = "pending"
                    task.end_time = None
                    task.error_message = None
                    task.start_time = datetime.utcnow()
                    db.commit()
                    db.refresh(task)
                    return task
            else:
                if self._running_tasks:
                    raise Exception("已有任务正在运行中")

            task.status = "running"
            task.error_message = None
            task.end_time = None
            task.start_time = datetime.utcnow()
            db.commit()
            db.refresh(task)

            meta = crud.get_task_meta(db, task_id)
            assignment_id = meta.assignment_id if meta else None
            handlers, log_path = self._attach_log_handlers(task_id)
            task.log_path = log_path
            db.commit()
            db.refresh(task)

            self._running_tasks[task_id] = task.type
            self._task_futures[task_id] = asyncio.create_task(
                self._run_task(task_id, task.type, assignment_id)
            )
            return task

    async def resume_crawl_job(self, job_id: str, db: Session):
        if self._current_crawl_job_id is not None or crud.get_running_crawl_job(db):
            raise Exception("爬取任务正在运行中。")
        job = crud.get_crawl_job(db, job_id)
        if not job:
            raise Exception("任务不存在")
        if job.status not in ("stopped", "failed"):
            raise Exception("任务状态不可恢复")

        for item in crud.list_crawl_job_items(db, job.id):
            if item.status != "success":
                item.status = "pending"
                item.attempt_count = 0
                item.last_error = None
        job.status = "running"
        job.error_message = None
        job.end_time = None
        job.start_time = datetime.utcnow()
        db.commit()
        db.refresh(job)

        task = db.query(models.Task).filter(models.Task.id == job_id).first()
        if task:
            task.status = "running"
            task.error_message = None
            task.end_time = None
            task.start_time = datetime.utcnow()
            db.commit()
            db.refresh(task)
        else:
            task = models.Task(
                id=job_id,
                type="crawl",
                status="running",
                start_time=datetime.utcnow(),
            )
            db.add(task)
            db.commit()
            db.refresh(task)

        _, task.log_path = self._attach_log_handlers(job_id)
        db.commit()
        self._current_crawl_job_id = job_id
        self._current_crawl_job_future = asyncio.create_task(self._run_crawl_job(job_id, job.user_id))
        return task

    async def _run_crawl_job(self, job_id: str, user_id: int) -> None:
        token = task_context_id.set(job_id)
        logging.info("开始执行爬取任务: %s", job_id)
        db = database.SessionLocal()
        browser: Optional[BrowserManager] = None
        job_failed = False
        error_message: Optional[str] = None
        try:
            session = crud.get_active_chaoxing_session(db, user_id)
            if not session:
                raise RuntimeError("学习通会话不存在或已失效")

            cookies = crud.session_cookies(session)
            browser = self._create_browser()
            browser.set_cookies(cookies)
            await browser.start()

            job = crud.get_crawl_job(db, job_id)
            if not job:
                raise RuntimeError("任务不存在")

            retry_limit = int(job.retry_limit or 3)
            max_workers = max(1, int(config_provider.get("max_workers_prepare", 8) or 8))
            items = crud.list_crawl_job_items(db, job_id)
            if not items:
                raise RuntimeError("任务无作业项")

            for item in items:
                self._check_stopped(job_id)
                if item.status == "success":
                    continue
                assignment = db.query(models.Assignment).filter(models.Assignment.id == item.assignment_id).first()
                if not assignment or not assignment.review_url:
                    crud.update_crawl_job_item(db, item, "failed", item.attempt_count, "作业链接缺失")
                    job_failed = True
                    continue
                existing_payload: Optional[Dict[str, Any]] = None
                existing_students: set[str] = set()
                existing_result = crud.get_latest_crawl_result_by_assignment(db, assignment.id)
                if existing_result and existing_result.payload_json:
                    try:
                        parsed_payload = json.loads(existing_result.payload_json)
                        if isinstance(parsed_payload, dict):
                            existing_payload = parsed_payload
                            answers = parsed_payload.get("学生回答") or {}
                            if isinstance(answers, dict):
                                existing_students = set(answers.keys())
                    except Exception:
                        existing_payload = None
                        existing_students = set()

                attempt = item.attempt_count
                while attempt < retry_limit:
                    attempt += 1
                    crud.update_crawl_job_item(db, item, "running", attempt, None)
                    try:
                        result = await self._fetch_assignment_result(
                            browser,
                            assignment.review_url,
                            assignment.id,
                            max_workers,
                            existing_students=existing_students or None,
                        )
                        self._check_stopped(job_id)
                        if existing_payload:
                            result = merge_results(existing_payload, result)
                        template_meta = result.get("import_template") or {}
                        template_path = template_meta.get("path")
                        template_id = None
                        filename = None
                        if template_path:
                            file_path = Path(template_path)
                            filename = file_path.name
                            try:
                                content = file_path.read_bytes()
                                content_type = mimetypes.guess_type(filename)[0]
                                template_record = crud.upsert_import_template(
                                    db,
                                    assignment_id=assignment.id,
                                    job_id=job_id,
                                    filename=filename,
                                    content_type=content_type,
                                    content=content,
                                )
                                template_id = template_record.id
                            except Exception as exc:
                                logging.warning("模板保存失败: %s", exc)
                            finally:
                                try:
                                    file_path.unlink()
                                except FileNotFoundError:
                                    pass
                        result["import_template"] = {
                            "status": template_meta.get("status", "unknown"),
                            "template_id": template_id,
                            "assignment_id": assignment.id,
                            "filename": filename,
                            "source_url": template_meta.get("url"),
                        }
                        result["graded"] = False
                        payload_json = json.dumps(result, ensure_ascii=False)
                        content_hash = hashlib.sha1(payload_json.encode("utf-8")).hexdigest()
                        summary = f"{len(result.get('学生回答', {}))} students"
                        crud.upsert_crawl_result(
                            db,
                            job_id=job_id,
                            assignment_id=assignment.id,
                            payload_json=payload_json,
                            summary=summary,
                            content_hash=content_hash,
                        )
                        assignment.status = "ungraded"
                        db.commit()
                        crud.update_crawl_job_item(db, item, "success", attempt, None)
                        break
                    except Exception as exc:
                        logging.error("作业爬取失败: %s", exc)
                        crud.update_crawl_job_item(db, item, "failed", attempt, str(exc))
                        if attempt >= retry_limit:
                            job_failed = True
                await asyncio.sleep(0)

            status = "failed" if job_failed else "success"
            if job_failed and not error_message:
                error_message = "部分作业爬取失败"
            crud.update_crawl_job(db, job, status, error_message)
            task = db.query(models.Task).filter(models.Task.id == job_id).first()
            if task:
                task.status = status
                task.end_time = datetime.utcnow()
                task.error_message = error_message
                db.commit()
                db.refresh(task)
        except asyncio.CancelledError:
            logging.info("爬取任务已取消: %s", job_id)
            job = crud.get_crawl_job(db, job_id)
            if job and job.status != "stopped":
                crud.update_crawl_job(db, job, "stopped", "Cancelled by user")
            task = db.query(models.Task).filter(models.Task.id == job_id).first()
            if task and task.status != "stopped":
                task.status = "stopped"
                task.end_time = datetime.utcnow()
                task.error_message = "Cancelled by user"
                db.commit()
                db.refresh(task)
        except Exception as exc:
            logging.error("爬取任务执行失败: %s", exc)
            job_failed = True
            error_message = str(exc)
            job = crud.get_crawl_job(db, job_id)
            if job:
                crud.update_crawl_job(db, job, "failed", error_message)
            task = db.query(models.Task).filter(models.Task.id == job_id).first()
            if task:
                task.status = "failed"
                task.end_time = datetime.utcnow()
                task.error_message = error_message
                db.commit()
                db.refresh(task)
        finally:
            if browser:
                await browser.stop()
            db.close()
            self._detach_log_handlers(job_id)
            async with self._lock:
                self._current_crawl_job_id = None
                self._current_crawl_job_future = None
            task_context_id.reset(token)

    def _create_browser(self) -> BrowserManager:
        headless = bool(config_provider.get("headless", True))
        max_contexts = max(1, int(config_provider.get("max_workers_prepare", 8) or 8))
        download_path = str(Path("downloads") / "import_templates")
        return BrowserManager(
            headless=headless,
            max_contexts=max_contexts,
            download_path=download_path,
        )

    async def _fetch_assignment_result(
        self,
        browser: BrowserManager,
        review_url: str,
        assignment_id: str,
        max_workers: int,
        existing_students: Optional[set[str]] = None,
    ) -> dict:
        async with browser.new_context() as context:
            request_timeout = float(config_provider.get("request_timeout", 10) or 10)
            processor = HomeworkProcessor(
                context,
                max_concurrent=max_workers,
                request_timeout=request_timeout,
            )
            template_task = asyncio.create_task(
                processor.download_import_template(review_url, assignment_id)
            )
            student_data = await processor.get_all_students_data(
                review_url,
                skip_students=existing_students,
            )
            result = processor.format_results(student_data)
            template_meta = await template_task
            result["import_template"] = template_meta
            return result

task_manager = TaskManager()
