from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections import Counter
from copy import deepcopy
from core.homework import align_question, attachment_info
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

from bs4 import BeautifulSoup
from playwright.async_api import BrowserContext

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

    async def download_import_template(self, grading_url: str, assignment_id: str) -> Dict[str, Optional[str]]:
        """Download batch import template for the given assignment."""
        query = parse_qs(urlparse(grading_url).query)

        def pick(key: str) -> Optional[str]:
            value = query.get(key)
            return value[0] if value else None

        course_id = pick("courseid") or pick("courseId")
        class_id = pick("clazzid") or pick("classId")
        work_id = pick("workId") or pick("workid") or pick("id") or assignment_id
        cpi = pick("cpi")
        enc = pick("enc")

        download_dir = Path("downloads") / "import_templates"
        download_dir.mkdir(parents=True, exist_ok=True)
        file_path = download_dir / f"{assignment_id}.xls"

        template_url: Optional[str] = None
        page = await self.context.new_page()
        client = CrawlerClient(page)
        ok = False
        try:
            if course_id and class_id and work_id and cpi and enc:
                params = {
                    "courseId": course_id,
                    "classId": class_id,
                    "workId": work_id,
                    "mooc": "1",
                    "isTemplate": "true",
                    "cpi": cpi,
                    "enc": enc,
                    "addLog": "true",
                }
                template_url = (
                    "https://mooc-import-export-ans.chaoxing.com/export-workscore?"
                    + urlencode(params)
                )
            else:
                await client.setup_response_capture(["export-workscore"])
                await client.setup_request_capture(["export-workscore"])
                await client.goto(grading_url)
                await page.wait_for_load_state("domcontentloaded")
                await page.wait_for_timeout(1500)
                try:
                    try:
                        has_import = await page.evaluate("() => typeof window.showImportDiv === 'function'")
                    except Exception:
                        has_import = False
                    if has_import:
                        await page.evaluate("() => window.showImportDiv()")
                        await page.wait_for_timeout(300)
                        try:
                            has_export = await page.evaluate(
                                "() => typeof window.exportScoreTemplate === 'function'"
                            )
                        except Exception:
                            has_export = False
                        if has_export:
                            download_future = page.wait_for_event("download", timeout=15000)
                            await page.evaluate("() => window.exportScoreTemplate(true)")
                            download = await download_future
                            template_url = download.url
                            await download.save_as(str(file_path))
                            return {
                                "status": "downloaded",
                                "url": template_url,
                                "path": str(file_path),
                            }
                        download_labels = ["下载模版", "下载模板", "下载最新评分", "Download the latest grade"]
                        download = None
                        for frame in page.frames:
                            for label in download_labels:
                                locator = frame.locator(f"a:has-text(\"{label}\")")
                                if await locator.count():
                                    download_future = page.wait_for_event("download", timeout=15000)
                                    await locator.first.click()
                                    download = await download_future
                                    break
                            if download:
                                break
                        if download:
                            template_url = download.url
                            await download.save_as(str(file_path))
                            return {
                                "status": "downloaded",
                                "url": template_url,
                                "path": str(file_path),
                            }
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

                    download_labels = ["下载模版", "下载模板", "下载最新评分", "Download the latest grade"]
                    download = None
                    for frame in page.frames:
                        for label in download_labels:
                            locator = frame.locator(f"a:has-text(\"{label}\")")
                            if await locator.count():
                                download_future = page.wait_for_event("download", timeout=15000)
                                await locator.first.click()
                                download = await download_future
                                break
                        if download:
                            break
                    if download:
                        template_url = download.url
                        await download.save_as(str(file_path))
                        return {
                            "status": "downloaded",
                            "url": template_url,
                            "path": str(file_path),
                        }
                except Exception as exc:
                    logging.warning("Template download via UI failed: %s", exc)
                await page.wait_for_timeout(1500)
                template_url = (
                    client.get_captured_url("export-workscore")
                    or client.get_captured_request_url("export-workscore")
                )

            if not template_url:
                return {"status": "skipped", "url": None, "path": None}

            ok = await client.download_file(template_url, str(file_path))
            status = "downloaded" if ok else "failed"
        finally:
            await page.close()

        return {"status": status, "url": template_url, "path": str(file_path) if ok else None}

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
        node = block.select_one(
            "[data-score], input[name='score' i], input[id^='score_'], .mark_score, .mark_num, "
            ".score, .marking_score, .scoreNum, .markingScore, .stuScore"
        )
        if node:
            value = node.get("data-score") or node.get("value") or node.get_text(strip=True)
            match = re.search(r"-?\d+(?:\.\d+)?", value)
        else:
            match = re.search(r"(?:得分|实得)\s*[:：]?\s*(\d+(?:\.\d+)?)", block.get_text(" ", strip=True))
        return float(match.group(match.lastindex or 0)) if match else None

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
            choice = block.select_one(".mark_key .mark_answer, .mark_answer") or block.select_one(".mark_key")
            objective = kind in {"单选题", "多选题", "判断题", "单项选择题", "多项选择题"} or (not dl and bool(choice))
            student_answer = self._extract_content((choice or dl) if objective else dl)
            qid = (block.get("data-question-id") or block.get("data-questionid") or block.get("questionid")
                   or block.get("data-qid") or (dl["id"].removeprefix("stuanswer_") if dl else None) or block.get("id"))
            if not qid:
                field = block.select_one("input[name='questionId' i], [data-question-id]")
                if field:
                    qid = field.get("value") or field.get("data-question-id")
            if objective:
                student_answer["objective_score"] = self._objective_score(block)
            answers.append({
                "question_id": qid, "question_type": kind, "max_score": maximum,
                "is_objective": objective, "objective_score": student_answer.get("objective_score"),
                "description": description, "student_answer": student_answer,
                "correct_answer": correct.get_text(strip=True).removeprefix("参考答案：") if correct else "此题无参考答案",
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
                question = {"题干": row["description"], "正确答案": row["correct_answer"]}
                for field in ("question_id", "question_type", "max_score", "is_objective"):
                    question[field] = row.get(field)
                key = align_question(questions, question, entries)
                entries[key] = row["student_answer"]
            answers[name] = entries
            info = attachment_info(entries)
            meta[name] = {**self.student_meta.get(name, {}), "has_attachment": info["has_attachment"],
                          "needs_manual_review": info["needs_manual_review"]}
        return {"题目": questions, "学生回答": answers, "student_meta": meta}
