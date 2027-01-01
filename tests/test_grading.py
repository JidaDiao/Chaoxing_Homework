import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from config import parse_config
from grader.completions_client import CompletionsClient
from grader.llm_client import LLMClient
from grader.message_builder import MessageBuilder
from grader.score_processor import ScoreProcessor
from grader.score_processor_v2 import ScoreProcessorV2
from grader.structured import grading_schema


def test_cli_lists_and_boolean_flags():
    args = parse_config(
        [
            "--mode",
            "crawl",
            "--class_list",
            "class one",
            "class2",
            "--course_urls",
            "url1,url2",
            "--homework_name_list",
            "one",
            "two",
            "--use_qr_code",
            "false",
            "--pulling_students_up",
            "0",
        ]
    )
    assert args.class_list == ["class one", "class2"]
    assert args.course_urls == ["url1", "url2"] and args.homework_name_list == ["one", "two"]
    assert not args.use_qr_code and not args.pulling_students_up
    with pytest.raises(SystemExit):
        parse_config(["--use_qr_code", "maybe"])


@pytest.mark.parametrize("stem", [True, False])
def test_image_identity_with_duplicates_and_failure(monkeypatch, stem):
    done = Event()
    calls = []

    def download(url):
        calls.append(url)
        if url == "bad":
            raise TimeoutError()
        if url == "first":
            assert done.wait(2)
        else:
            done.set()
        return url

    monkeypatch.setattr("grader.message_builder.download_image", download)
    answer = {"text": [], "images": ["first", "bad", "last", "first"]}
    builder = MessageBuilder("", "")
    if stem:
        parts = builder._build_question_stem({"题目": {"1": {"题干": answer, "正确答案": "a"}}})
    else:
        parts = builder.create_student_messages_with_images({"学生回答": {"A": {"1": answer}}}, "A")[0][
            "content"
        ]
    assert sorted(calls) == ["bad", "first", "last"]
    order = [
        p.get("image_url", {}).get("url", "failed").split(",")[-1]
        for p in parts
        if "image_url" in p or "下载失败" in p["text"]
    ]
    assert order == ["first", "failed", "last", "first"]


@pytest.mark.parametrize("processor", [ScoreProcessor, ScoreProcessorV2])
def test_monotone_normalization(processor):
    values = {n: n for n in range(101)}
    scores = processor.normalize_score(values, 60, 85, 20, 90)
    assert list(scores.values()) == sorted(scores.values())
    assert all(scores[n] >= n for n in values)
    assert scores[85] == 85 and scores[55] == 72.5
    assert processor.normalize_score(values, 60, 85, 90, 90) == values
    assert processor.normalize_score(values, 60, 85, 20, 90, False)[90] == 85


@pytest.mark.parametrize("client", [LLMClient, CompletionsClient])
def test_json_handles_fences_code_and_escaped_quotes(client):
    payload = {"comment": 'if (ok) { printf("} }"); \\ {'}
    raw = json.dumps(payload)
    assert client._extract_json("text before " + raw + " after") == payload
    fence = chr(96) * 3
    assert client._extract_json("{}\n" + fence + "json\n" + raw + "\n" + fence) == payload


@pytest.mark.parametrize("responses", [True, False])
def test_structured_output_fallback(responses):
    cls = LLMClient if responses else CompletionsClient
    client = cls.__new__(cls)
    client.client = Mock()
    client.default_model = "mock"
    response = SimpleNamespace(
        id="123",
        output_text='{"ok":true}',
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok":true}'))],
    )
    create = client.client.responses.create if responses else client.client.chat.completions.create
    create.side_effect = [ValueError("json_schema unsupported"), response]
    schema = grading_schema(["甲"], standard=True)
    if responses:
        result = client.create_response("test", json_schema=schema)
        assert create.call_args_list[0].kwargs["text"]["format"]["type"] == "json_schema"
        assert "text" not in create.call_args.kwargs
    else:
        result = client.create_completion([], json_schema=schema)
        assert create.call_args_list[0].kwargs["response_format"]["json_schema"] == schema
        assert "response_format" not in create.call_args.kwargs
    assert result.parsed_json == {"ok": True}


def result(*students, prepare=False):
    payload = {"student_scores": {k: {"score": 75, "scoring_criteria": "ok"} for k in students}}
    if prepare:
        payload["grading_standard"] = "rubric"
    return SimpleNamespace(parsed_json=payload, response_id="-".join(students))


def test_second_attempt_preserves_existing_scores_and_gen_retries(monkeypatch):
    model = Mock()
    waits = []
    monkeypatch.setattr("grader.score_processor.time.sleep", waits.append)
    scorer = ScoreProcessor(model, "a", "b", number_prepare_min=1, retry_max=2, retry_backoff_sec=0.25)
    scorer.set_student_answers({"a": [], "b": []}, final_scores={"old": {"score": 92}})
    model.create_completion.side_effect = [
        result("bad"),
        result("a", "b", prepare=True),
        TimeoutError(),
        result("c"),
    ]
    assert scorer.prepare_score([], 2) == "rubric"
    assert not scorer.get_uncorrected_answers()
    scorer.gen_score(0, {"c": []}, [])
    assert waits == [0.25, 0.25]
    assert set(scorer.get_final_scores()) == {"a", "b", "c", "old"}


def test_batch_split_and_generation_settings(monkeypatch):
    model = Mock()
    waits = []
    monkeypatch.setattr("grader.score_processor_v2.time.sleep", waits.append)
    scorer = ScoreProcessorV2(
        model,
        "a",
        "b",
        batch_size=12,
        temperature_prepare=0.1,
        temperature_gen=0.2,
        max_tokens_prepare=101,
        max_tokens_gen=202,
        retry_backoff_sec=0.4,
    )
    assert scorer.batch_size == 12
    scorer.MAX_RETRIES = 2
    model.create_context.return_value = "context"
    model.create_response.return_value = result("sample", prepare=True)
    scorer.initialize_context({"题目": {}}, "assignment")
    scorer.generate_grading_standard({"sample": []}, 1)
    params = model.create_response.call_args.kwargs
    assert params["temperature"] == 0.1 and params["max_tokens"] == 101
    model.create_response_with_context.side_effect = [result(), result(), result("甲"), result("乙")]
    scored = scorer.grade_students_batch({"甲": [], "乙": []})
    assert [s.name for s in scored] == ["甲", "乙"]
    assert waits == [0.4]
    params = model.create_response_with_context.call_args.kwargs
    assert params["last_response_id"] == "甲"
    assert params["temperature"] == 0.2 and params["max_tokens"] == 202
    assert params["json_schema"]["strict"]


@pytest.mark.parametrize("version", ["responses", "completions"])
def test_invalid_single_student_isolated_without_zero(version):
    model = Mock()
    replies = [result(), result(), result("ok")]
    if version == "responses":
        scorer = ScoreProcessorV2(model, "a", "b", batch_size=2, context_mode="stateless")
        scorer.MAX_RETRIES = 1
        scorer.initialize_context({"题目": {}}, "id")
        model.create_response_with_context.side_effect = replies
        scorer.grade_students_batch({"bad": [], "ok": []})
    else:
        scorer = ScoreProcessor(model, "a", "b", retry_max=1)
        model.create_completion.side_effect = replies
        scorer.gen_score(0, {"bad": [], "ok": []}, [])
    scores = scorer.get_final_scores()
    assert scores["ok"]["score"] == 75
    assert scores["bad"]["score"] is None and scores["bad"]["needs_manual_review"]


def test_api_outage_does_not_multiply_batch_requests():
    from grader.score_processor_v2 import GradingError

    model = Mock()
    model.create_response_with_context.side_effect = TimeoutError()
    scorer = ScoreProcessorV2(model, "a", "b", batch_size=20, context_mode="stateless", retry_backoff_sec=0)
    scorer.MAX_RETRIES = 2
    scorer.initialize_context({"题目": {}}, "id")
    with pytest.raises(GradingError):
        scorer.grade_students_batch({"a": [], "b": []})
    assert model.create_response_with_context.call_count == 2
    assert scorer.get_final_scores() == {}


def test_legacy_config_ignores_host_argv(monkeypatch):
    monkeypatch.setattr("sys.argv", ["host", "--not-a-cli-option"])
    from config import config
    from config.args import config as legacy

    assert legacy is config and config.mode == "all"
    assert parse_config(["--mode", "grade"]).mode == "grade"
