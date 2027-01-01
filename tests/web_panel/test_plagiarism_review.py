import json
import uuid

from fastapi.testclient import TestClient

from web_panel import database, models
from web_panel.main import app
from web_panel.routers import course_crawl
from web_panel.services.task_manager import task_manager
from web_panel.services.plagiarism_detector import PlagiarismDetector
from grader.file_manager import FileManager


def test_plagiarism_review_reuses_cached_result(monkeypatch):
    assignment_id = f"plagiarism-cache-{uuid.uuid4()}"
    class_id = f"class-{assignment_id}"
    course_id = f"course-{assignment_id}"
    job_id = f"job-{assignment_id}"

    db = database.SessionLocal()
    try:
        db.add(models.Course(id=course_id, name="缓存测试课程"))
        db.add(models.CourseClass(id=class_id, course_id=course_id, name="缓存测试班级"))
        db.add(
            models.Assignment(
                id=assignment_id,
                class_id=class_id,
                title="缓存测试作业",
                status="graded",
                review_url="https://example.com/review",
            )
        )
        db.add(
            models.CrawlResult(
                job_id=job_id,
                assignment_id=assignment_id,
                payload_json=json.dumps(
                    {
                        "学生回答": {
                            "学生甲": {"题目1": {"text": ["print('same answer')"], "images": []}},
                            "学生乙": {"题目1": {"text": ["print('same answer')"], "images": []}},
                        }
                    },
                    ensure_ascii=False,
                ),
                summary="2 students",
            )
        )
        db.commit()
    finally:
        db.close()

    try:
        with TestClient(app) as client:
            response = client.post(
                "/assignments/plagiarism-review",
                json={"assignment_ids": [assignment_id], "image_similarity": False},
            )
            assert response.status_code == 200
            first_payload = response.json()
            assert first_payload["review_id"]
            assert first_payload["assignments"][0]["groups"]

            def fail_if_recomputed(*args, **kwargs):
                raise AssertionError("不应重新计算抄袭组")

            monkeypatch.setattr(PlagiarismDetector, "build_review", fail_if_recomputed)
            cached_response = client.post(
                "/assignments/plagiarism-review",
                json={"assignment_ids": [assignment_id], "image_similarity": False},
            )
            assert cached_response.status_code == 200
            cached_payload = cached_response.json()
            assert cached_payload["review_id"] == first_payload["review_id"]
            assert cached_payload["assignments"] == first_payload["assignments"]

            list_response = client.get("/assignments/plagiarism-reviews")
            assert list_response.status_code == 200
            assert any(item["id"] == first_payload["review_id"] for item in list_response.json())

            detail_response = client.get(f"/assignments/plagiarism-review/{first_payload['review_id']}")
            assert detail_response.status_code == 200
            detail_payload = detail_response.json()
            assert detail_payload["review_id"] == first_payload["review_id"]
            assert detail_payload["assignments"][0]["students"]
            assert detail_payload["assignments"][0]["students"][0]["answers"]
    finally:
        db = database.SessionLocal()
        try:
            db.query(models.PlagiarismReview).filter(
                models.PlagiarismReview.assignment_ids_json.contains(assignment_id)
            ).delete(synchronize_session=False)
            db.query(models.CrawlResult).filter(models.CrawlResult.assignment_id == assignment_id).delete()
            db.query(models.Assignment).filter(models.Assignment.id == assignment_id).delete()
            db.query(models.CourseClass).filter(models.CourseClass.id == class_id).delete()
            db.query(models.Course).filter(models.Course.id == course_id).delete()
            db.commit()
        finally:
            db.close()


def test_plagiarism_image_proxy_adds_referer_and_caches(monkeypatch, tmp_path):
    image_url = "https://p.ananas.chaoxing.com/star3/origin/example.png"
    image_bytes = b"\x89PNG\r\n\x1a\nproxy-image"
    calls = []

    class FakeImageResponse:
        content = image_bytes
        headers = {"content-type": "image/png"}

        def raise_for_status(self):
            return None

    def fake_get(url, headers, timeout):
        calls.append((url, headers, timeout))
        return FakeImageResponse()

    monkeypatch.setattr(course_crawl.requests, "get", fake_get)
    monkeypatch.setattr(
        course_crawl.config_provider,
        "get",
        lambda key, default=None: str(tmp_path) if key == "data_root_dir" else default,
    )

    with TestClient(app) as client:
        first = client.get("/assignments/plagiarism-image", params={"url": image_url})
        assert first.status_code == 200
        assert first.content == image_bytes
        assert first.headers["content-type"].startswith("image/png")
        assert calls[0][1]["Referer"] == course_crawl.IMAGE_PROXY_REFERER

        second = client.get("/assignments/plagiarism-image", params={"url": image_url})
        assert second.status_code == 200
        assert second.content == image_bytes
        assert len(calls) == 1

        blocked = client.get("/assignments/plagiarism-image", params={"url": "http://127.0.0.1/a.png"})
        assert blocked.status_code == 400


def test_plagiarism_penalty_respects_global_exempt_students(monkeypatch, tmp_path):
    saved_grades = {}

    monkeypatch.setattr(
        task_manager,
        "_load_latest_scores",
        lambda assignment_id, db: {"学生甲": 80.0, "学生乙": 82.0},
    )
    monkeypatch.setattr(task_manager, "_plagiarism_exempt_students", lambda: {"学生甲"})
    monkeypatch.setattr(
        FileManager,
        "save_grades",
        lambda grades, base_dir: saved_grades.update(grades),
    )

    task_manager._apply_plagiarism_penalty(
        "assignment-1",
        tmp_path / "score.xls",
        {"students": ["学生甲", "学生乙"], "mode": "cap", "amount": 59},
        db=None,
    )

    assert saved_grades == {"学生甲": 80.0, "学生乙": 59.0}


def test_plagiarism_penalty_skips_save_when_all_students_exempt(monkeypatch, tmp_path):
    monkeypatch.setattr(
        task_manager,
        "_load_latest_scores",
        lambda assignment_id, db: {"学生甲": 80.0},
    )
    monkeypatch.setattr(task_manager, "_plagiarism_exempt_students", lambda: {"学生甲"})

    def fail_save(*args, **kwargs):
        raise AssertionError("全部豁免时不应写入成绩模板")

    monkeypatch.setattr(FileManager, "save_grades", fail_save)

    task_manager._apply_plagiarism_penalty(
        "assignment-1",
        tmp_path / "score.xls",
        {"students": ["学生甲"], "mode": "cap", "amount": 59},
        db=None,
    )
