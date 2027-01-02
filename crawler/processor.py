from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections import Counter
from contextlib import suppress
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

import xlrd
from bs4 import BeautifulSoup
from playwright.async_api import BrowserContext, Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from core.homework import align_question, attachment_info

from .client import CrawlerClient


class UploadUnconfirmed(RuntimeError):
    """Avoid resubmitting an import when the server may already have accepted it."""


class HomeworkProcessor:
    """Fetch and format homework answers for all students."""

    def __init__(
        self,
        context: BrowserContext,
        max_concurrent: int = 10,
        request_timeout: float = 10.0,
    ) -> None:
        self.context = context
        self.student_meta = {}
        self.max_concurrent = max_concurrent
        self.request_timeout = max(request_timeout, 1.0)
        self.student_timeout = max(self.request_timeout * 3, 20.0)

    async def get_all_students_data(
        self,
        grading_url: str,
        skip_students: Optional[set[str]] = None,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Fetch all students' answers for a homework grading URL."""
        students = await self._get_student_list(grading_url)
        if not students:
            return {}

        counts = Counter(row["name"] for row in students)
        self.student_meta = {}
        for row in students:
            name = row["name"]
            suffix = row.get("student_id") or hashlib.sha256(row["review_url"].encode()).hexdigest()[:10]
            key = name if counts[name] == 1 else f"{name} ({suffix})"
            index = 1
            while key in self.student_meta:
                index += 1
                key = f"{name} ({suffix}-{index})"
            self.student_meta[key] = {k: row.get(k) for k in ("name", "student_id", "review_status")}
            row["key"] = key

        if skip_students:
            original_count = len(students)
            students = [item for item in students if item["key"] not in skip_students]
            skipped = original_count - len(students)
            if skipped:
                logging.info("Skip %s existing students in DB", skipped)

        if not students:
            return {}

        logging.info("Student list fetched: %s", len(students))

        semaphore = asyncio.Semaphore(self.max_concurrent)

        async def fetch_with_limit(student: Dict[str, str]) -> Optional[List[Dict[str, Any]]]:
            async with semaphore:
                try:
                    return await asyncio.wait_for(
                        self._get_student_answers(student),
                        timeout=self.student_timeout,
                    )
                except asyncio.TimeoutError:
                    logging.warning("Student answer fetch timeout: %s", student.get("name"))
                    return None

        results = await asyncio.gather(
            *[fetch_with_limit(student) for student in students],
            return_exceptions=True,
        )

        student_data: Dict[str, List[Dict[str, Any]]] = {}
        for idx, result in enumerate(results):
            student_name = students[idx]["key"]
            if isinstance(result, Exception):
                logging.error("Failed to fetch student data for index %s: %s", idx + 1, result)
            elif result:
                student_data[student_name] = result
        logging.info("Student data collected: %s", len(student_data))
        return student_data

    @staticmethod
    async def _template_url(page, grading_url: str) -> Optional[str]:
        fields = ["courseid", "clazzid", "workid", "mooc", "cpi", "workScoreExportEnc", "moocImportExportUrl"]
        # Read one coherent set per frame, just as exportScoreTemplate does.
        for frame in page.frames:
            try:
                values = await frame.evaluate(
                    """ids => Object.fromEntries(ids.map(id =>
                        [id, document.getElementById(id)?.value?.trim()]))""",
                    fields,
                )
            except PlaywrightError:
                continue  # A frame may have detached during navigation.
            if not values or not all(values.get(key) for key in fields):
                continue
            base = urljoin(grading_url, values["moocImportExportUrl"]).rstrip("/")
            parsed = urlparse(base)
            if (
                parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.query or parsed.fragment
            ):
                raise ValueError("Invalid template export URL")
            params = {
                "courseId": values["courseid"], "classId": values["clazzid"],
                "workId": values["workid"], "mooc": values["mooc"], "isTemplate": "true",
                "cpi": values["cpi"], "enc": values["workScoreExportEnc"], "addLog": "true",
            }
            return f"{base}/export-workscore?{urlencode(params)}"
        return None

    @staticmethod
    async def _trigger_template_export(page) -> bool:
        async def click(selectors, hover=False):
            for frame in page.frames:
                for selector in selectors:
                    locator = frame.locator(selector)
                    if await locator.count():
                        if hover:
                            await locator.first.hover(timeout=5000)
                        await locator.first.click(timeout=5000)
                        return True
            return False

        for frame in page.frames:
            if await frame.evaluate("() => typeof window.exportScoreTemplate === 'function'"):
                await frame.evaluate("() => window.exportScoreTemplate(true)")
                return True
        if await page.evaluate("() => typeof window.showImportDiv === 'function'"):
            await page.evaluate("() => window.showImportDiv()")
        else:
            await click(["a.piyue_more", "text=更多", "text=More"], hover=True)
            await click(['a:has-text("导入成绩")', 'a:has-text("导入评分")', 'a:has-text("Import the score")'])
        return await click([
            'a:has-text("下载模版")', 'a:has-text("下载模板")',
            'a:has-text("下载最新评分")', 'a:has-text("Download the latest grade")',
        ])

    async def _download_template_ui(self, page, client, path: Path) -> Optional[str]:
        # Register before the click. Chromium can start a download on the opener,
        # in the popup, or send the export response before the popup is ready.
        loop = asyncio.get_running_loop()
        download = loop.create_future()
        response = loop.create_future()
        popups = []
        request_url = None

        def on_download(item):
            if not download.done():
                download.set_result(item)

        def on_popup(popup):
            popups.append(popup)
            popup.on("download", on_download)

        def is_template(url):
            parsed = urlparse(url)
            return (
                parsed.scheme in ("http", "https")
                and parsed.path.endswith("/export-workscore")
                and parse_qs(parsed.query).get("isTemplate", ["true"])[0] == "true"
            )

        def on_request(request):
            nonlocal request_url
            if is_template(request.url):
                request_url = request.url

        def on_response(item):
            if not response.done() and is_template(item.url) and not 300 <= item.status < 400:
                response.set_result(item)

        page.on("download", on_download)
        page.on("popup", on_popup)
        self.context.on("request", on_request)
        self.context.on("response", on_response)
        try:
            if not await self._trigger_template_export(page):
                return None
            await asyncio.wait([download, response], timeout=self.request_timeout, return_when=asyncio.FIRST_COMPLETED)
            if response.done() and not download.done():
                item = response.result()
                if not item.ok:
                    raise ValueError("Template export failed")
                try:
                    path.write_bytes(await asyncio.wait_for(item.body(), timeout=self.request_timeout))
                    return item.url
                except (PlaywrightError, asyncio.TimeoutError):
                    # Attachment responses may not expose a body to Playwright.
                    request_url = item.url
                    await asyncio.wait([download], timeout=1)
            if download.done():
                item = download.result()
                await item.save_as(str(path))
                return item.url
            if request_url and await client.download_file(request_url, str(path)):
                return request_url
            raise ValueError("No usable template download")
        finally:
            self.context.remove_listener("request", on_request)
            self.context.remove_listener("response", on_response)
            page.remove_listener("popup", on_popup)
            page.remove_listener("download", on_download)
            for popup in popups:
                popup.remove_listener("download", on_download)
                with suppress(PlaywrightError):
                    await popup.close()

    async def download_import_template(self, grading_url: str, assignment_id: str) -> Dict[str, Optional[str]]:
        """Publish only a readable XLS, never an error page or a partial download."""
        page = await self.context.new_page()
        client = CrawlerClient(page)
        url = None
        try:
            await client.goto(grading_url)
            # Give child frames time to load, without waiting for stalled assets indefinitely.
            with suppress(PlaywrightTimeoutError):
                await page.wait_for_load_state("load", timeout=5000)
            url = await self._template_url(page, grading_url)
            directory = Path("downloads") / "import_templates"
            directory.mkdir(parents=True, exist_ok=True)
            target = directory / f"{assignment_id}.xls"
            if target.parent != directory:
                raise ValueError("Invalid assignment ID")
            with TemporaryDirectory(dir=directory) as staging:
                path = Path(staging) / "template.xls"
                if url:
                    if not await client.download_file(url, str(path)):
                        return {"status": "failed", "url": url, "path": None}
                else:
                    url = await self._download_template_ui(page, client, path)
                    if not url:
                        return {"status": "skipped", "url": None, "path": None}
                with xlrd.open_workbook(str(path), on_demand=True) as workbook:
                    if not workbook.nsheets or not workbook.sheet_by_index(0).nrows:
                        raise ValueError("Empty template")
                path.replace(target)
            return {"status": "downloaded", "url": url, "path": str(target)}
        except Exception as exc:
            logging.warning("Template download failed (%s)", type(exc).__name__)
            return {"status": "failed", "url": url, "path": None}
        finally:
            with suppress(PlaywrightError):
                await page.close()

    async def upload_import_template(
        self,
        grading_url: str,
        assignment_id: str,
        template_path: Path,
    ) -> Dict[str, Optional[str]]:
        """Upload batch import template for the given assignment."""
        page = await self.context.new_page()
        client = CrawlerClient(page)
        status = "failed"
        message: Optional[str] = None
        submitted = False
        try:
            await client.goto(grading_url)
            await page.wait_for_load_state("domcontentloaded")
            await page.wait_for_timeout(1200)
            try:
                has_import = await page.evaluate("() => typeof window.showImportDiv === 'function'")
            except Exception:
                has_import = False
            if has_import:
                await page.evaluate("() => window.showImportDiv()")
                await page.wait_for_timeout(300)
            else:
                more_selectors = [
                    "a.piyue_more",
                    "a:has-text(\"更多\")",
                    "a:has-text(\"More\")",
                    "text=更多",
                    "text=More",
                ]
                clicked_more = False
                for frame in page.frames:
                    for selector in more_selectors:
                        locator = frame.locator(selector)
                        if await locator.count():
                            await locator.first.hover()
                            await page.wait_for_timeout(200)
                            await locator.first.click()
                            clicked_more = True
                            break
                    if clicked_more:
                        break
                if clicked_more:
                    await page.wait_for_timeout(300)
                import_selectors = [
                    "a:has-text(\"导入成绩\")",
                    "a:has-text(\"导入评分\")",
                    "a:has-text(\"Import the score\")",
                ]
                clicked_import = False
                for frame in page.frames:
                    for selector in import_selectors:
                        locator = frame.locator(selector)
                        if await locator.count():
                            await locator.first.click()
                            clicked_import = True
                            break
                    if clicked_import:
                        break
                if clicked_import:
                    await page.wait_for_timeout(300)

            dialog_scope = None
            dialog_labels = ["下载模版", "下载模板", "下载最新评分", "Download the latest grade"]
            for frame in page.frames:
                for label in dialog_labels:
                    anchor = frame.locator(f"a:has-text(\"{label}\")")
                    if await anchor.count():
                        ancestors = anchor.first.locator(
                            "xpath=ancestor::*[self::div or self::form or self::section]"
                        )
                        for index in range(await ancestors.count()):
                            candidate = ancestors.nth(index)
                            if await candidate.locator("input[type='file']").count():
                                dialog_scope = candidate
                                break
                    if dialog_scope:
                        break
                if dialog_scope:
                    break

            file_input = None
            requires_click = True
            for frame in page.frames:
                locator = frame.locator("#excelFile")
                if await locator.count():
                    file_input = locator.first
                    requires_click = False
                    break
            if dialog_scope:
                locator = dialog_scope.locator("input[type='file']")
                if await locator.count():
                    file_input = locator.first
            if not file_input:
                for frame in page.frames:
                    locator = frame.locator("input[type='file']")
                    if await locator.count():
                        file_input = locator.first
                        break
            if not file_input:
                return {"status": "failed", "message": "未找到上传入口"}

            # Register before set_input_files; some templates submit on change.
            posted = asyncio.get_running_loop().create_future()

            def track_submission(request):
                nonlocal submitted
                if "importScore" in request.url and request.method == "POST":
                    submitted = True

            def capture(response):
                if not posted.done() and "importScore" in response.url and response.request.method == "POST":
                    posted.set_result(response)

            page.on("request", track_submission)
            page.on("response", capture)

            async def wait_upload_response():
                try:
                    return await asyncio.wait_for(posted, timeout=15)
                except asyncio.TimeoutError:
                    return None

            async def parse_upload_response(resp):
                if not resp:
                    return None
                if not resp.ok:
                    return {"status": "failed", "message": f"上传失败: HTTP {resp.status}"}
                try:
                    payload = await resp.json()
                except ValueError:
                    return None
                if isinstance(payload, dict):
                    failed = payload.get("status") in (0, "0", False) or payload.get("success") is False
                    if failed:
                        message_text = payload.get("msg") or payload.get("message") or "上传失败"
                        return {"status": "failed", "message": message_text}
                return {"status": "uploaded", "message": None}

            await file_input.set_input_files(str(template_path))

            if requires_click and not submitted:
                upload_selectors = [
                    "button:has-text(\"上传\")",
                    "button:has-text(\"导入\")",
                    "button:has-text(\"开始上传\")",
                    "input[type=\"button\"][value*=\"上传\"]",
                    "input[type=\"button\"][value*=\"导入\"]",
                    "a:has-text(\"上传\")",
                    "a:has-text(\"导入\")",
                ]
                clicked = False
                if dialog_scope:
                    for selector in upload_selectors:
                        locator = dialog_scope.locator(selector)
                        if await locator.count():
                            await locator.first.click()
                            clicked = True
                            break
                if not clicked:
                    for frame in page.frames:
                        for selector in upload_selectors:
                            locator = frame.locator(selector)
                            if await locator.count():
                                await locator.first.click()
                                clicked = True
                                break
                        if clicked:
                            break
                if not clicked and not submitted:
                    return {"status": "failed", "message": "未找到上传按钮"}

            response = await wait_upload_response()
            parsed = await parse_upload_response(response)
            if parsed:
                return parsed

            await page.wait_for_timeout(2000)
            success_labels = ["导入成功", "上传成功", "操作成功", "成功"]
            for frame in page.frames:
                for label in success_labels:
                    locator = frame.locator(f"text={label}")
                    if await locator.count():
                        status = "uploaded"
                        return {"status": status, "message": None}

            failure_labels = ["导入失败", "上传失败", "失败", "错误"]
            for frame in page.frames:
                for label in failure_labels:
                    locator = frame.locator(f"text={label}")
                    if await locator.count():
                        message = label
                        return {"status": "failed", "message": message}

            raise UploadUnconfirmed("未能确认导入结果，请核对平台记录")
        except UploadUnconfirmed:
            raise
        except Exception as exc:
            if submitted:
                raise UploadUnconfirmed("导入请求已发出，未能确认结果，请核对平台记录") from exc
            raise
        finally:
            try:
                await page.close()
            except Exception:
                logging.warning("Upload page already closed")

    async def _get_student_list(self, grading_url: str) -> List[Dict[str, str]]:
        students: List[Dict[str, str]] = []
        page = await self.context.new_page()
        client = CrawlerClient(page)
        try:
            await client.setup_response_capture(["mooc2-ans/work/mark-list"])
            await client.goto(grading_url)
            await page.wait_for_timeout(2000)

            mark_list_url = client.get_captured_url("mooc2-ans/work/mark-list")
            if not mark_list_url:
                logging.error("Failed to capture student list URL")
                return students

            page_num = 1
            paginated_url = mark_list_url.replace("pages=1", "pages={}")
            while True:
                url = paginated_url.format(page_num)
                html = await client.fetch_html(
                    url,
                    timeout_ms=int(self.request_timeout * 1000),
                )
                page_students = self._parse_student_list(html)
                if not page_students:
                    break
                students.extend(page_students)
                page_num += 1
        finally:
            await page.close()
        return students

    def _parse_student_list(self, html: str) -> List[Dict[str, str]]:
        students: List[Dict[str, str]] = []
        soup = BeautifulSoup(html, "html.parser")

        null_data = soup.find("div", class_="nullData")
        if null_data and "暂无数据" in null_data.text:
            return students

        for ul in soup.find_all("ul", class_="dataBody_td"):
            name_div = ul.find("div", class_="py_name")
            if not name_div:
                continue
            name = name_div.text.strip()
            review_a = ul.select_one("a.cz_py[data]") or next(
                (a for a in ul.select("a[data]") if a.get_text(strip=True) in {"批阅", "查看"}), None
            )
            if not review_a or "data" not in review_a.attrs:
                continue
            cells = [cell.get_text(strip=True) for cell in ul.select("li") if not cell.select_one(".py_name")]
            student_id = ul.get("data-student-id") or ul.get("data-studentid") or next(
                (cell for cell in cells if re.fullmatch(r"\d{4,}", cell)), None
            )
            review_url = urljoin("https://mooc2-ans.chaoxing.com/", review_a["data"])
            students.append({"name": name, "student_id": student_id,
                             "review_status": review_a.get_text(strip=True), "review_url": review_url})
        return students

    async def _get_student_answers(self, student: Dict[str, str]) -> Optional[List[Dict[str, Any]]]:
        page = await self.context.new_page()
        try:
            async with page.expect_response(
                lambda response: "review-work" in response.url and response.ok,
                timeout=int(self.request_timeout * 1000),
            ) as captured:
                await page.goto(student["review_url"], wait_until="domcontentloaded")
            response = await captured.value
            return self._parse_student_answers(await response.text())
        finally:
            await page.close()

    @staticmethod
    def _objective_score(block):
        # A selector list returns document order, so search inputs before their containers.
        for node in block.select(
            ".totalScore input, .mark_score input, input[id^='obj_score'], "
            "input[name^='score' i], input[id^='score_']"
        ):
            if node.find_parent(class_="mark_judge"):
                continue
            for value in (node.get("value"), node.get("data-score")):
                if value and re.fullmatch(r"-?\d+(?:\.\d+)?", value.strip()):
                    return float(value)
        # The edit controls can mention the maximum even when the earned score is blank.
        if block.select_one(".mark_judge"):
            block = deepcopy(block)
            for node in block.select(".mark_judge"):
                node.decompose()
        for node in block.select(
            "[data-score], .mark_score, .mark_num, .score, .marking_score, .scoreNum, .markingScore, .stuScore"
        ):
            value = node.get("data-score") or node.get("value") or node.get_text(" ", strip=True)
            match = re.match(r"\s*(-?\d+(?:\.\d+)?)", value)
            if match:
                return float(match[1])
        match = re.search(r"(?:得分|实得)\s*[:：]?\s*(-?\d+(?:\.\d+)?)", block.get_text(" ", strip=True))
        return float(match[1]) if match else None

    def _choice_answers(self, key):
        key = deepcopy(key)
        for node in key.select(".mark_score, .mark_judge, .totalScore"):
            node.decompose()
        reference = key.select_one("span.colorGreen, .mark_right, .rightAnswer, dl[id^='correctanswer_']")
        if reference:
            reference.extract()
        student = key.select_one("span.colorDeep")
        # Older layouts use labelled text containers without color classes.
        for node in reversed(key.select("span, p, div, li")):
            text = node.get_text(strip=True)
            if not reference and re.match(r"^(?:正确答案|参考答案)[:：]", text):
                reference = node.extract()
            elif not student and re.match(r"^(?:学生答案|我的答案)[:：]", text):
                student = node
        return self._extract_content(student or key), reference

    def _parse_student_answers(self, html: str) -> List[Dict[str, Any]]:
        answers = []
        for block in BeautifulSoup(html, "html.parser").select("div.mark_item1"):
            description = self._extract_content(block.select_one(".hiddenTitle, .mark_name"))
            # Answer examples may quote a different question type and point value.
            header = deepcopy(block)
            for node in header.select(
                'dl[id^="stuanswer_"], dl[id^="correctanswer_"], .mark_key, .mark_answer, .mark_right, .rightAnswer'
            ):
                node.decompose()
            title = header.get_text(" ", strip=True)
            match = re.search(r"[(（]\s*([^()（）,，]{1,16})\s*[,，]\s*(\d+(?:\.\d+)?)\s*分\s*[)）]", title)
            kind = match[1].strip() if match else None
            maximum = float(match[2]) if match else None
            dl = block.select_one('dl[id^="stuanswer_"]')
            correct = block.select_one('dl[id^="correctanswer_"], .mark_right, .rightAnswer')
            choice = block.select_one(".mark_key") or block.select_one(".mark_answer")
            objective = kind in {"单选题", "多选题", "判断题", "单项选择题", "多项选择题"} or (not dl and bool(choice))
            if objective and choice:
                student_answer, reference = self._choice_answers(choice)
                correct = reference or correct
            else:
                student_answer = self._extract_content(dl)
            qid = (block.get("data-question-id") or block.get("data-questionid") or block.get("questionid")
                   or block.get("data-qid") or (dl["id"].removeprefix("stuanswer_") if dl else None) or block.get("id"))
            if not qid:
                field = block.select_one("input[name='questionId' i], [data-question-id]")
                if field:
                    qid = field.get("value") or field.get("data-question-id")
            if objective:
                student_answer["objective_score"] = self._objective_score(block)
                if not qid:
                    score_input = block.select_one("input[id^='obj_score']")
                    if score_input:
                        qid = score_input["id"].removeprefix("obj_score") or None
            answers.append({
                "question_id": qid, "question_type": kind, "max_score": maximum,
                "is_objective": objective, "objective_score": student_answer.get("objective_score"),
                "description": description, "student_answer": student_answer,
                "correct_answer": re.sub(r"^(?:正确答案|参考答案)\s*[:：]\s*", "", correct.get_text("\n", strip=True))
                if correct else "此题无参考答案",
                "correct_images": self._extract_content(correct)["images"],
            })
        return answers

    def _extract_content(self, element: Any) -> Dict[str, Any]:
        content = {"text": [], "images": [], "attachments": [], "has_attachment": False,
                   "needs_manual_review": False}
        if not element:
            return content
        # Remove file links before extracting text so filenames don't count as answers.
        root = BeautifulSoup(str(element), "html.parser")
        for node in root.select("iframe.attach-iframe, a"):
            url = node.get("src") or node.get("href") or node.get("data-src") or ""
            if node.name == "a" and not (
                node.has_attr("download") or node.has_attr("data-objectid")
                or re.search(r"attach|download|附件|\.(?:docx?|xlsx?|pdf|pptx?|zip|rar|7z|txt|py)(?:[?#]|$)",
                             f"{' '.join(node.get('class', []))} {node.get_text(strip=True)} {url}".strip(), re.I)
            ):
                continue
            name = (node.get("data-name") or node.get("title") or node.get("name") or node.get_text(strip=True)
                    or parse_qs(urlparse(url).query).get("name", ["附件"])[0])
            content["attachments"].append({"name": name, "url": url, "type": node.name})
            node.decompose()
        text = root.get_text("\n", strip=True)
        text = re.sub(r"^(?:我的答案|学生答案|答案|附件)\s*[:：]\s*", "", text).strip()
        content["text"] = [text] if text else []
        content["images"] = [img["src"] for img in root.select("img[src]") if img["src"]]
        content["has_attachment"] = bool(content["attachments"])
        content["needs_manual_review"] = content["has_attachment"] and not text and not content["images"]
        return content

    def format_results(self, student_data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        questions, answers, meta = {}, {}, {}
        for name, rows in student_data.items():
            entries = {}
            for row in rows:
                question = {"题干": row["description"], "正确答案": row["correct_answer"],
                            "correct_images": row.get("correct_images", [])}
                for field in ("question_id", "question_type", "max_score", "is_objective"):
                    question[field] = row.get(field)
                key = align_question(questions, question, entries)
                entries[key] = row["student_answer"]
            answers[name] = entries
            info = attachment_info(entries)
            meta[name] = {**self.student_meta.get(name, {}), "has_attachment": info["has_attachment"],
                          "needs_manual_review": info["needs_manual_review"]}
        return {"题目": questions, "学生回答": answers, "student_meta": meta}
