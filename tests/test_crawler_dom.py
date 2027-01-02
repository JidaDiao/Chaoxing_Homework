"""Offline review-page fixtures and Playwright event order regressions."""

import asyncio
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from crawler.client import CrawlerClient
from crawler.processor import HomeworkProcessor
from grader.grading_plan import GradingPlan
from tests.test_homework import subjective, template
from web_panel.services.chaoxing_client import ChaoxingClient


def choice(kind, answer, correct, score):
    return f"""<div class="mark_item1"><span>({kind}, 3分)</span>
    <div class="hiddenTitle">选择题</div>
    <div class="mark_answer">
      <div class="mark_key clearfix">
        <span class="colorDeep marginRight40 fl"><i class="fontWeight">学生答案:</i> {answer}</span>
        <span class="colorGreen marginRight40 fl"><i class="fontWeight">正确答案:</i>{correct}</span>
      </div>
      <div class="mark_score"><div class="totalScore obj fl">得分{score}分</div>
        <div class="mark_judge fr"><span class="bntHoverTips">点击修改</span></div>
      </div>
    </div></div>"""


def test_mixed_paper_uses_platform_input_and_separates_answers():
    processor = HomeworkProcessor(None)
    single = choice(
        "单选题",
        "C",
        "C",
        '<input class="inputBranch" id="obj_score406165947" name="score141579811" '
        'readonly="readonly" type="text" value="2"/>',
    ).replace("3分", "2分")
    multi = choice("多选题", "AC", "ACD", '<input id="obj_score12" data-score="1.5"/>')
    multi = multi.replace('class="mark_item1"', 'class="mark_item1" data-question-id="preferred"')
    rows = processor._parse_student_answers(single + multi + subjective("说明"))
    assert [row["objective_score"] for row in rows] == [2, 1.5, None]
    assert [row["question_id"] for row in rows] == ["406165947", "preferred", "8"]
    assert [row["student_answer"]["text"] for row in rows] == [["C"], ["AC"], ["说明"]]
    assert [row["correct_answer"] for row in rows[:2]] == ["C", "ACD"]
    plan = GradingPlan(processor.format_results({"student": rows}))
    assert list(plan.answers["student"]) == ["题目3"]
    result = plan.combine({"student": {"score": 8.5}})["student"]
    assert result["objective_score"] == 3.5 and result["score"] == 12


def test_missing_score_ignores_edit_controls_and_keeps_manual_review():
    html = choice("单选题", "", "D", '<input id="obj_score123" value="">')
    html = html.replace("点击修改", "点击修改（满分3分）")
    processor = HomeworkProcessor(None)
    rows = processor._parse_student_answers(html + subjective("说明"))
    assert rows[0]["student_answer"]["text"] == []
    assert rows[0]["correct_answer"] == "D"
    assert rows[0]["objective_score"] is None
    plan = GradingPlan(processor.format_results({"student": rows}))
    assert plan.combine({})["student"]["needs_manual_review"]


def test_35_objective_inputs_keep_their_own_score_and_id():
    scores = [index % 4 for index in range(35)]
    html = "".join(
        choice("多选题", "AC", "ACD", f'<input id="obj_score{index}" value="{score}">')
        for index, score in enumerate(scores)
    )
    processor = HomeworkProcessor(None)
    rows = processor._parse_student_answers(html)
    assert [row["objective_score"] for row in rows] == scores
    assert [row["question_id"] for row in rows] == list(map(str, range(35)))
    plan = GradingPlan(processor.format_results({"student": rows}))
    assert plan.combine({})["student"]["score"] == sum(scores)


def test_answer_labels_without_span_classes():
    html = """<div class="mark_item1">(判断题, 1分)
    <div class="mark_key"><p>参考答案：错</p><p><i>我的答案:</i>对</p></div>得分：0</div>"""
    row = HomeworkProcessor(None)._parse_student_answers(html)[0]
    assert row["student_answer"]["text"] == ["对"] and row["correct_answer"] == "错"
    assert row["objective_score"] == 0


@pytest.mark.parametrize(
    "markup, expected",
    [
        ('<input name="score142" value="0">', 0),
        ('<input id="obj_score9" value="1.5">', 1.5),
        ('<div class="totalScore"><input value="2"></div>', 2),
        ('<div class="mark_score"><input value="" data-score="2.5"></div>', 2.5),
        ('<input id="score_1" value="1">', 1),
        ('<span class="mark_score">待评分</span>得分：2.5', 2.5),
        ('<span class="mark_score">得分<input value="">分</span>', None),
    ],
)
def test_choice_label_fallback_and_score_sources(markup, expected):
    html = f"""<div class="mark_item1">(多选题, 3分)<div class="mark_answer">
        <div class="mark_key"><span><i>我的答案：</i>BC</span><span>参考答案：AC</span></div>
        <div class="mark_judge">点击修改</div>{markup}</div></div>"""
    row = HomeworkProcessor(None)._parse_student_answers(html)[0]
    assert row["student_answer"]["text"] == ["BC"]
    assert row["correct_answer"] == "AC"
    assert row["objective_score"] == expected


class Events:
    def __init__(self):
        self.handlers = defaultdict(list)

    def on(self, event, handler):
        self.handlers[event].append(handler)

    def remove_listener(self, event, handler):
        self.handlers[event].remove(handler)

    def emit(self, event, value):
        for handler in self.handlers[event]:
            handler(value)


FIELDS = {
    "workid": "42",
    "clazzid": "11",
    "courseid": "7",
    "mooc": "0",
    "cpi": "9",
    "workScoreExportEnc": "a+b/c=&",
    "moocImportExportUrl": "https://export.example.invalid/api/",
}


def review_page(fields):
    page = Events()
    page.goto = AsyncMock()
    page.wait_for_load_state = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    page.close = AsyncMock()
    page.evaluate = AsyncMock(return_value={})
    page.locator = Mock(return_value=Mock(count=AsyncMock(return_value=0)))
    page.frames = [
        page,
        SimpleNamespace(
            evaluate=AsyncMock(side_effect=lambda script, *args: fields if args else False),
            locator=page.locator,
        ),
    ]
    page.context = Events()
    page.context.new_page = AsyncMock(return_value=page)
    return page


def download(page):
    processor = HomeworkProcessor(page.context, request_timeout=1)
    return asyncio.run(processor.download_import_template("https://course.example.invalid/review", "42"))


def test_template_from_frame_hidden_fields(monkeypatch):
    page = review_page(FIELDS)

    async def fetch(url, path):
        template(Path(path))
        return True

    fetch_file = AsyncMock(side_effect=fetch)
    monkeypatch.setattr(CrawlerClient, "download_file", fetch_file)
    result = download(page)
    fetch_file.assert_awaited_once()
    url = urlparse(fetch_file.await_args.args[0])
    assert url.netloc == "export.example.invalid" and url.path == "/api/export-workscore"
    assert parse_qs(url.query) == {
        "courseId": ["7"],
        "classId": ["11"],
        "workId": ["42"],
        "mooc": ["0"],
        "isTemplate": ["true"],
        "cpi": ["9"],
        "enc": ["a+b/c=&"],
        "addLog": ["true"],
    }
    assert result["status"] == "downloaded" and Path(result["path"]).stat().st_size > 0
    page.locator.assert_not_called()
    page.close.assert_awaited_once()


@pytest.mark.parametrize("body", [b"", b" <html>Login</html>", b'{"error":"denied"}', b"broken workbook"])
def test_template_rejects_bad_response_without_ui_retry(monkeypatch, body):
    page = review_page(FIELDS)

    async def fetch(url, path):
        Path(path).write_bytes(body)
        return True

    monkeypatch.setattr(CrawlerClient, "download_file", AsyncMock(side_effect=fetch))
    result = download(page)
    assert result["status"] == "failed" and result["path"] is None
    assert not list(Path("downloads/import_templates").iterdir())
    page.locator.assert_not_called()
    page.close.assert_awaited_once()


def test_failed_refresh_keeps_previous_template(monkeypatch):
    target = Path("downloads/import_templates/42.xls")
    target.parent.mkdir(parents=True)
    template(target)
    previous = target.read_bytes()
    page = review_page(FIELDS)
    monkeypatch.setattr(CrawlerClient, "download_file", AsyncMock(return_value=False))
    result = download(page)
    assert result["status"] == "failed" and result["path"] is None
    assert list(target.parent.iterdir()) == [target] and target.read_bytes() == previous


def test_click_fallback_rejects_error_page_and_cleans_up():
    page = review_page({**FIELDS, "workScoreExportEnc": ""})
    link = Mock(count=AsyncMock(return_value=1))
    item = SimpleNamespace(
        url="https://export.example.invalid/export-workscore",
        save_as=AsyncMock(side_effect=lambda path: Path(path).write_bytes(b"<html>Login</html>")),
    )
    link.first.click = AsyncMock(side_effect=lambda **kw: page.emit("download", item))
    page.locator.side_effect = lambda selector: (
        link if "下载模板" in selector else Mock(count=AsyncMock(return_value=0))
    )
    result = download(page)
    link.first.click.assert_awaited_once()
    assert result["status"] == "failed" and result["path"] is None
    assert not list(Path("downloads/import_templates").iterdir())
    assert not any(page.context.handlers.values())


@pytest.mark.parametrize("source", ["page", "popup", "response"])
def test_template_ui_fallback_captures_immediate_events(monkeypatch, source):
    page = review_page({})
    popup = Events()
    popup.close = AsyncMock()
    url = "https://export.example.invalid/export-workscore?isTemplate=true"
    item = SimpleNamespace(url=url, save_as=AsyncMock(side_effect=lambda path: template(Path(path))))

    async def evaluate(script, *args):
        if "typeof window.exportScoreTemplate" in script:
            return True
        if "window.exportScoreTemplate(true)" in script:
            if source == "page":
                page.emit("download", item)
            else:
                page.context.emit("page", popup)
                page.emit("popup", popup)
                if source == "popup":
                    popup.emit("download", item)
                else:
                    path = Path("response.xls")
                    template(path)
                    response = SimpleNamespace(
                        url=url,
                        status=200,
                        ok=True,
                        body=AsyncMock(return_value=path.read_bytes()),
                    )
                    page.context.emit("response", response)
        return {}

    page.evaluate.side_effect = evaluate
    monkeypatch.setattr(CrawlerClient, "download_file", AsyncMock(return_value=False))
    result = download(page)
    assert result["status"] == "downloaded" and result["url"] == url
    assert Path(result["path"]).is_file()
    assert not any(page.context.handlers.values())
    page.close.assert_awaited_once()
    if source != "page":
        popup.close.assert_awaited_once()


def test_homework_url_rechecked_immediately_after_click():
    page = Events()
    page.goto = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    page.query_selector = AsyncMock(return_value=None)
    page.get_by_role = Mock()
    client = CrawlerClient(page)
    url = "https://example.invalid/mooc2-ans/work/list?courseId=1"

    async def click(**kwargs):
        page.emit("response", SimpleNamespace(url=url))

    link = page.get_by_role.return_value
    link.click = AsyncMock(side_effect=click)
    assert asyncio.run(ChaoxingClient()._resolve_homework_list_url(client, "offline")) == url
    link.click.assert_awaited_once_with(timeout=5000)
    page.query_selector.assert_not_awaited()
    page.wait_for_timeout.assert_not_awaited()


def test_delayed_homework_response_during_iframe_wait():
    page = Events()
    page.goto = AsyncMock(side_effect=PlaywrightTimeoutError("slow navigation"))
    page.get_by_role = Mock(return_value=Mock(click=AsyncMock()))
    url = "https://example.invalid/mooc2-ans/work/list?courseId=1"

    async def query(selector):
        asyncio.get_running_loop().call_soon(page.emit, "response", SimpleNamespace(url=url))
        return Mock(get_attribute=AsyncMock(return_value="about:blank"))

    page.query_selector = AsyncMock(side_effect=query)
    assert asyncio.run(ChaoxingClient()._resolve_homework_list_url(CrawlerClient(page), "offline")) == url
    page.query_selector.assert_awaited_once()


def test_homework_click_timeout_uses_iframe():
    frame = Mock(get_attribute=AsyncMock(return_value="/mooc2-ans/work/list?id=22"))
    page = Mock(
        goto=AsyncMock(),
        wait_for_timeout=AsyncMock(),
        query_selector=AsyncMock(return_value=frame),
    )
    link = page.get_by_role.return_value
    link.click = AsyncMock(side_effect=PlaywrightTimeoutError("slow redirect"))
    url = asyncio.run(ChaoxingClient()._resolve_homework_list_url(CrawlerClient(page), "offline"))
    assert url == "https://mooc2-ans.chaoxing.com/mooc2-ans/work/list?id=22"
    link.click.assert_awaited_once_with(timeout=5000)


def test_reference_code_and_images_preserved():
    parser = HomeworkProcessor(None)
    rows = parser._parse_student_answers("""
        <div class="mark_item1"><dl id="stuanswer_8">answer</dl>
        <dl id="correctanswer_8">参考答案：<pre>first<br>second</pre><img src="ref"></dl></div>""")
    question = parser.format_results({"A": rows})["题目"]["题目1"]
    assert question["正确答案"] == "first\nsecond"
    assert question["correct_images"] == ["ref"]
    assert not rows[0]["student_answer"]["images"]
