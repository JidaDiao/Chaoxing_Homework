"""CLI adapters. State changes go through the same service functions as the panel."""

import asyncio
import base64
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

from web_panel import crud, models, schemas
from web_panel.services import plagiarism_service as plagiarism, scores
from web_panel.services.assignment_stats import with_review_counts
from web_panel.services.chaoxing_client import chaoxing_client
from web_panel.services.rubric_service import (
    RubricService,
    Conflict,
    ConfirmationRequired,
    badges,
    read_payload,
)
from web_panel.services.storage_manager import inspect_storage
from web_panel.services.task_manager import task_manager
from web_panel.services.workspaces import task_directory
from .main import Failure


def _admin(db, create=False):
    name = os.getenv("ADMIN_USER", "admin")
    admin = crud.get_user(db, name)
    if create and not admin:
        password = os.getenv("ADMIN_PASSWORD")
        if not password:
            raise Failure(4, "请先在 Web Panel 初始化管理员或设置 ADMIN_PASSWORD")
        admin = crud.create_user(
            db, schemas.UserCreate(username=name, password=password)
        )
    return admin


def _session(db, required=True):
    user = _admin(db)
    session = crud.get_active_chaoxing_session(db, user.id) if user else None
    if (
        session
        and session.expires_at
        and session.expires_at.replace(tzinfo=timezone.utc)
        <= datetime.now(timezone.utc)
    ):
        session = None
    if required and not session:
        raise Failure(3, "学习通会话不存在或已失效", ["cx auth login-qr --wait"])
    return session


async def _auth(db, a):
    if a.verb == "status":
        session = _session(db, False)
        return {
            "status": "active" if session else "expired",
            "expires_at": session.expires_at if session else None,
        }
    if a.verb == "logout":
        if user := _admin(db):
            await chaoxing_client.logout(db, user.id)
        return {"status": "expired"}
    user = _admin(db, True)
    if a.verb == "login-password":
        name = a.username or crud.config_value(crud.get_config(db, "phonenumber"))
        password = (
            sys.stdin.readline().rstrip("\r\n")
            if a.password_stdin
            else crud.config_value(crud.get_config(db, "password"))
        )
        if not name or not password:
            raise Failure(
                2,
                "需要账号及密码，请使用 --username 和 --password-stdin 或配置登录信息",
            )
        result = await chaoxing_client.login_with_password(db, user.id, name, password)
    else:
        qr = await chaoxing_client.start_qr_login()
        temporary_png = None
        try:
            if a.save_png:
                a.save_png.write_bytes(base64.b64decode(qr.image_base64, validate=True))
            if not a.wait:
                return {
                    "status": "preview",
                    "png": str(a.save_png) if a.save_png else None,
                    "image_base64": None if a.save_png else qr.image_base64,
                }
            if not a.save_png:
                with tempfile.NamedTemporaryFile(
                    prefix="cx-login-", suffix=".png", delete=False
                ) as f:
                    temporary_png = Path(f.name)
                    f.write(base64.b64decode(qr.image_base64, validate=True))
            print(f"请扫描 {a.save_png or temporary_png}", file=sys.stderr, flush=True)

            async def wait_for_scan():
                while True:
                    result = await chaoxing_client.confirm_qr_login(
                        db, user.id, qr.qr_id
                    )
                    if result.status != "pending":
                        return result
                    await asyncio.sleep(0.5)

            timeout = (
                crud.config_value(crud.get_config(db, "login_wait_timeout")) / 1000
            )
            try:
                result = await asyncio.wait_for(wait_for_scan(), timeout)
            except asyncio.TimeoutError as exc:
                raise Failure(3, "二维码登录超时") from exc
        finally:
            try:
                if temporary_png is not None:
                    temporary_png.unlink(missing_ok=True)
            finally:
                await chaoxing_client._close_qr_session()
    if result.status != "active":
        raise Failure(3, "登录未成功")
    return result


def _config(db, a):
    def public(row):
        value = crud.config_value(row)
        secret = row.key in crud.SECRET_KEYS or row.key == "phonenumber"
        return {
            "key": row.key,
            "type": row.type,
            "group": row.group,
            "description": row.description,
            "value": crud.MASK if secret and value else value,
            "configured": bool(value) if secret else None,
        }

    if a.verb == "list":
        return [public(r) for r in crud.get_configs(db, limit=None)]
    row = crud.get_config(db, a.key)
    if not row:
        raise Failure(2, "配置项不存在")
    if a.verb == "set":
        raw = sys.stdin.readline().rstrip("\r\n") if a.value == "-" else a.value
        value = raw if row.type == "str" else json.loads(raw)
        if (
            type(value)
            not in {
                "int": (int,),
                "float": (int, float),
                "bool": (bool,),
                "list": (list,),
                "dict": (dict,),
                "str": (str,),
            }[row.type]
        ):
            raise Failure(2, "配置类型应为 " + row.type)
        if row.type == "float" and not math.isfinite(value):
            raise Failure(2, "需要有限数值")
        if row.type == "list" and not all(isinstance(x, str) for x in value):
            raise Failure(2, "需要字符串列表")
        if (
            a.key
            in (
                "llm_batch_size",
                "llm_concurrency",
                "llm_prepare_sample_count",
                "retry_max",
                "login_wait_timeout",
            )
            and value < 1
        ):
            raise Failure(2, "需要正整数")
        if (
            (a.key == "llm_batch_size" and value > 20)
            or (a.key == "llm_concurrency" and value > 64)
            or (a.key.startswith("temperature_") and not 0 <= value <= 2)
            or (a.key == "llm_backend" and value not in ("responses", "completions"))
            or (a.key == "llm_context_mode" and value not in ("stateless", "chain"))
        ):
            raise Failure(2, "配置值超出范围")
        row = crud.update_config(db, a.key, value)
    return public(row)


async def _catalog(db, a):
    if a.verb == "refresh":
        return await chaoxing_client.refresh_all(db, _session(db).user_id)
    if a.verb == "courses":
        return [{"id": r.id, "name": r.name} for r in crud.list_courses(db)]
    if a.verb == "classes":
        return [
            schemas.CourseClass.model_validate(r)
            for r in crud.list_classes(db, a.course_id)
        ]
    rows = with_review_counts(db, crud.list_assignments(db, a.class_id))
    states = badges(db, [r.id for r in rows])
    return [
        {
            **r.model_dump(exclude={"review_url"}),
            "rubric": states[r.id],
        }
        for r in rows
        if not a.only_ungraded or r.status != "graded"
    ]


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _rubric(db, a, actions):
    service = RubricService(db, a.id)
    if a.verb == "precheck":
        current = service.show()
        return {
            k: current[k]
            for k in ("assignment_id", "question_fingerprint", "precheck", "parallel")
        }
    if a.verb in ("prepare", "update"):
        notes = {}
        for pair in a.q_note:
            key, sep, note = pair.partition("=")
            if not key or not sep:
                raise Failure(2, "--q-note 需要 题号=补充说明")
            notes[key] = note
        fields = dict(teacher_note=a.note, question_notes=notes or None)
        if a.verb == "prepare":
            result = service.prepare(
                schemas.RubricPrepare(
                    **fields, reuse_parallel=a.reuse_parallel, reuse_from=a.reuse_from
                )
            )
        else:
            rubric = _read(a.from_file) if a.from_file else None
            if isinstance(rubric, dict) and "rubric" in rubric:
                rubric = rubric["rubric"]
            result = service.update(
                schemas.RubricUpdate(
                    **fields,
                    accept_patterns=a.accept_pattern,
                    reject_patterns=a.reject_pattern,
                    regenerate=a.regenerate,
                    rubric=rubric,
                )
            )
    elif a.verb == "reuse":
        result = service.prepare(schemas.RubricPrepare(reuse_from=a.reuse_from))
    elif a.verb in ("lock", "unlock"):
        result = service.transition("locked" if a.verb == "lock" else "draft")
    elif a.verb == "export":
        result = service.show()
        if not result["id"]:
            raise Conflict("尚无标准")
        a.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return {"path": str(a.output)}
    else:
        result = service.show()
    if result["status"] == "none":
        actions.append(f"cx rubric prepare {a.id}")
    if result["parallel"] and result["status"] != "locked":
        actions.append(f"cx rubric reuse {a.id} --from {result['parallel'][0]['id']}")
    if result["status"] == "draft":
        actions.append(f"cx rubric lock {a.id}")
    if result["status"] == "locked":
        actions.append(f"cx grade run {a.id}")
    return result


def _scores(db, a):
    if a.verb == "show":
        result = scores.read_scores(db, a.id)
        flags = {
            "low": "low_outlier",
            "high": "high_outlier",
            "zero": "zero_score",
            "review": "needs_manual_review",
        }
        if a.filter != "all":
            result.students = [
                s
                for s in result.students
                if (
                    s.is_manual_override
                    if a.filter == "override"
                    else flags[a.filter] in s.anomalies
                )
            ]
        return result
    if a.verb == "override":
        rows = [
            dict(
                name=a.student,
                score=a.score,
                scoring_criteria=a.criteria,
                clear_manual_review=a.clear_review,
            )
        ]
    else:
        rows = _read(a.from_file)
        if isinstance(rows, dict):
            rows = rows.get("overrides")
    return scores.update_scores(db, a.id, schemas.ScoreUpdate(overrides=rows))


def _plagiarism(db, a):
    if a.verb == "check":
        return plagiarism.review_plagiarism_groups(
            schemas.PlagiarismReviewRequest(
                assignment_ids=a.ids,
                image_similarity=a.image_similarity,
                force_refresh=a.force_refresh,
            ),
            db,
        )
    if a.verb == "history":
        return plagiarism.list_plagiarism_reviews(80, db)
    if a.verb == "exempt":
        key = "plagiarism_exempt_students"
        current = task_manager._plagiarism_exempt_students()
        if a.operation != "list":
            names = {name.strip() for name in a.names if name.strip()}
            current = current | names if a.operation == "add" else current - names
            crud.update_config(db, key, sorted(current))
        return sorted(current)
    review = plagiarism.get_plagiarism_review_detail(a.id, db)
    if a.verb == "show":
        return review
    if not 0 <= a.amount <= 100:
        raise Failure(2, "处罚值范围为 0 至 100")
    groups = {
        f"{r.assignment_id}:{g.group_id}": (r.assignment_id, g)
        for r in review.assignments
        for g in r.groups
    }
    selected = set()
    for token in a.groups:
        if token == "all":
            selected.update(groups)
        elif token != "none":
            matches = [k for k, (_, g) in groups.items() if token in (k, g.group_id)]
            if len(matches) != 1:
                raise Failure(2, "组编号不存在或不唯一，请指定 作业ID:组ID")
            selected.update(matches)
    penalties = {}
    for key in sorted(selected):
        aid, group = groups[key]
        item = penalties.setdefault(
            aid, dict(mode=a.mode, amount=a.amount, students=[])
        )
        item["students"] = sorted(set(item["students"]) | set(group.students))
    return plagiarism.save_plagiarism_review_decision(
        a.id,
        schemas.PlagiarismReviewDecisionRequest(
            selected_group_keys=sorted(selected),
            penalty_mode=a.mode,
            penalty_amount=a.amount,
            status="confirmed",
            plagiarism_penalties=penalties,
        ),
        db,
    )


async def _wait(db, task_id):
    task = await task_manager.wait_for_task(db, task_id)
    if task.status != "success":
        code = 3 if re.search("会话|登录|认证", task.error_message or "") else 1
        raise Failure(
            code,
            "任务未成功",
            [f"cx tasks show {task_id}"],
            {"id": task.id, "status": task.status},
        )
    return schemas.Task.model_validate(task)


async def _upload(db, a):
    if a.verb == "history":
        return [
            schemas.UploadRecord.model_validate(r)
            for r in crud.list_upload_records(db, a.id)
        ]
    ids = list(dict.fromkeys(a.ids))
    penalties = {}
    if a.review_id:
        review = plagiarism.get_plagiarism_review_detail(a.review_id, db)
        if set(ids) != set(review.assignment_ids) or not review.saved_decision:
            raise Conflict("复核范围不匹配或尚未保存决策")
        penalties = review.saved_decision.get("plagiarism_penalties", {})
    checks = []
    for key in ids:
        assignment = db.get(models.Assignment, key)
        if not assignment:
            raise Conflict("作业不存在")
        book = scores.ScoreBook(db, key)
        ready = bool(
            assignment.status == "graded"
            and assignment.review_url
            and book.directory
            and crud.get_import_template_by_assignment(db, key)
        )
        if ready:
            book.template_path(db, key)
        checks.append(
            {
                "assignment_id": key,
                "ready": ready,
                "scored": len(book.values()),
                "needs_review": sum(
                    book.student(n).needs_manual_review for n in book.names
                ),
            }
        )
    if a.dry_run:
        return {
            "dry_run": True,
            "assignments": checks,
            "penalties": penalties,
            "requires_review": not (a.review_id or a.skip_plagiarism),
        }
    if not all(r["ready"] and r["scored"] and not r["needs_review"] for r in checks):
        raise Conflict("请先完成批改、人工核验并检查模板")
    if not (a.review_id or a.skip_plagiarism):
        raise Failure(5, "请先完成查重复核", ["cx plagiarism check " + " ".join(ids)])
    _session(db)
    response = await plagiarism.submit_upload(
        schemas.UploadBatchRequest(
            assignment_ids=ids,
            plagiarism_penalties=penalties,
            plagiarism_review_id=a.review_id,
        ),
        db,
    )
    return await _wait(db, response.task_id)


async def _tasks(db, a):
    if a.verb == "list":
        if not 1 <= a.limit <= 1000:
            raise Failure(2, "limit 范围 1 至 1000")
        return [
            schemas.Task.model_validate(t)
            for t in db.query(models.Task)
            .order_by(models.Task.start_time.desc())
            .limit(a.limit)
        ]
    row = db.get(models.Task, a.id)
    if not row:
        raise Conflict("任务不存在")
    if a.verb == "logs":
        expected = Path(os.environ.get("LOG_DIR", "logs")) / f"task-{row.id}.log"
        if (
            not row.log_path
            or Path(row.log_path).resolve() != expected.resolve()
            or expected.is_symlink()
            or not expected.is_file()
        ):
            raise Conflict("日志不存在")
        return {"id": row.id, "logs": Path(row.log_path).read_text(encoding="utf-8")}
    if a.verb == "cancel":
        if row.status not in ("running", "pending"):
            raise Conflict("任务已结束")
        return schemas.Task.model_validate(await task_manager.cancel_task(row.id, db))
    if a.verb == "retry":
        if row.status not in ("failed", "stopped"):
            raise Conflict("仅可重试已失败或已停止的任务")
        if row.type == "upload":
            raise Conflict("上传结果可能未确认，请先核对上传历史并显式发起新上传")
        if row.type == "crawl":
            _session(db)
        task = await task_manager.resume_task(row.id, db)
        return await _wait(db, task.id)
    return schemas.Task.model_validate(row)


async def _grade(db, a, warnings, actions):
    ids = list(dict.fromkeys(a.ids))
    if len(ids) > 1 and a.rubric_id:
        raise Failure(2, "rubric_id 仅适用于单个作业")
    if a.note is not None and not a.auto_approve:
        raise Failure(2, "请通过 rubric update 修改草稿，或使用 --auto-approve")
    options = {
        key: getattr(a, key)
        for key in (
            "auto_approve",
            "auto_accept_oral",
            "rubric_id",
            "note",
            "concurrency",
            "batch_size",
        )
    }
    for key in ids:
        try:
            task_manager._grade_options(db, key, **options)
        except ConfirmationRequired:
            actions.extend(
                [
                    f"cx rubric prepare {key}",
                    f"cx rubric show {key}",
                    f"cx rubric lock {key}",
                ]
            )
            raise
        if not crud.get_import_template_by_assignment(db, key):
            raise Conflict("缺少导入模板")
    tasks = []
    for key in ids:
        task = await task_manager.start_task("grade", db, key, **options)
        finished = await _wait(db, task.id)
        report = task_directory(task.id) / "grading_report.json"
        alerts = _read(report)["oral_rule_alert"] if report.exists() else []
        if alerts:
            warnings.append(
                f"oral_rule_alert {key} {', '.join(alerts)} 疑似口头免做，仍按原题计分"
            )
        tasks.append(
            {**finished.model_dump(), "assignment_id": key, "oral_rule_alert": alerts}
        )
        actions.append(f"cx scores show {key} --filter review")
    return tasks


async def execute(db, a, warnings, actions):
    # A foreground command owns only the work it starts. Never drain another
    # process's pending Web queue on completion.
    from web_panel.services.task_manager import foreground_task

    foreground_task.set(True)
    if a.group == "auth":
        return await _auth(db, a)
    if a.group == "config":
        return _config(db, a)
    if a.group == "catalog":
        return await _catalog(db, a)
    if a.group == "crawl":
        if a.verb == "run":
            session = _session(db)
            selection = schemas.Selection(
                assignment_ids=a.assignment_ids,
                course_ids=a.course_ids,
                class_ids=a.class_ids,
            )
            if crud.get_running_crawl_job(db):
                raise Conflict("正在爬取")
            job = await task_manager.start_crawl_job(selection, session.user_id, db)
            return await _wait(db, job.id)
        payload = read_payload(db, a.id)
        if a.verb == "student":
            if a.name not in payload["学生回答"]:
                raise Conflict("学生不存在")
            return {
                "answers": payload["学生回答"][a.name],
                "meta": payload.get("student_meta", {}).get(a.name),
            }
        return {
            "assignment_id": a.id,
            "questions": payload["题目"],
            "students": list(payload["学生回答"]),
        }
    if a.group == "rubric":
        return _rubric(db, a, actions)
    if a.group == "grade" and a.verb == "run":
        return await _grade(db, a, warnings, actions)
    if a.group == "scores":
        return _scores(db, a)
    if a.group == "plagiarism":
        return _plagiarism(db, a)
    if a.group == "upload":
        return await _upload(db, a)
    if a.group == "storage":
        return inspect_storage(
            db,
            schemas.StorageCleanupRequest(dry_run=not a.apply)
            if a.verb == "cleanup"
            else None,
        )
    return await _tasks(db, a)
