import json
from types import SimpleNamespace

import pytest

from web_panel import crud, database, models
from web_panel.services import config_loader
from web_panel.services.rubric_service import RubricService, Conflict
from grader.llm_client import LLMClient
from tests.test_consistent_grading import mark, rule


def seed(db):
    for key in "abc":
        course = "same" if key != "c" else "other"
        crud.upsert_course(db, course, "课程")
        crud.upsert_class(db, key, course, key + "班")
        crud.upsert_assignment(db, key, key, key, "ungraded", None, "mock")
        qid = "q" if key != "b" else "z"
        homework = {
            "题目": {
                qid: {"题干": {"text": ["输入命令"]}, "max_score": 6},
                "r": {"题干": {"text": ["解释"]}, "max_score": 4},
            },
            "学生回答": {
                name: {
                    qid: {"text": [] if i < 3 and key != "b" else ["pwd"]},
                    "r": {"text": ["test"]},
                }
                for i, name in enumerate("甲乙丙丁")
            },
        }
        db.add(
            models.CrawlResult(
                job_id=key, assignment_id=key, payload_json=json.dumps(homework)
            )
        )
        db.commit()


def draft(**kwargs):
    schema = kwargs["json_schema"]["schema"]["properties"]
    keys = schema["rubric"]["properties"]["questions"]["properties"]
    limits = {k: 4 if k == "r" else 6 for k in keys}
    return SimpleNamespace(
        parsed_json={
            "rubric": {"questions": {k: rule(n) for k, n in limits.items()}},
            "common_patterns": [],
            "anchors": {
                name: {k: mark(n) for k, n in limits.items()}
                for name in schema["anchors"]["properties"]
            },
        }
    )


@pytest.fixture
def api(panel, monkeypatch):
    with database.SessionLocal() as db:
        seed(db)
    monkeypatch.setattr(LLMClient, "create_response", lambda self, **kw: draft(**kw))
    return panel


def test_review_lock_clone_and_task(api):
    path = "/assignments/a/rubric"
    assert api.get(path).json()["status"] == "none"
    assert (
        api.post("/tasks/", json=dict(type="grade", assignment_id="a")).status_code
        == 409
    )
    data = api.post(path + "/prepare", json={"question_notes": {"q": "命令"}}).json()
    assert data["precheck"]["questions"]["q"]["abnormal_blank"]
    assert len(data["anchors"]) == 3
    assert api.put(path, json={"rubric": {"questions": {}}}).status_code == 422
    updated = api.put(
        path, json={"teacher_note": "补充", "reject_patterns": ["scan:blank:q"]}
    ).json()
    assert updated["common_patterns"][0]["decision"] == "rejected"
    assert (
        api.post(
            path + "/lock", json={"expected_updated_at": data["updated_at"]}
        ).status_code
        == 409
    )
    locked = api.post(path + "/lock").json()
    assert locked["status"] == "locked"
    assert api.put(path, json={"teacher_note": "改"}).status_code == 409
    badges = api.get(
        "/assignments/rubric-statuses?assignment_ids=a&assignment_ids=b&assignment_ids=c"
    ).json()
    assert [badges[k]["status"] for k in "abc"] == ["locked", "reusable", "none"]
    assert (
        api.post(
            "/assignments/c/rubric/prepare", json={"reuse_from": locked["id"]}
        ).status_code
        == 409
    )
    other = api.post(
        "/assignments/b/rubric/prepare", json={"reuse_parallel": True}
    ).json()
    assert other["status"] == "draft" and other["teacher_note"] == "补充"
    assert other["question_notes"] == {"z": "命令"}
    assert other["precheck"]["questions"]["z"]["blank_rate"] == 0
    assert other["parallel"][0]["precheck"]["questions"]["q"]["blank_rate"] == 0.75
    assert (
        api.post(
            "/tasks/",
            json=dict(type="grade", assignment_id="b", rubric_id=locked["id"]),
        ).status_code
        == 409
    )
    assert (
        api.post(
            "/tasks/",
            json=dict(type="grade", assignment_id="a", rubric_id=locked["id"]),
        ).status_code
        == 202
    )
    from tests.web_panel.test_tasks import _finish_tasks

    api.portal.call(_finish_tasks)
    assert api.post(path + "/unlock").json()["status"] == "draft"


@pytest.mark.parametrize("accept", [False, True])
def test_automatic_oral_policy(api, accept):
    with database.SessionLocal() as db:
        data = RubricService(db, "a").for_grading(
            auto_approve=True, auto_accept_oral=accept
        )
        assert data["oral_rule_alert"] == ([] if accept else ["q"])
        assert data["rubric"]["questions"]["q"]["grading_mode"] == (
            "skipped_full_credit" if accept else "standard"
        )


def test_versioned_migration_and_race(api):
    with database.SessionLocal() as db:
        db.query(models.Migration).delete()
        crud.update_config(db, "temperature_gen", 0.5)
        crud.update_config(db, "llm_batch_size", 3)
        crud.update_config(db, "llm_concurrency", 1)
        crud.update_config(db, "temperature_prepare", 0.3)
        crud.update_config(db, "prepare_system_prompt", "自定义 每道题分数尽量均匀分配")
        config_loader.seed_configs(db)
        assert [
            crud.config_value(crud.get_config(db, k))
            for k in (
                "temperature_gen",
                "llm_batch_size",
                "llm_concurrency",
                "temperature_prepare",
            )
        ] == [0, 1, 3, 0.2]
        assert (
            crud.config_value(crud.get_config(db, "prepare_system_prompt"))
            == "自定义 按题目标注分值"
        )
        crud.update_config(db, "temperature_gen", 0.5)
        config_loader.seed_configs(db)
        assert crud.config_value(crud.get_config(db, "temperature_gen")) == 0.5
        api.post("/assignments/a/rubric/prepare")
        stale = RubricService(db, "a")
        api.post("/assignments/a/rubric/lock")
        with pytest.raises(Conflict):
            stale.transition("locked")


def test_changed_question_identity_invalidates_lock_and_parallel_badge(api):
    base = "/assignments/a/rubric"
    api.post(base + "/prepare").raise_for_status()
    api.post(base + "/lock").raise_for_status()
    with database.SessionLocal() as db:
        result = crud.get_latest_crawl_result_by_assignment(db, "a")
        payload = json.loads(result.payload_json)
        payload["题目"]["new"] = payload["题目"].pop("q")
        result.payload_json = json.dumps(payload)
        db.commit()
    assert api.get(base).json()["status"] == "none"
    assert api.get("/assignments/b/rubric").json()["parallel"] == []
    states = api.get(
        "/assignments/rubric-statuses?assignment_ids=a&assignment_ids=b"
    ).json()
    assert all(item["status"] == "none" for item in states.values())
    assert (
        api.post("/tasks/", json={"type": "grade", "assignment_id": "a"}).status_code
        == 409
    )


def test_migration_failure_rolls_back_marker(api, monkeypatch):
    with database.SessionLocal() as db:
        db.query(models.Migration).delete()
        crud.update_config(db, "temperature_prepare", 0.3)
        defaults = config_loader.get_default_configs
        monkeypatch.setattr(
            config_loader, "get_default_configs", lambda: [*defaults(), {}]
        )
        with pytest.raises(KeyError):
            config_loader.seed_configs(db)
        assert not db.query(models.Migration).count()
        assert crud.config_value(crud.get_config(db, "temperature_prepare")) == 0.3
        monkeypatch.setattr(config_loader, "get_default_configs", defaults)
        config_loader.seed_configs(db)
        assert crud.config_value(crud.get_config(db, "temperature_prepare")) == 0.2


def test_accept_blank_regenerate_and_remove_source(api):
    base = "/assignments/a/rubric"
    api.post(base + "/prepare").raise_for_status()
    data = api.put(
        base, json={"accept_patterns": ["scan:blank:q"], "regenerate": True}
    ).json()
    assert data["rubric"]["questions"]["q"]["grading_mode"] == "skipped_full_credit"
    api.post(base + "/lock").raise_for_status()
    api.post(
        "/assignments/b/rubric/prepare", json={"reuse_parallel": True}
    ).raise_for_status()
    with database.SessionLocal() as db:
        assert crud.delete_assignment_tree(db, "a")
        assert db.query(models.GradingRubric).one().source_rubric_id is None


def test_contract_schema_and_authorization(api):
    spec = api.get("/openapi.json").json()
    assert "QuestionScore" in spec["components"]["schemas"]
    assert "RubricResponse" in spec["components"]["schemas"]
    api.cookies.clear()
    assert api.get("/assignments/a/rubric").status_code == 401
    assert api.post("/assignments/a/rubric/prepare").status_code == 401
    assert api.get("/assignments/rubric-statuses?assignment_ids=a").status_code == 401
