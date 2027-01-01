import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import OperationalError
import xlrd
import xlwt

from web_panel import crud, database, models
from web_panel.services.task_manager import task_manager, HomeworkProcessor

URL = "/assignments/a/scores"
EDIT = {
    "overrides": [{"name": "甲", "score": 85, "scoring_criteria": "人工核验", "clear_manual_review": True}]
}


def test_metrics(panel):
    for days in [6, 31]:
        assert panel.get(f"/dashboard/metrics?days={days}").status_code == 422
    blank = panel.get("/dashboard/metrics?days=30").json()
    assert len(blank["daily_trends"]) == 30
    assert not any(blank["summary"].values())
    now = datetime.now(timezone.utc)
    yesterday = now - timedelta(days=1)
    with database.SessionLocal() as db:
        for key, kind, state, when in [
            ("c", "crawl", "success", yesterday),
            ("g", "grade", "failed", now),
            ("u", "upload", "success", now),
            ("r", "grade", "running", now),
            ("p", "upload", "pending", now),
            ("old", "upload", "failed", now - timedelta(days=8)),
        ]:
            db.add(models.Task(id=key, type=kind, status=state, start_time=when))
        for key, state in [("c", "success"), ("other", "failed")]:
            db.add(
                models.CrawlJob(id=key, status=state, selection_json="{}", user_id=1, start_time=yesterday)
            )
        db.add(
            models.Assignment(id="a", title="测试", class_id="class", status="graded", upload_status="已上传")
        )
        db.add(models.CrawlResult(assignment_id="a", job_id="old", payload_json="{}", fetched_at=yesterday))
        payload = {"学生回答": {"甲": {"题": {"has_attachment": True}}}, "graded": True}
        db.add(
            models.CrawlResult(
                assignment_id="a", job_id="c", payload_json=json.dumps(payload), fetched_at=now
            )
        )
        db.commit()
    data = panel.get("/dashboard/metrics").json()
    assert data["days"] == len(data["daily_trends"]) == 7
    assert data["summary"] == {
        "total_tasks": 7,
        "pending_tasks": 1,
        "running_tasks": 1,
        "success_tasks": 2,
        "failed_tasks": 3,
        "crawled_assignments": 1,
        "manual_review_assignments": 1,
        "graded_assignments": 1,
        "uploaded_assignments": 1,
    }
    rows = data["daily_trends"]
    assert [r["date"] for r in rows] == [
        (now.date() - timedelta(days=i)).isoformat() for i in reversed(range(7))
    ]
    assert not any(r["total_failed"] or r["total_success"] for r in rows[:-2])
    assert rows[-2]["crawl_failed"] == rows[-2]["crawl_success"] == 1
    assert rows[-1]["grade_failed"] == rows[-1]["total_failed"] == 1
    assert rows[-1]["upload_success"] == rows[-1]["total_success"] == 1


def test_empty_and_missing_scores(panel):
    assert panel.get(URL).status_code == panel.put(URL, json=EDIT).status_code == 404
    with database.SessionLocal() as db:
        db.add(models.Assignment(id="a", title="未批", class_id="c"))
        db.commit()
    data = panel.get(URL).json()
    assert data["students"] == [] and not data["has_scores"]
    assert data["summary"]["scored_count"] == 0
    assert [v["count"] for v in data["summary"]["histogram"]] == [0] * 5
    assert panel.put(URL, json=EDIT).status_code == 400


def test_permissions(panel, monkeypatch):
    monkeypatch.setenv("ADMIN_USER", "another")
    assert panel.put(URL, json=EDIT).status_code == 403
    assert panel.post("/storage/cleanup", json={}).status_code == 403
    assert panel.get("/storage/stats").status_code == panel.get("/dashboard/metrics").status_code == 200
    panel.cookies.clear()
    for path in [URL, "/dashboard/metrics", "/storage/stats"]:
        assert panel.get(path).status_code == 401
    assert panel.put(URL, json=EDIT).status_code == panel.post("/storage/cleanup", json={}).status_code == 401


@pytest.mark.parametrize(
    "raw", ["-1", "101", "true", "null", '"90"', "NaN", "Infinity", "-Infinity", "1e999"]
)
def test_bad_score(panel, raw):
    response = panel.put(
        URL,
        content='{"overrides":[{"name":"甲","score":' + raw + "}]}",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


@pytest.fixture
def graded(panel, tmp_path):
    directory = tmp_path / "data" / "_tasks" / "new"
    directory.mkdir(parents=True)
    answers = {name: {} for name in "甲乙丙丁戊己"}
    answers["甲"] = {"题1": {"attachments": [{"name": "作业"}], "needs_manual_review": True}}
    payload = {
        "学生回答": answers,
        "student_meta": {
            "甲": {
                "student_id": "001",
                "grading_review": True,
                "needs_manual_review": True,
            }
        },
    }
    raw = {
        "甲": {"score": None, "needs_manual_review": True},
        "乙": {"score": 42, "scoring_criteria": "原评"},
        "丙": 0,
        "丁": 70,
        "戊": 80,
        "己": 100,
    }
    (directory / "original_student_score.json").write_text(json.dumps(raw))
    (directory / "normalized_student_score.json").write_text(json.dumps({"乙": 60}))
    wb = xlwt.Workbook()
    sheet = wb.add_sheet("模板")
    for col, title in enumerate(["学生姓名", "学号/工号", "分数", "作业批语"]):
        sheet.write(1, col, title)
    for row, name in enumerate(answers, 2):
        sheet.write(row, 0, name)
        sheet.write(row, 1, f"{row - 1:03d}")
        sheet.write(row, 3, "原有")
    path = directory / "grade.xls"
    wb.save(str(path))
    with database.SessionLocal() as db:
        db.add(models.Assignment(id="a", class_id="c", title="实训", status="graded", review_url="offline"))
        for i, key in enumerate(("old", "new", "failed")):
            db.add(
                models.Task(
                    id=key,
                    type="grade",
                    status="success" if i < 2 else "failed",
                    end_time=datetime(2026, 1, i + 1),
                )
            )
            db.add(models.TaskMeta(task_id=key, assignment_id="a"))
        db.add(models.CrawlResult(assignment_id="a", job_id="j", payload_json=json.dumps(payload)))
        db.add(models.ImportTemplate(assignment_id="a", filename=path.name, content=path.read_bytes()))
        db.commit()
    return directory


def grade(path, row=2):
    return xlrd.open_workbook(str(path)).sheet_by_index(0).row_values(row)[2:4]


def test_scores_distribution_clear_review_and_upload(panel, graded):
    initial = panel.get(URL).json()
    by_name = {s["name"]: s for s in initial["students"]}
    assert by_name["甲"]["student_id"] == "001" and by_name["甲"]["has_attachment"]
    assert by_name["甲"]["anomalies"] == ["needs_manual_review"]
    assert by_name["乙"]["original_score"] == 42 and by_name["乙"]["final_score"] == 60
    assert by_name["乙"]["scoring_criteria"] == "原评"
    assert "zero_score" in by_name["丙"]["anomalies"]
    assert "high_outlier" in by_name["己"]["anomalies"]
    assert initial["summary"] == {
        "total_students": 6,
        "scored_count": 5,
        "mean": 62,
        "median": 70,
        "min_score": 0,
        "max_score": 100,
        "manual_review_count": 1,
        "manual_override_count": 0,
        "histogram": [{"bucket": key, "count": 1} for key in ("0-59", "60-69", "70-79", "80-89", "90-100")],
    }
    assert panel.get("/data/classes/c/assignments").json()[0]["has_attachment_manual_review"]
    saved = panel.put(URL, json=EDIT)
    assert saved.status_code == 200, saved.text
    result = saved.json()
    assert result == panel.get(URL).json()
    assert result["summary"]["manual_override_count"] == 1 and result["summary"]["manual_review_count"] == 0
    assert result["summary"]["median"] == 75
    assert result["summary"]["histogram"][3]["count"] == 2
    assert not panel.get("/data/classes/c/assignments").json()[0]["has_attachment_manual_review"]
    assert panel.get("/data/assignments/a").json()["manual_review_count"] == 0
    assert panel.get("/dashboard/metrics").json()["summary"]["manual_review_assignments"] == 0
    item = next(s for s in result["students"] if s["name"] == "甲")
    assert item["manual_score"] == item["final_score"] == 85 and item["has_attachment"]
    assert item["updated_at"] == result["updated_at"] and not item["anomalies"]
    manual = json.loads((graded / "manual_score_overrides.json").read_text())
    assert manual["updated_at"] == manual["overrides"]["甲"]["updated_at"]
    assert grade(graded / "grade.xls") == [85, "人工核验"]
    assert grade(graded / "grade.xls", 3) == [60, "原评"]
    assert panel.put(URL, json={"overrides": [{"name": "甲", "score": 90}]}).status_code == 200
    with database.SessionLocal() as db:
        assert task_manager._load_latest_scores("a", db)["甲"] == 90
        path = task_manager._prepare_upload_template("a", "upload", db)
        assert grade(path) == [90, "人工核验"]
        task_manager._apply_plagiarism_penalty(
            "a", path, {"students": ["甲"], "mode": "deduct", "amount": 8}, db
        )
        assert grade(path) == [82, "人工核验"]
        assert grade(graded / "grade.xls") == [90, "人工核验"]


def test_batch_validation_and_concurrent_updates(panel, graded):
    one = {"name": "乙", "score": 95}
    for invalid in [[], [one, one], [one, {"name": "不存在", "score": 1}]]:
        assert panel.put(URL, json={"overrides": invalid}).status_code == 422
    assert not (graded / "manual_score_overrides.json").exists()
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda row: panel.put(URL, json={"overrides": [row]}), [one, EDIT["overrides"][0]])
        )
    assert all(r.status_code == 200 for r in results)
    assert panel.get(URL).json()["summary"]["manual_override_count"] == 2
    assert grade(graded / "grade.xls", 3) == [95, "原评"]


def test_no_comments_and_optional_template(panel, graded):
    panel.put("/configs/", json=[{"key": "write_grading_comments", "value": False}])
    assert panel.put(URL, json=EDIT).status_code == 200
    template = graded / "grade.xls"
    assert grade(template) == [85, "原有"]
    template.unlink()
    assert panel.put(URL, json=EDIT).status_code == 200


def test_commit_failure_restores_files_and_flags(panel, graded, monkeypatch):
    before = {p.name: p.read_bytes() for p in graded.iterdir()}

    def fail(_self):
        raise OperationalError("commit", {}, Exception("disk full"))

    with monkeypatch.context() as patch:
        patch.setattr(database.SessionLocal.class_, "commit", fail)
        assert panel.put(URL, json=EDIT).status_code == 409
    assert before == {p.name: p.read_bytes() for p in graded.iterdir()}
    assert panel.get(URL).json()["summary"]["manual_review_count"] == 1
    assert panel.put(URL, json=EDIT).status_code == 200


@pytest.mark.parametrize("batch", [False, True])
def test_upload_removes_only_owned_empty_directory(panel, graded, monkeypatch, batch):
    with database.SessionLocal() as db:
        crud.upsert_chaoxing_session(db, crud.get_user(db, "tester").id, "password", [], "active")
    browser = MagicMock(start=AsyncMock(), stop=AsyncMock())
    monkeypatch.setattr(task_manager, "_create_browser", lambda: browser)
    mock = AsyncMock(return_value={"status": "uploaded"})
    monkeypatch.setattr(HomeworkProcessor, "upload_import_template", mock)
    if batch:
        asyncio.run(task_manager._run_upload_batch_task("batch", ["a"]))
    else:
        asyncio.run(task_manager._run_upload_task("single", "a"))
    assert mock.await_count == 1
    assert not mock.await_args.args[-1].parent.exists() and graded.exists()


def test_corrupt_template_cannot_publish_partial_edit(panel, graded):
    path = graded / "grade.xls"
    path.write_bytes(b"invalid template")
    assert panel.put(URL, json=EDIT).status_code == 409
    assert path.read_bytes() == b"invalid template"
    assert not (graded / "manual_score_overrides.json").exists()
    assert panel.get(URL).json()["summary"]["manual_review_count"] == 1


def test_manual_override_without_clear_stays_out_of_excel(panel, graded):
    payload = {"overrides": [{"name": "甲", "score": 80}, {"name": "乙", "score": 92.5}]}
    result = panel.put(URL, json=payload)
    assert result.status_code == 200
    assert result.json()["summary"]["manual_review_count"] == 1
    assert grade(graded / "grade.xls") == ["", "原有"]
    assert grade(graded / "grade.xls", 3) == [92.5, "原评"]


def test_grade_directory_symlink_rejected(panel, graded, tmp_path):
    outside = tmp_path / "outside"
    graded.rename(outside)
    graded.symlink_to(outside, target_is_directory=True)
    assert panel.get(URL).status_code == panel.put(URL, json=EDIT).status_code == 409
    assert not (outside / "manual_score_overrides.json").exists()
