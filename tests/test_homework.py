import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import xlrd
import xlwt

from config import parse_config
from core.homework import merge_results
from crawler.processor import HomeworkProcessor
from grader.file_manager import FileManager
from grader.grading_plan import GradingPlan
from grader.homework_grader import HomeworkGrader


def mark_list():
    return "".join(
        f"""<ul class="dataBody_td">
    <li><div class="py_name">同名</div></li><li>{sid}</li>
    <li><a class="cz_py" data="/review/{sid}">{action}</a></li></ul>"""
        for sid, action in (("00123", "批阅"), ("00124", "查看"))
    )


def subjective(answer):
    return f"""<div class="mark_item1"><span>（简答题，9.5分）</span>
    <div class="hiddenTitle">说明题</div><dl id="stuanswer_8">{answer}</dl></div>"""


CHOICE = """<div class="mark_item1" data-question-id="7">
<span>(多选题, 3分)</span><div class="hiddenTitle">选择题</div>
<div class="mark_key"><span class="mark_answer">AC</span></div>
<span class="mark_score">2分</span></div>"""


def mixed():
    processor = HomeworkProcessor(None)
    processor._get_student_list = AsyncMock(return_value=processor._parse_student_list(mark_list()))
    processor._get_student_answers = AsyncMock(
        side_effect=[
            processor._parse_student_answers(CHOICE + subjective("<pre>print(1)</pre><div>done</div>")),
            processor._parse_student_answers(
                subjective('<iframe class="attach-iframe" title="作业.doc" src="/work"></iframe>') + CHOICE
            ),
        ]
    )
    data = asyncio.run(processor.get_all_students_data("mock"))
    return processor.format_results(data)


def template(path):
    book = xlwt.Workbook()
    sheet = book.add_sheet("sheet")
    for i, col in enumerate(("学号/工号", "学生姓名", "分数", "作业批语", "状态")):
        sheet.write(1, i, col)
    for i, sid in enumerate(("00124", "00123", "", "00222"), start=2):
        sheet.write(i, 0, sid)
        sheet.write(i, 1, {4: "唯一", 5: "冲突"}.get(i, "同名"))
        sheet.write(i, 2, 66)
        sheet.write(i, 3, "原批语")
    book.save(str(path))


def test_student_identity_attachments_and_alignment():
    payload = mixed()
    first, second = payload["学生回答"]
    assert first != second
    assert payload["student_meta"][second]["student_id"] == "00124"
    assert payload["student_meta"][first]["review_status"] == "批阅"
    assert payload["题目"]["题目2"]["max_score"] == 9.5
    assert payload["题目"]["题目1"]["is_objective"]
    assert payload["学生回答"][first]["题目1"]["objective_score"] == 2
    assert "print(1)" in payload["学生回答"][first]["题目2"]["text"][0]
    assert payload["学生回答"][second]["题目2"]["needs_manual_review"]
    assert payload["学生回答"][second]["题目2"]["attachments"][0]["name"] == "作业.doc"
    assert payload["学生回答"][second]["题目1"]["text"] == ["AC"]


@pytest.mark.parametrize("student, reference", [("(单选题, 100分)", "示例"), ("正文", "（判断题，2分）")])
def test_answer_text_cannot_define_question_type_or_score(student, reference):
    html = f"""<div class="mark_item1"><div class="hiddenTitle">说明题</div>
        <dl id="stuanswer_8">{student}</dl>
        <dl id="correctanswer_8">参考答案：{reference}</dl></div>"""
    question, = HomeworkProcessor(None)._parse_student_answers(html)
    assert question["question_type"] is None and question["max_score"] is None
    assert not question["is_objective"]
    assert question["student_answer"]["text"] == [student]
    assert question["correct_answer"] == reference


@pytest.mark.parametrize("sample_size", [0, 1])
def test_completions_early_exit_preserves_scores(tmp_path, monkeypatch, sample_size):
    grader = HomeworkGrader(parse_config(["--api_key", "offline"]))
    grader.completions_client = Mock()
    grader.message_builder = Mock()
    grader.file_manager = Mock()
    monkeypatch.setattr(grader, "_resolve_sample_size", lambda available: sample_size)
    monkeypatch.setattr("grader.homework_grader.ScoreProcessor.prepare_score", Mock(return_value=""))
    saved = {"graded": {"score": 90}}
    scores = grader._run_completions_flow(
        {"maximum": 100}, {"pending": []}, {}, saved, None, str(tmp_path), Mock()
    )
    assert scores == {"graded": {"score": 90}}


def test_normalized_stem_and_partial_crawl():
    processor = HomeworkProcessor(None)
    items = processor._parse_student_answers(
        subjective("<ul><li>code</li></ul><table><tr><td>42</td></tr></table>").replace(
            "stuanswer_8", "stuanswer_"
        )
        + subjective('<a href="/file.pdf">report</a>')
        .replace("说明题", "附件题")
        .replace("stuanswer_8", "stuanswer_")
    )
    one = processor.format_results({"a": items})
    items[0]["description"] = {"text": [" 2. 说明 题 "]}
    two = processor.format_results({"b": list(reversed(items))})
    payload = merge_results(one, two)
    assert len(payload["题目"]) == 2
    assert payload["学生回答"]["b"]["题目1"]["text"] == ["code\n42"]
    assert payload["学生回答"]["b"]["题目2"]["needs_manual_review"]


@pytest.mark.parametrize("backend", ["responses", "completions"])
def test_mixed_end_to_end_and_resume(tmp_path, backend):
    payload = mixed()
    first, second = payload["学生回答"]
    path = tmp_path / "grades.xls"
    template(path)
    (tmp_path / "answer.json").write_text(json.dumps(payload))
    config = parse_config(
        ["--api_key", "offline", "--llm_context_mode", "stateless", "--llm_backend", backend]
    )
    grader = HomeworkGrader(config, homework_dirs=[str(tmp_path)])
    grader.llm_client = Mock()
    grader.completions_client = Mock()
    create = (
        grader.llm_client.create_response
        if backend == "responses"
        else grader.completions_client.create_completion
    )
    create.return_value = SimpleNamespace(
        response_id="r",
        parsed_json={
            "grading_standard": "按题给分",
            "student_scores": {first: {"score": 8.5, "scoring_criteria": "思路\n正确\x00"}},
        },
    )
    grader.run()
    grader.run()
    create.assert_called_once()
    prompt = str(create.call_args.kwargs)
    assert "选择题" not in prompt and "9.5" in prompt and second not in prompt
    detail = json.loads((tmp_path / "original_student_score.json").read_text())
    assert detail[first]["score"] == 10.5
    assert detail[second]["score"] is None and detail[second]["needs_manual_review"]
    sheet = xlrd.open_workbook(str(path)).sheet_by_index(0)
    assert sheet.row_values(2)[2:4] == [66, "原批语"]
    assert sheet.row_values(3)[2:4] == [10.5, "思路 正确"]


def test_xls_fallback_mismatch_and_comments(tmp_path):
    path = tmp_path / "grades.xls"
    template(path)
    scores = {
        "同名": 99,
        "唯一": {"score": 88, "scoring_criteria": "=abc" * 200},
        "冲突": {"score": 90, "student_id": "00111"},
    }
    FileManager.save_grades(scores, str(tmp_path), write_grading_comments=False)
    sheet = xlrd.open_workbook(str(path)).sheet_by_index(0)
    assert sheet.col_values(2)[2:] == [66, 66, 88, 66]
    assert sheet.cell_value(4, 3) == "原批语"
    FileManager.save_grades(scores, str(tmp_path))
    comment = xlrd.open_workbook(str(path)).sheet_by_index(0).cell_value(4, 3)
    assert len(comment) == 500 and comment.startswith("'=")


def test_missing_objective_points_not_zero():
    data = mixed()
    first = next(iter(data["学生回答"]))
    data["学生回答"][first]["题目1"].pop("objective_score")
    plan = GradingPlan(data)
    assert not plan.answers
    assert plan.combine({})[first]["needs_manual_review"]


def test_student_response_consumed_without_refetch():
    response = SimpleNamespace(text=AsyncMock(return_value=CHOICE))
    page = Mock()
    page.goto = AsyncMock()
    page.close = AsyncMock()
    captured = AsyncMock()
    captured.__aenter__.return_value = SimpleNamespace(value=AsyncMock(return_value=response)())
    page.expect_response.return_value = captured
    context = SimpleNamespace(new_page=AsyncMock(return_value=page))
    answers = asyncio.run(HomeworkProcessor(context)._get_student_answers({"review_url": "mock"}))
    assert answers[0]["student_answer"]["objective_score"] == 2
    page.wait_for_timeout.assert_not_called()
    page.request.get.assert_not_called()


def test_legacy_pure_subjective_and_attachment_only():
    data = {
        "题目": {"q": {"题干": {"text": ["essay"]}}},
        "学生回答": {
            "A": {"q": {"text": ["text"]}},
            "B": {"q": {"has_attachment": True, "text": [], "images": []}},
        },
    }
    plan = GradingPlan(data)
    assert not plan.platform_scale and plan.maximum == 100 and list(plan.answers) == ["A"]
    details = plan.combine({"A": {"score": 91.5}})
    assert details["A"]["score"] == 91.5 and details["B"]["score"] is None
