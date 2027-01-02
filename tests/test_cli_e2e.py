"""No remote services, real SQLite, Excel files and task workers."""

import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import xlrd
import xlwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from cli.main import main
from grader.llm_client import LLMClient
from tests.test_consistent_grading import mark
from tests.web_panel.test_rubrics_api import draft, seed
from web_panel import crud, database, models, schemas
from web_panel.services.chaoxing_client import chaoxing_client


@pytest.fixture
def local(tmp_path, monkeypatch, capsys):
    path = tmp_path / "db.sqlite"
    engine = create_engine(
        f"sqlite:///{path}", connect_args={"check_same_thread": False}
    )
    factory = sessionmaker(bind=engine, autoflush=False)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    monkeypatch.setenv("FASTAPI_TESTING", "0")
    monkeypatch.setenv("DATA_ROOT_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("API_KEY", "offline")
    models.Base.metadata.create_all(engine)
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("test")
    for i, label in enumerate(("学生姓名", "分数", "作业批语")):
        sheet.write(1, i, label)
    for i, name in enumerate("甲乙丙丁", 2):
        sheet.write(i, 0, name)
        sheet.write(i, 1, 0)
    workbook.save(str(tmp_path / "test.xls"))
    with factory() as db:
        seed(db)
        for aid in "abc":
            db.add(
                models.ImportTemplate(
                    assignment_id=aid,
                    filename="test.xls",
                    content=(tmp_path / "test.xls").read_bytes(),
                )
            )
        db.commit()

    def fake(self, **kw):
        print("mock model log")
        if kw["json_schema"]["name"] == "rubric_draft":
            return draft(**kw)
        fields = kw["json_schema"]["schema"]["properties"]["student_scores"][
            "properties"
        ]
        scores = {}
        for name, obj in fields.items():
            keys = obj["properties"]["questions"]["properties"]
            scores[name] = {
                "score": 36,
                "questions": {k: mark(4 if k == "r" else 0) for k in keys},
            }
        return SimpleNamespace(parsed_json={"student_scores": scores})

    monkeypatch.setattr(LLMClient, "create_response", fake)
    capsys.readouterr()

    def run(*argv, code=0):
        actual = main(["--db", str(path), *argv, "--json"])
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert set(data) == {
            "ok",
            "command",
            "exit_code",
            "data",
            "warnings",
            "next_actions",
        }
        assert actual == code == data["exit_code"], (data, captured.err)
        assert data["ok"] == (code == 0)
        return data["data"]

    yield run
    engine.dispose()


@pytest.fixture
def qr_login(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    qr = schemas.QRCodePayload(
        qr_id="offline", image_base64=base64.b64encode(b"qr").decode()
    )
    monkeypatch.setattr(chaoxing_client, "start_qr_login", AsyncMock(return_value=qr))
    close = AsyncMock()
    monkeypatch.setattr(chaoxing_client, "_close_qr_session", close)
    paths = []

    async def confirm(*args):
        (path,) = tmp_path.glob("*.png")
        assert path.read_bytes() == b"qr"
        paths.append(path)
        return schemas.SessionStatus(status="active")

    monkeypatch.setattr(chaoxing_client, "confirm_qr_login", confirm)
    return paths, close


def test_qr_wait_twice_uses_distinct_temporary_files(local, qr_login, tmp_path):
    paths, close = qr_login
    for _ in range(2):
        assert local("auth", "login-qr", "--wait")["status"] == "active"
    assert close.await_count == 2
    assert len(set(paths)) == 2
    assert not list(tmp_path.glob("*.png"))


def test_qr_wait_timeout_then_retry(local, qr_login, monkeypatch, tmp_path):
    paths, close = qr_login
    with monkeypatch.context() as patch:
        patch.setattr(
            chaoxing_client,
            "confirm_qr_login",
            AsyncMock(side_effect=asyncio.TimeoutError),
        )
        assert "超时" in local("auth", "login-qr", "--wait", code=3)["error"]
    assert not list(tmp_path.glob("*.png"))
    assert local("auth", "login-qr", "--wait")["status"] == "active"
    assert close.await_count == 2
    assert not paths[0].exists()


def test_qr_wait_explicit_png_is_retained(local, qr_login, tmp_path):
    path = tmp_path / "saved.png"
    local("auth", "login-qr", "--wait", "--save-png", str(path))
    assert path.read_bytes() == b"qr"


def test_catalog_review_counts_and_badge(local):
    with database.SessionLocal() as db:
        result = crud.get_latest_crawl_result_by_assignment(db, "a")
        payload = json.loads(result.payload_json)
        payload["学生回答"]["甲"]["q"] = {"has_attachment": True}
        payload["student_meta"] = {"乙": {"grading_review": True}}
        result.payload_json = json.dumps(payload)
        db.commit()
    draft = local("rubric", "prepare", "a")
    (row,) = local("catalog", "assignments", "a", "--only-ungraded")
    assert row["manual_review_count"] == 2
    assert row["has_attachment_manual_review"] is True
    assert row["rubric"]["rubric_id"] == draft["id"]
    assert "review_url" not in row


def test_cli_workflow(local, tmp_path):
    run = local
    assert run("auth", "status")["status"] == "expired"
    run("catalog", "refresh", code=3)
    run("config", "set", "temperature_gen", "not-a-number", code=2)
    run("config", "set", "api_key", "fake-secret")
    assert run("config", "get", "api_key")["value"] == "********"
    assert "fake-secret" not in str(run("config", "list"))
    assert run("catalog", "courses")
    assert run("catalog", "classes", "same")
    assert run("catalog", "assignments", "a", "--only-ungraded")[0]["id"] == "a"
    assert run("crawl", "inspect", "a")["students"]
    assert run("crawl", "student", "a", "甲")["answers"]
    assert run("rubric", "precheck", "a")["precheck"]["student_count"] == 4
    run("grade", "run", "a", code=5)
    run("rubric", "prepare", "a", "--note", "补充", "--q-note", "q=补充")
    run("rubric", "update", "a", "--reject-pattern", "scan:blank:q", "--regenerate")
    locked = run("rubric", "lock", "a")
    run("rubric", "export", "a", "-o", "rubric.json")
    run("rubric", "update", "a", "--note", "编辑", code=4)
    assert run("rubric", "reuse", "b", "--from", locked["id"])["question_notes"] == {
        "z": "补充"
    }
    run("rubric", "unlock", "a")
    task = run(
        "grade", "run", "a", "--auto-approve", "--batch-size", "1", "--concurrency", "2"
    )[0]
    assert task["oral_rule_alert"] == ["q"]
    directory = tmp_path / "data" / "_tasks" / task["id"]
    assert (
        json.loads((directory / "grading_report.json").read_text())["normalization"]
        == "已跳过归一化（平台分值模式）"
    )
    assert run("grade", "status", task["id"])["status"] == "success"
    assert "逐题批改" in run("grade", "logs", task["id"])["logs"]
    assert run("tasks", "list")[0]["id"] == task["id"]
    assert run("tasks", "show", task["id"])["status"] == "success"
    row = run("scores", "show", "a", "--filter", "low")["students"][0]
    assert row["final_score"] == 4 and row["question_scores"]["r"]["score"] == 4
    run(
        "scores",
        "override",
        "a",
        "--student",
        "甲",
        "--score",
        "8",
        "--criteria",
        "人工",
    )
    assert xlrd.open_workbook(str(directory / "test.xls")).sheet_by_index(0).row_values(
        2
    )[1:] == [8, "人工"]
    assert (
        run("scores", "show", "a", "--filter", "override")["students"][0]["name"]
        == "甲"
    )
    Path("edit.json").write_text('[{"name":"乙","score":5}]')
    run("scores", "batch-override", "a", "--from-file", "edit.json")
    review = run("plagiarism", "check", "a")
    rid = review["review_id"]
    assert run("plagiarism", "show", rid)["assignment_ids"] == ["a"]
    run(
        "plagiarism", "decide", rid, "--groups", "all", "--mode", "cap", "--amount", "5"
    )
    assert run("plagiarism", "exempt", "add", "甲") == ["甲"]
    assert run("plagiarism", "exempt", "remove", "甲") == []
    assert run("upload", "run", "a", "--review-id", rid, "--dry-run")["assignments"][0][
        "ready"
    ]
    assert not run("upload", "history", "a")
    assert len(run("tasks", "list")) == 1
    run("storage", "stats")
    assert run("storage", "cleanup")["dry_run"]
    assert (
        run("grade", "run", "c", "--auto-approve", "--auto-accept-oral")[0][
            "oral_rule_alert"
        ]
        == []
    )
    assert run("scores", "show", "c")["students"][0]["final_score"] == 10


def test_cli_subprocess(tmp_path):
    env = {
        **os.environ,
        "PYTHONPATH": str(Path(__file__).resolve().parents[1])
        + os.pathsep
        + os.environ.get("PYTHONPATH", ""),
    }
    for command, code in [
        (["--help"], 0),
        (["guide"], 0),
        (["config", "get", "temperature_gen"], 0),
        (["scores", "show"], 2),
        (["rubric", "update", "missing"], 4),
    ]:
        cmd = [
            sys.executable,
            "-m",
            "cli",
            *command,
            "--json",
            "--db",
            str(tmp_path / "sub.db"),
        ]
        result = subprocess.run(
            cmd, capture_output=True, text=True, env=env, timeout=60
        )
        assert result.returncode == code, (result.stdout, result.stderr)
        assert json.loads(result.stdout)["exit_code"] == code
    assert (tmp_path / "sub.db").is_file() and not (tmp_path / "web_panel.db").exists()


def test_failure_exits_and_foreground_queue(local):
    local("rubric", "export", "a", "-o", "missing.json", code=4)
    local("scores", "batch-override", "a", "--from-file", "missing.json", code=1)
    local("grade", "run", "a", "--auto-accept-oral", code=2)
    with database.SessionLocal() as db:
        db.add(models.Task(id="pending-web", type="grade", status="pending"))
        db.commit()
    local("grade", "run", "a", "--auto-approve")
    assert local("tasks", "show", "pending-web")["status"] == "pending"
    assert local("tasks", "cancel", "pending-web")["status"] == "stopped"
    local("upload", "run", "a", code=5)
    assert not local("upload", "history", "a")
