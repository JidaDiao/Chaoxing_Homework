import json
from unittest.mock import Mock

import pytest

from grader.structured import request_with_schema
from utils import tools
from web_panel import main, database, models
from web_panel.services.plagiarism_detector import PlagiarismDetector


def test_identifier_normalization_and_fallback():
    detector = PlagiarismDetector()
    first = "for v in range(5):\n    print('first', v + v)"
    second = "for n in range(5):\n  print('other', n+n) # note"
    normalize = detector._normalize_code_loose
    assert normalize(first) == normalize(second)
    assert "VAR_1" in normalize(first) and "print" in normalize(first)
    assert normalize(first) != normalize(first.replace("v + v", "v + w"))
    assert normalize(first) != normalize(first.replace("print", "sum"))
    assert normalize("if x: # unfinished") == "ifx:"
    assert normalize('普通 文本 "abc"') == "普通文本str"
    assert normalize("普通文本") != normalize("另一份")
    payload = {"学生回答": {"甲": {"题": {"text": [first]}}, "乙": {"题": {"text": [second]}}}}
    review = detector.build_review("a", "作业", payload, {})
    assert any(e["type"] == "loose_text" for g in review["groups"] for e in g["evidence"])


def test_assignment_rules_and_cache(panel):
    url = "/assignments/plagiarism-review"
    payload = {"学生回答": {"甲": {"题1": {"text": ["print(42)"]}}}}
    with database.SessionLocal() as db:
        for key in ["a", "b"]:
            db.add(models.Assignment(id=key, title=key, class_id="c"))
            db.add(models.CrawlResult(assignment_id=key, job_id="j", payload_json=json.dumps(payload)))
        db.commit()
    default = {"assignment_ids": ["a", "b"]}
    assert not panel.post(url, json=default).json()["assignments"][0]["individual_flags"]
    custom = {
        **default,
        "required_keywords": ["for"],
        "assignment_required_keywords": {"b": [r"print\(\d+\)"]},
    }
    a, b = panel.post(url, json=custom).json()["assignments"]
    assert "for" in a["individual_flags"][0]["hard_flags"][0]
    assert not b["individual_flags"]
    assert not panel.post(url, json=default).json()["assignments"][0]["individual_flags"]
    assert panel.post(url, json={**default, "required_keywords": ["["]}).status_code == 422
    direct = PlagiarismDetector().build_review(
        "a", "作业", payload, {}, assignment_required_keywords={"a": ["hello"]}
    )
    assert "hello" in direct["individual_flags"][0]["hard_flags"][0]


@pytest.mark.parametrize("status,message", [(400, "Unsupported parameter"), (422, "extra_forbidden")])
def test_schema_capability_is_per_instance_and_callable(status, message):
    error = ValueError(message)
    error.status_code = status

    class Gateway:
        def __init__(self):
            self.calls = []

        def create(self, **params):
            self.calls.append(params)
            if "response_format" in params:
                raise error
            return "ok"

    for gateway in (Gateway(), Gateway()):
        for _ in range(2):
            assert request_with_schema(gateway.create, {}, {"schema": {}}) == "ok"
        assert len(gateway.calls) == 3 and gateway.calls[-2:] == [{}, {}]
    create = Mock(side_effect=[error, 1, 2])
    assert request_with_schema(create, {}, {"schema": {}}, responses=True) == 1
    assert request_with_schema(create, {}, {"schema": {}}, responses=True) == 2
    assert create.call_args.kwargs == {}


@pytest.mark.parametrize("status,message", [(400, "bad model"), (429, "json_schema"), (500, "text.format")])
def test_unrelated_errors_do_not_retry(status, message):
    error = ValueError(message)
    error.status_code = status
    create = Mock(side_effect=error)
    with pytest.raises(ValueError):
        request_with_schema(create, {}, {"schema": {}})
    create.assert_called_once()


def test_dotenv_skip_and_no_override(monkeypatch):
    load = Mock()
    monkeypatch.setattr(main, "load_dotenv", load)
    main.create_app()
    load.assert_not_called()
    monkeypatch.delenv("FASTAPI_TESTING")
    main.create_app()
    load.assert_called_once_with(override=False)


def test_image_resolver_live_config_and_environment(panel, monkeypatch):
    monkeypatch.setenv("IMAGE_SHORT_EDGE_MIN", "111")
    monkeypatch.setenv("IMAGE_LONG_EDGE_MAX", "888")
    assert tools._get_image_resize_bounds() == (256, 1024)
    panel.put("/configs/", json=[{"key": "image_short_edge_min", "value": 333}])
    assert tools._get_image_resize_bounds() == (333, 1024)
    monkeypatch.setattr(tools, "_config_resolver", None)
    assert tools._get_image_resize_bounds() == (111, 888)


def test_secret_batch_preserves_mask_and_clears_only_requested_secret(panel):
    panel.put("/configs/", json=[{"key": key, "value": "sample"} for key in ("api_key", "password")])
    data = panel.put(
        "/configs/", json=[{"key": "api_key", "value": ""}, {"key": "password", "value": "********"}]
    )
    assert {item["key"]: item["configured"] for item in data.json()} == {"api_key": False, "password": True}
    assert "sample" not in data.text
