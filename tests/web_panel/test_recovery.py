import asyncio
import io
import json
from contextlib import asynccontextmanager
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image

from core.browser import BrowserManager
from crawler.client import CrawlerClient
from crawler.processor import HomeworkProcessor
from tests.test_homework import mixed
from web_panel import crud, database, models, schemas
from web_panel.services.chaoxing_client import ChaoxingClient
from web_panel.services.plagiarism_detector import PlagiarismDetector, PlagiarismGroup
from web_panel.services.task_manager import task_manager


def setup_assignment(db, key):
    user = crud.get_user(db, "tester")
    cookies = [{"name": "id", "value": "sample"}]
    crud.upsert_chaoxing_session(db, user.id, "password", cookies, "active")
    crud.upsert_course(db, key, "course", "https://example.invalid/course")
    crud.upsert_class(db, key, key, "class")
    crud.upsert_assignment(db, key, key, "title", "graded", None, "review", 9)
    crud.upsert_import_template(db, key, None, "mock.xls", None, b"mock")
    db.add(
        models.CrawlResult(
            assignment_id=key, job_id="fixture", payload_json=json.dumps(mixed(), ensure_ascii=False)
        )
    )
    db.commit()
    return user.id


def test_assignment_refresh_keeps_history_and_attachment_api(client, monkeypatch):
    service = ChaoxingClient()
    with database.SessionLocal() as db:
        uid = setup_assignment(db, "refresh")
        uploaded = datetime(2026, 1, 1)
        crud.update_assignment_upload_status(db, "refresh", "上传失败", uploaded, "prior")
        hidden = dict(
            id="refresh", title="updated", status="unknown", review_url="new", due_at=None, pending_count=1
        )
        new = dict(hidden, id="another", pending_count=8)
        monkeypatch.setattr(service, "_fetch_assignments", AsyncMock(return_value=[hidden, new]))
        for refresh in (True, False):
            results = asyncio.run(service.list_assignments(db, uid, "refresh", refresh=refresh))
            assert [item.id for item in results] == ["another"]
        row = db.get(models.Assignment, "refresh")
        assert row.status == "graded" and row.title == "updated" and row.pending_count == 1
        assert row.upload_status == "上传失败" and row.uploaded_at == uploaded and row.upload_error == "prior"
        assert crud.get_import_template_by_assignment(db, row.id).content == b"mock"
        assert crud.get_latest_crawl_result_by_assignment(db, row.id)
        assert len(crud.list_assignments(db, "refresh")) == 2

    item = client.get("/data/classes/refresh/assignments").json()[0]
    assert item["manual_review_count"] == 1 and item["has_attachment_manual_review"]
    students = client.get("/data/assignments/refresh/students").json()
    second = next(s for s in students if s["student_id"] == "00124")
    assert second["needs_manual_review"] and second["has_attachment"] and second["attachment_count"] == 1
    detail = client.get("/data/assignments/refresh/students/" + second["name"]).json()
    assert detail["student_id"] == "00124" and detail["attachments"][0]["name"] == "作业.doc"


class OfflineBrowser:
    def __init__(self):
        self.start = AsyncMock()
        self.stop = AsyncMock()
        self.set_cookies = Mock()

    @asynccontextmanager
    async def new_context(self):
        yield SimpleNamespace(new_page=AsyncMock(return_value=Mock()))


def test_refresh_all_reuses_course_list(client, monkeypatch):
    service = ChaoxingClient()
    assert (
        service._parse_courses('<a href="?courseId=1">课程<span>已结课</span></a>', "https://x/")[0][1]
        == "课程"
    )
    monkeypatch.setattr(
        service,
        "list_courses",
        AsyncMock(
            return_value=[schemas.Course(id="1", name="course", course_url="https://example.invalid/")]
        ),
    )
    monkeypatch.setattr(service, "_create_browser", lambda **kwargs: OfflineBrowser())
    resolve = AsyncMock(return_value="https://example.invalid/work/list?selectClassid=0")
    monkeypatch.setattr(service, "_resolve_homework_list_url", resolve)
    monkeypatch.setattr(
        CrawlerClient,
        "fetch_html",
        AsyncMock(
            return_value="""
        <li class="classli" title="a" data="1"></li><li class="classli" title="b" data="2"></li>"""
        ),
    )
    parse = AsyncMock(
        side_effect=[
            [
                dict(
                    id=cid,
                    title="reloaded",
                    status="unknown",
                    due_at=None,
                    review_url="mock",
                    pending_count=0,
                )
            ]
            for cid in ("1", "2")
        ]
    )
    monkeypatch.setattr(service, "_parse_assignment_pages", parse)
    with database.SessionLocal() as db:
        uid = setup_assignment(db, "1")
        result = asyncio.run(service.refresh_all(db, uid))
        resolve.assert_awaited_once()
        assert [call.args[1][-1] for call in parse.await_args_list] == ["1", "2"]
        assert result["assignments"] == 0 and not result["errors"]
        assert db.get(models.Assignment, "1").status == "graded"
        assert db.get(models.Assignment, "2").title == "reloaded"


def test_fallback_browser_and_concurrent_recovery(monkeypatch):
    browser = Mock()
    browser.is_connected.return_value = True
    browser.close = AsyncMock(side_effect=RuntimeError("Target closed"))
    context = Mock(add_cookies=AsyncMock(), close=AsyncMock())
    browser.new_context = AsyncMock(return_value=context)
    driver = Mock(stop=AsyncMock())
    launch = AsyncMock(side_effect=[RuntimeError("Executable doesn't exist"), browser, browser])
    driver.chromium.launch = launch
    monkeypatch.setattr(
        "core.browser.async_playwright", lambda: SimpleNamespace(start=AsyncMock(return_value=driver))
    )

    async def exercise():
        manager = BrowserManager()
        await manager.start()
        assert manager.is_alive()
        assert launch.call_args.kwargs["channel"] == "chrome"
        await asyncio.gather(manager.restart(1), manager.restart(1))
        assert manager.generation == 2
        await manager.stop()
        assert not manager.is_alive()

    asyncio.run(exercise())


def test_batch_upload_reinjects_session_on_disconnect(monkeypatch, client, tmp_path):
    with database.SessionLocal() as db:
        setup_assignment(db, "upload")
    initial, fresh = Mock(), Mock()
    contexts = [Mock(add_cookies=AsyncMock(), close=AsyncMock()) for _ in range(2)]
    for browser, context in zip((initial, fresh), contexts):
        browser.new_context = AsyncMock(return_value=context)
        browser.close = AsyncMock()
        browser.is_connected.return_value = True
    driver = Mock(stop=AsyncMock())
    driver.chromium.launch = AsyncMock(side_effect=[initial, fresh])
    monkeypatch.setattr(
        "core.browser.async_playwright", lambda: SimpleNamespace(start=AsyncMock(return_value=driver))
    )
    monkeypatch.setattr(task_manager, "_create_browser", BrowserManager)
    monkeypatch.setattr(task_manager, "_prepare_upload_template", lambda *args: tmp_path / "mock.xls")
    upload = AsyncMock(side_effect=[RuntimeError("Connection closed"), {"status": "uploaded"}])
    monkeypatch.setattr(HomeworkProcessor, "upload_import_template", upload)
    asyncio.run(task_manager._run_upload_batch_task("batch", ["upload", "upload"]))
    assert driver.chromium.launch.await_count == 2 and upload.await_count == 2
    for context in contexts:
        context.add_cookies.assert_awaited_once_with([{"name": "id", "value": "sample"}])
    with database.SessionLocal() as db:
        assert db.get(models.Assignment, "upload").upload_status == "已上传"
        assert sorted(item.status for item in crud.list_upload_records(db, "upload")) == ["failed", "success"]


def test_transitive_groups_and_generic_rules():
    detector = PlagiarismDetector()
    groups = [PlagiarismGroup(pair, set(pair)) for pair in ["ab", "cd", "ef", "bc"]]
    assert {frozenset(g.students) for g in detector._merge_groups(groups)} == {
        frozenset("abcd"),
        frozenset("ef"),
    }
    assert not detector._hard_requirement_flags("题目1", "essay", [])
    assert detector._hard_requirement_flags("unknown", "", [])
    assert PlagiarismDetector(lambda *args: ["custom"])._hard_requirement_flags("题", "answer", []) == [
        "custom"
    ]


def test_dhash_does_not_cache_failure(monkeypatch):
    detector = PlagiarismDetector()
    buffer = io.BytesIO()
    Image.new("L", (12, 12)).save(buffer, "PNG")
    get = Mock(side_effect=[TimeoutError(), Mock(content=buffer.getvalue())])
    monkeypatch.setattr("web_panel.services.plagiarism_detector.requests.get", get)
    url = "https://example.invalid/photo"
    assert detector._download_image_hash(url) is None
    assert detector._download_image_hash(url) == detector._download_image_hash(url) == 0
    assert get.call_count == 2 and get.call_args.kwargs["headers"]["Referer"] == "https://mooc1.chaoxing.com/"


def test_key_files_restart_and_corruption(tmp_path, monkeypatch):
    from cryptography.fernet import InvalidToken
    from web_panel import security_utils

    monkeypatch.setenv("WEB_PANEL_DATA_DIR", str(tmp_path))
    key = security_utils._key("SECRET_KEY", "jwt.key")
    assert len(key) >= 48 and (tmp_path / "jwt.key").stat().st_mode & 0o077 == 0
    assert security_utils._key("SECRET_KEY", "jwt.key") == key
    monkeypatch.setenv("SECRET_KEY", "env-priority")
    assert security_utils._key("SECRET_KEY", "jwt.key") == "env-priority"
    with pytest.raises(InvalidToken):
        security_utils.decrypt("fernet:v1:invalid")


def test_grading_snapshot_does_not_overwrite_recent_edit(client, tmp_path):
    with database.SessionLocal() as db:
        setup_assignment(db, "edited")
        row = crud.get_latest_crawl_result_by_assignment(db, "edited")
        (tmp_path / "answer.json").write_text(row.payload_json)
    student = next(iter(mixed()["学生回答"]))
    (tmp_path / "original_student_score.json").write_text(
        json.dumps({student: {"score": None, "needs_manual_review": True}})
    )
    detail_url = "/data/assignments/edited/students/" + student
    task_manager._set_assignment_graded("edited", True, tmp_path)
    assert client.get(detail_url).json()["needs_manual_review"] is True
    assert client.put(detail_url, json={"answers": {"题目1": {"text": ["updated"]}}}).status_code == 200
    with pytest.raises(RuntimeError, match="答卷已更新"):
        task_manager._set_assignment_graded("edited", True, tmp_path)
    assert client.get(detail_url).json()["answers"]["题目1"]["text"] == ["updated"]


def test_parallel_upserts_preserve_teacher_fields(client):
    from concurrent.futures import ThreadPoolExecutor

    with database.SessionLocal() as db:
        setup_assignment(db, "parallel")

    def refresh(index):
        with database.SessionLocal() as db:
            crud.upsert_assignment(db, "parallel", "parallel", str(index), "unknown", None, None, index)
            crud.upsert_assignment_cache(db, "parallel")

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(refresh, range(8)))
    with database.SessionLocal() as db:
        assert db.get(models.Assignment, "parallel").status == "graded"
        assert len(crud.list_assignments(db, "parallel")) == 1


def test_invalid_class_refresh_rolls_back_with_cache(client):
    with database.SessionLocal() as db:
        setup_assignment(db, "rollback")
        with pytest.raises(KeyError):
            crud.refresh_assignments(
                db,
                "rollback",
                [
                    {"id": "rollback", "title": "must not persist"},
                    {"id": "incomplete"},
                ],
            )
        assert db.get(models.Assignment, "rollback").title == "title"
        assert crud.get_assignment_cache(db, "rollback") is None


def test_unconfirmed_upload_is_not_submitted_twice(client, monkeypatch, tmp_path):
    from crawler.processor import UploadUnconfirmed

    with database.SessionLocal() as db:
        setup_assignment(db, "unknown")
    browser = OfflineBrowser()
    browser.generation = 1
    monkeypatch.setattr(task_manager, "_create_browser", lambda: browser)
    monkeypatch.setattr(task_manager, "_prepare_upload_template", lambda *args: tmp_path / "upload.xls")
    upload = AsyncMock(side_effect=UploadUnconfirmed("check import history"))
    monkeypatch.setattr(HomeworkProcessor, "upload_import_template", upload)
    with pytest.raises(RuntimeError, match="部分作业上传失败"):
        asyncio.run(task_manager._run_upload_batch_task("uncertain", ["unknown"]))
    upload.assert_awaited_once()
    browser.stop.assert_awaited_once()
