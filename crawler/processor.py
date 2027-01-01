from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urlparse

from bs4 import BeautifulSoup
from playwright.async_api import BrowserContext

from .client import CrawlerClient


class HomeworkProcessor:
    """Fetch and format homework answers for all students."""

    def __init__(
        self,
        context: BrowserContext,
        max_concurrent: int = 10,
        request_timeout: float = 10.0,
    ) -> None:
        self.context = context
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

        if skip_students:
            original_count = len(students)
            students = [item for item in students if item.get("name") not in skip_students]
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
            student_name = students[idx]["name"]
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

            async def wait_upload_response():
                try:
                    return await page.wait_for_response(
                        lambda resp: "importScore" in resp.url and resp.request.method == "POST",
                        timeout=15000,
                    )
                except Exception:
                    return None

            async def parse_upload_response(resp):
                if not resp:
                    return None
                if not resp.ok:
                    return {"status": "failed", "message": f"上传失败: HTTP {resp.status}"}
                try:
                    payload = await resp.json()
                except Exception:
                    return {"status": "uploaded", "message": None}
                if isinstance(payload, dict):
                    failed = payload.get("status") in (0, "0", False) or payload.get("success") is False
                    if failed:
                        message_text = payload.get("msg") or payload.get("message") or "上传失败"
                        return {"status": "failed", "message": message_text}
                return {"status": "uploaded", "message": None}

            await file_input.set_input_files(str(template_path))

            response = None
            if not requires_click:
                response = await wait_upload_response()

            if requires_click:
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
                if not clicked:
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

            status = "uploaded"
            return {"status": status, "message": None}
        finally:
            await page.close()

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
            review_a = ul.find("a", class_="cz_py")
            if not review_a or "data" not in review_a.attrs:
                continue
            review_url = "https://mooc2-ans.chaoxing.com" + review_a["data"].replace("&amp;", "&")
            students.append({"name": name, "review_url": review_url})
        return students

    async def _get_student_answers(self, student: Dict[str, str]) -> Optional[List[Dict[str, Any]]]:
        review_url = student["review_url"]
        page = await self.context.new_page()
        client = CrawlerClient(page)
        try:
            await client.setup_response_capture(["review-work"])
            await client.goto(review_url)
            await page.wait_for_timeout(2000)

            content_url = client.get_captured_url("review-work")
            if not content_url:
                logging.warning("Failed to capture review content URL")
                return None

            html = await client.fetch_html(
                content_url,
                timeout_ms=int(self.request_timeout * 1000),
            )
            return self._parse_student_answers(html)
        finally:
            await page.close()

    def _parse_student_answers(self, html: str) -> List[Dict[str, Any]]:
        answers: List[Dict[str, Any]] = []
        soup = BeautifulSoup(html, "html.parser")
        for block in soup.find_all("div", class_="mark_item1"):
            desc_div = block.find("div", class_="hiddenTitle")
            description = self._extract_content(desc_div)

            answer_dl = block.find(
                "dl",
                class_="mark_fill",
                id=lambda x: x and x.startswith("stuanswer_"),
            )
            student_answer = self._extract_content(answer_dl)

            correct_dl = block.find(
                "dl",
                class_="mark_fill",
                id=lambda x: x and x.startswith("correctanswer_"),
            )
            correct_answer = (
                correct_dl.text.strip().replace("参考答案：", "", 1) if correct_dl else "此题无参考答案"
            )
            answers.append(
                {
                    "description": description,
                    "student_answer": student_answer,
                    "correct_answer": correct_answer,
                }
            )
        return answers

    def _extract_content(self, element: Any) -> Dict[str, List[str]]:
        if not element:
            return {"text": [], "images": []}

        text_contents: List[str] = []
        for p in element.find_all("p"):
            html_content = str(p).replace("<br>", "\n").replace("<br/>", "\n")
            text = BeautifulSoup(html_content, "html.parser").get_text().strip()
            if text:
                text_contents.append(text)

        combined_text = ["\n".join(text_contents)] if text_contents else []
        images = [img["src"] for img in element.find_all("img") if "src" in img.attrs]
        return {"text": combined_text, "images": images}

    def format_results(self, student_data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        """Format student answers into the grader-compatible schema."""
        result: Dict[str, Any] = {"题目": {}, "学生回答": {}}
        if not student_data:
            return result

        student_names = list(student_data.keys())
        if not student_names:
            return result

        for student_name in student_names:
            result["学生回答"][student_name] = {}

        first_student = student_names[0]
        questions = student_data[first_student]

        for index, question in enumerate(questions, 1):
            key = f"题目{index}"
            result["题目"][key] = {
                "题干": question["description"],
                "正确答案": question["correct_answer"],
            }
            for student_name in student_names:
                answers = student_data.get(student_name, [])
                if index - 1 < len(answers):
                    result["学生回答"][student_name][key] = answers[index - 1]["student_answer"]
        return result
