"""One machine-readable result per invocation, including parser failures."""

import argparse
import asyncio
import contextlib
import io
import json
import logging
import os
from pathlib import Path
import sys


class Failure(Exception):
    def __init__(self, code, message, actions=(), data=None):
        super().__init__(message)
        self.code = code
        self.actions = list(actions)
        self.data = data


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Failure(2, message, ["cx --help"])


def build_parser():
    root = Parser(prog="cx", description="超星作业批改助手")
    root.add_argument("--json", action="store_true", help="单对象 JSON 输出")
    root.add_argument("--db", help="SQLite 文件路径")
    commands = root.add_subparsers(dest="group", required=True)
    commands.add_parser("guide", help="完整命令和批改流程")

    def group(name, verbs):
        subs = commands.add_parser(name).add_subparsers(dest="verb", required=True)
        return {verb: subs.add_parser(verb) for verb in verbs.split()}

    auth = group("auth", "status login-password login-qr logout")
    auth["login-password"].add_argument("--username")
    auth["login-password"].add_argument("--password-stdin", action="store_true")
    auth["login-qr"].add_argument("--save-png", type=Path)
    auth["login-qr"].add_argument("--wait", action="store_true")

    config = group("config", "list get set")
    for verb in ("get", "set"):
        config[verb].add_argument("key")
    config["set"].add_argument("value")
    catalog = group("catalog", "refresh courses classes assignments")
    catalog["classes"].add_argument("course_id")
    catalog["assignments"].add_argument("class_id")
    catalog["assignments"].add_argument("--only-ungraded", action="store_true")

    crawl = group("crawl", "run inspect student")
    selection = crawl["run"].add_mutually_exclusive_group(required=True)
    selection.add_argument(
        "--assignment", dest="assignment_ids", action="extend", nargs="+"
    )
    selection.add_argument("--class", dest="class_ids", action="append")
    selection.add_argument("--course", dest="course_ids", action="append")
    crawl["inspect"].add_argument("id")
    crawl["student"].add_argument("id")
    crawl["student"].add_argument("name")

    rubric = group("rubric", "precheck prepare show update lock unlock reuse export")
    for command in rubric.values():
        command.add_argument("id")
    for verb in ("prepare", "update"):
        rubric[verb].add_argument("--note")
        rubric[verb].add_argument("--q-note", action="append", default=[])
    reuse = rubric["prepare"].add_mutually_exclusive_group()
    reuse.add_argument("--reuse-parallel", action="store_true")
    reuse.add_argument("--reuse-from")
    for action in ("accept", "reject"):
        rubric["update"].add_argument(
            "--" + action + "-pattern", action="extend", nargs="+", default=[]
        )
    rubric["update"].add_argument("--regenerate", action="store_true")
    rubric["update"].add_argument("--from-file", type=Path)
    rubric["reuse"].add_argument("--from", dest="reuse_from", required=True)
    rubric["export"].add_argument("-o", "--output", type=Path, required=True)

    grade = group("grade", "run status logs")
    run = grade["run"]
    run.add_argument("ids", nargs="+")
    run.add_argument("--auto-approve", action="store_true")
    run.add_argument("--auto-accept-oral", action="store_true")
    run.add_argument("--note")
    run.add_argument("--rubric-id")
    run.add_argument("--batch-size", type=int, choices=range(1, 21))
    run.add_argument("--concurrency", type=int, choices=range(1, 65))
    for verb in ("status", "logs"):
        grade[verb].add_argument("id")

    scores = group("scores", "show override batch-override")
    for command in scores.values():
        command.add_argument("id")
    scores["show"].add_argument(
        "--filter", choices="all review low high zero override".split(), default="all"
    )
    scores["override"].add_argument("--student", required=True)
    scores["override"].add_argument("--score", required=True, type=float)
    scores["override"].add_argument("--criteria")
    scores["override"].add_argument("--clear-review", action="store_true")
    scores["batch-override"].add_argument("--from-file", type=Path, required=True)

    plagiarism = group("plagiarism", "check show decide exempt history")
    plagiarism["check"].add_argument("ids", nargs="+")
    plagiarism["check"].add_argument("--image-similarity", action="store_true")
    plagiarism["check"].add_argument("--force-refresh", action="store_true")
    plagiarism["show"].add_argument("id")
    decision = plagiarism["decide"]
    decision.add_argument("id")
    decision.add_argument("--groups", nargs="+", required=True)
    decision.add_argument("--mode", choices=["cap", "deduct"], default="cap")
    decision.add_argument("--amount", type=float, default=59)
    exempt = plagiarism["exempt"].add_subparsers(dest="operation", required=True)
    exempt.add_parser("list")
    for option in ("add", "remove"):
        exempt.add_parser(option).add_argument("names", nargs="+")

    upload = group("upload", "run history")
    upload["run"].add_argument("ids", nargs="+")
    review = upload["run"].add_mutually_exclusive_group()
    review.add_argument("--review-id")
    review.add_argument("--skip-plagiarism", action="store_true")
    upload["run"].add_argument("--dry-run", action="store_true")
    upload["history"].add_argument("id")
    tasks = group("tasks", "list show cancel retry")
    for verb in ("show", "cancel", "retry"):
        tasks[verb].add_argument("id")
    tasks["list"].add_argument("--limit", type=int, default=20)
    storage = group("storage", "stats cleanup")
    storage["cleanup"].add_argument("--apply", action="store_true")
    return root


def _invoke(args, warnings, actions):
    if args.group == "guide":
        return (
            Path(__file__).resolve().parents[1] / "doc/cli_agent_guide.md"
        ).read_text(encoding="utf-8")
    if os.getenv("FASTAPI_TESTING") != "1":
        from dotenv import load_dotenv

        load_dotenv(Path.cwd() / ".env", override=False)
    if args.db:
        os.environ["DATABASE_URL"] = "sqlite:///" + str(
            Path(args.db).expanduser().resolve()
        )
    from fastapi import HTTPException
    from pydantic import ValidationError
    from web_panel import database, models
    from web_panel.config_provider import get_config
    from web_panel.services.config_loader import seed_configs
    from web_panel.services.rubric_service import (
        ConfirmationRequired,
        Conflict,
        NotFoundError,
    )
    from utils import set_image_config_resolver
    from .commands import execute

    if (
        args.db
        and Path(database.engine.url.database).resolve()
        != Path(args.db).expanduser().resolve()
    ):
        raise Failure(4, "进程已连接到其他数据库，请在新进程中指定 --db")
    set_image_config_resolver(get_config)
    models.Base.metadata.create_all(database.engine)
    with database.SessionLocal() as db:
        seed_configs(db)
        try:
            return asyncio.run(execute(db, args, warnings, actions))
        except ConfirmationRequired as exc:
            raise Failure(5, str(exc), actions) from exc
        except (Conflict, NotFoundError) as exc:
            raise Failure(4, str(exc)) from exc
        except HTTPException as exc:
            code = (
                3
                if exc.status_code in (401, 403)
                else 2
                if exc.status_code == 422
                else 4
            )
            raise Failure(code, str(exc.detail)) from exc
        except ValidationError as exc:
            raise Failure(2, exc.errors()[0]["msg"]) from exc
        except ValueError as exc:
            if "会话" in str(exc):
                raise Failure(3, "超星会话无效", ["cx auth login-qr --wait"]) from exc
            raise Failure(2, "输入值或数据格式无效") from exc


def _encode(obj):
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    raise TypeError(type(obj).__name__)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    machine = "--json" in argv
    command = ""
    data = None
    warnings, actions = [], []
    code = 0
    with contextlib.redirect_stdout(sys.stderr):
        try:
            globals_parser = Parser(add_help=False, allow_abbrev=False)
            globals_parser.add_argument("--db")
            globals_parser.add_argument("--json", action="store_true")
            options, remaining = globals_parser.parse_known_args(argv)
            command = " ".join(s for s in remaining[:2] if not s.startswith("-"))
            help_text = io.StringIO()
            with contextlib.redirect_stdout(help_text):
                args = build_parser().parse_args(remaining, namespace=options)
            command = " ".join(
                filter(
                    None,
                    [
                        args.group,
                        getattr(args, "verb", None),
                        getattr(args, "operation", None),
                    ],
                )
            )
            data = _invoke(args, warnings, actions)
        except SystemExit as exc:
            code = int(exc.code or 0)
            data = help_text.getvalue()
        except Failure as exc:
            code = exc.code
            data = {"error": str(exc)}
            if exc.data is not None:
                data["result"] = exc.data
            actions = exc.actions
        except Exception as exc:
            code = 1
            data = {"error": "运行失败", "type": type(exc).__name__}
            logging.error("命令执行失败 (%s)", type(exc).__name__)
    result = dict(
        ok=code == 0,
        command=command,
        exit_code=code,
        data=data,
        warnings=warnings,
        next_actions=actions,
    )
    try:
        if machine:
            print(
                json.dumps(result, ensure_ascii=False, allow_nan=False, default=_encode)
            )
        else:
            print(
                data
                if isinstance(data, str)
                else json.dumps(data, ensure_ascii=False, indent=2, default=_encode)
            )
            for message in warnings + actions:
                print(message, file=sys.stderr)
    except (TypeError, ValueError):
        print(
            json.dumps(
                {
                    **result,
                    "ok": False,
                    "exit_code": 1,
                    "data": {"error": "无法序列化结果"},
                }
            )
        )
        return 1
    return code
