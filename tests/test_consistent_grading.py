import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from grader.llm_validation import summarize_questions
from grader.rubric_schema import StructuredRubric
from grader.score_processor_v2 import ScoreProcessorV2
from web_panel.services.task_manager import task_context_id, task_manager


def rule(n):
    return dict(max_score=n, items=[dict(points=n, description="结果正确")])


def mark(n):
    return dict(score=n, matched_items=["结果"], deductions=[], reason="准确")


def test_exact_sum_and_validation():
    limits = dict(enumerate([12, 12, 6, 6, 6]))
    rubric = StructuredRubric(questions={str(i): rule(n) for i, n in limits.items()})
    questions = {str(i): mark(n) for i, n in limits.items()}
    assert summarize_questions(questions, rubric)[0] == 42
    for invalid in (-1, 12.001, True, float("nan"), "1"):
        with pytest.raises(ValueError):
            summarize_questions({**questions, "0": mark(invalid)}, rubric)
    rubric.questions["0"].grading_mode = "skipped_redistribute"
    questions["0"] = mark(0)
    assert summarize_questions(questions, rubric)[0] == 42
    for text, points in [("酌情", 1), ("1分左右", 1), ("明确", 0.98)]:
        with pytest.raises(ValueError):
            StructuredRubric(
                questions={
                    "q": dict(
                        max_score=1, items=[dict(points=points, description=text)]
                    )
                }
            )
    StructuredRubric(
        questions={
            "q": dict(max_score=1, items=[dict(points=0.99, description="明确")])
        }
    )


def test_identical_plain_text_once_mixed_images_and_frozen_logs(monkeypatch, tmp_path):
    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    monkeypatch.setattr("grader.score_processor_v2.download_image", lambda _: "REF")
    monkeypatch.setattr("grader.message_builder.download_image", lambda _: "IMG")
    client = Mock()
    seen = []

    def respond(**kw):
        fields = kw["json_schema"]["schema"]["properties"]["student_scores"][
            "properties"
        ]
        rows = {}
        for name, obj in fields.items():
            keys = obj["properties"]["questions"]["properties"]
            seen.extend(keys)
            rows[name] = {"score": 36, "questions": {k: mark(6) for k in keys}}
        return SimpleNamespace(parsed_json={"student_scores": rows})

    client.create_response_with_context.side_effect = respond
    processor = ScoreProcessorV2(
        client, "a", "b", context_mode="stateless", batch_size=1
    )
    answers = {
        name: {"a": {"text": ["useradd -G"]}, "b": {"images": ["x"]}}
        for name in "甲乙丙"
    }
    answers["丙"]["a"]["text"] = ["useradd -g"]
    payload = {
        "题目": {k: {"max_score": 6, "correct_images": ["ref"]} for k in "ab"},
        "学生回答": answers,
    }
    snapshot = {
        "status": "locked",
        "rubric": {"questions": {k: rule(6) for k in "ab"}},
        "teacher_note": "口头纠偏",
        "anchors": [
            {"answers": answers[n], "questions": {"a": mark(6), "b": mark(6)}}
            for n in "甲丙"
        ],
    }
    processor.load_locked_rubric(payload, snapshot)
    task_manager._attach_log_handlers("frozen")
    token = task_context_id.set("frozen")
    try:
        scores = processor.grade_locked(answers)
    finally:
        task_context_id.reset(token)
        task_manager._detach_log_handlers("frozen")
    assert seen.count("a") == 2 and seen.count("b") == 3
    assert len(scores) == 3 and all(row["score"] == 12 for row in scores.values())
    assert scores["甲"]["question_scores"]["a"] == scores["乙"]["question_scores"]["a"]
    assert (tmp_path / "task-frozen.log").read_text().count("逐题批改批次") == 3
    for call in client.create_response_with_context.call_args_list:
        content = call.kwargs["input_content"]
        assert content[: len(processor._frozen)] == processor._frozen
        prompt = json.dumps(content, ensure_ascii=False)
        assert "口头纠偏" in prompt and "参考答案图片" in prompt and "REF" in prompt
        assert prompt.count("Frozen Anchor") == 2
