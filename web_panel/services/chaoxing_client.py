from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup
from playwright.async_api import BrowserContext, Page
from playwright.async_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError

from core.browser import BrowserManager
from crawler.auth.password import PasswordLoginStrategy
from crawler.auth.qrcode import QRCodeLoginStrategy
from crawler.client import CrawlerClient
from utils.tools import convert_url

from .. import crud, schemas, database
from ..config_provider import config_provider

COURSE_LIST_URLS = [
    "https://mooc2-ans.chaoxing.com/visit/interaction",
    "https://mooc2-ans.chaoxing.com/visit/courses",
    "https://mooc2-ans.chaoxing.com/visit/courses/list",
    "https://mooc2-ans.chaoxing.com/mooc2-ans/visit/interaction",
]


@dataclass
class QrLoginSession:
    qr_id: str
    created_at: datetime
    browser: BrowserManager
    context: BrowserContext
    page: Page


class ChaoxingClient:
    def __init__(self) -> None:
        self._qr_session: Optional[QrLoginSession] = None
        self._qr_lock = asyncio.Lock()
        self._qr_strategy = QRCodeLoginStrategy()
        self._refresh_lock = asyncio.Lock()
        self._refresh_tasks: Dict[int, asyncio.Task] = {}
        self._refresh_states: Dict[int, Dict[str, object]] = {}

    async def login_with_password(
        self,
        db,
        user_id: int,
        username: str,
        password: str,
    ) -> schemas.SessionStatus:
        login_url = self._login_url()
        browser = self._create_browser()
        await browser.start()
        try:
            async with browser.new_context(with_cookies=False) as context:
                page = await context.new_page()
                strategy = PasswordLoginStrategy(username, password)
                success = await strategy.login(page, login_url)
                if not success:
                    return schemas.SessionStatus(status="expired", expires_at=None)
                cookies = await strategy.get_cookies(page)
        finally:
            await browser.stop()

        crud.upsert_chaoxing_session(
            db,
            user_id=user_id,
            login_method="password",
            cookies=cookies,
            status="active",
        )
        return schemas.SessionStatus(status="active", expires_at=None)

    async def start_qr_login(self) -> schemas.QRCodePayload:
        async with self._qr_lock:
            await self._close_qr_session()
            browser = self._create_browser()
            await browser.start()
            context = await browser._create_context()
            page = await context.new_page()
            image_bytes = await self._qr_strategy.prepare_qr(page, self._login_url())
            qr_id = str(uuid.uuid4())
            self._qr_session = QrLoginSession(
                qr_id=qr_id,
                created_at=datetime.utcnow(),
                browser=browser,
                context=context,
                page=page,
            )
            encoded = base64.b64encode(image_bytes).decode("utf-8")
            return schemas.QRCodePayload(qr_id=qr_id, image_base64=encoded)

    async def confirm_qr_login(self, db, user_id: int, qr_id: str) -> schemas.SessionStatus:
        async with self._qr_lock:
            if not self._qr_session or self._qr_session.qr_id != qr_id:
                return schemas.SessionStatus(status="expired", expires_at=None)
            if self._qr_is_expired():
                await self._close_qr_session()
                return schemas.SessionStatus(status="expired", expires_at=None)

            success = await self._qr_strategy.wait_for_login(self._qr_session.page, timeout_ms=1000)
            if not success:
                return schemas.SessionStatus(status="pending", expires_at=None)

            cookies = await self._qr_session.context.cookies()
            crud.upsert_chaoxing_session(
                db,
                user_id=user_id,
                login_method="qr",
                cookies=cookies,
                status="active",
            )
            await self._close_qr_session()
            return schemas.SessionStatus(status="active", expires_at=None)

    async def logout(self, db, user_id: int) -> None:
        async with self._qr_lock:
            await self._close_qr_session()
        crud.expire_chaoxing_session(db, user_id=user_id)

    async def list_courses(self, db, user_id: int, refresh: bool = False) -> List[schemas.Course]:
        session = crud.get_active_chaoxing_session(db, user_id=user_id)
        if not session:
            raise ValueError("学习通会话不存在或已失效")
        if not refresh:
            cached = crud.list_courses(db)
            latest = self._latest_timestamp(cached, "fetched_at")
            if self._is_timestamp_fresh(latest, session.updated_at):
                return [schemas.Course.model_validate(item) for item in cached]
        cookies = crud.session_cookies(session)
        courses = await self._fetch_courses_with_cookies(cookies)
        if not courses:
            courses = self._fallback_courses_from_config()
        stored = []
        for course_id, name, course_url in courses:
            stored.append(
                crud.upsert_course(db, course_id=course_id, name=name, course_url=course_url)
            )
        return [schemas.Course.model_validate(item) for item in stored]

    async def list_classes(
        self,
        db,
        user_id: int,
        course_id: str,
        refresh: bool = False,
    ) -> List[schemas.CourseClass]:
        session = crud.get_active_chaoxing_session(db, user_id=user_id)
        if not session:
            raise ValueError("学习通会话不存在或已失效")
        if not refresh:
            cached = crud.list_classes(db, course_id)
            latest = self._latest_timestamp(cached, "fetched_at")
            if self._is_timestamp_fresh(latest, session.updated_at):
                return [schemas.CourseClass.model_validate(item) for item in cached]
        course = crud.get_course(db, course_id)
        if not course or not course.course_url:
            raise ValueError("课程链接不存在，无法获取班级列表")
        cookies = crud.session_cookies(session)
        classes = await self._fetch_classes(course.course_url, cookies)
        stored = []
        for class_id, name in classes:
            stored.append(
                crud.upsert_class(db, class_id=class_id, course_id=course_id, name=name)
            )
        return [schemas.CourseClass.model_validate(item) for item in stored]

    async def list_assignments(
        self,
        db,
        user_id: int,
        class_id: str,
        refresh: bool = False,
    ) -> List[schemas.Assignment]:
        session = crud.get_active_chaoxing_session(db, user_id=user_id)
        if not session:
            raise ValueError("学习通会话不存在或已失效")
        if not refresh:
            cache_info = crud.get_assignment_cache(db, class_id)
            if cache_info and self._is_timestamp_fresh(cache_info.fetched_at, session.updated_at):
                cached = crud.list_assignments(db, class_id)
                cached = self._filter_cached_assignments_by_pending(cached)
                return [schemas.Assignment.model_validate(item) for item in cached]
        class_item = crud.get_class(db, class_id)
        if not class_item:
            raise ValueError("班级不存在")
        course = crud.get_course(db, class_item.course_id)
        if not course or not course.course_url:
            raise ValueError("课程链接不存在，无法获取作业列表")
        cookies = crud.session_cookies(session)
        assignments = await self._fetch_assignments(
            course.course_url,
            class_id,
            cookies,
        )
        stored = crud.refresh_assignments(db, class_id, assignments)
        stored = self._filter_cached_assignments_by_pending(stored)
        return [schemas.Assignment.model_validate(item) for item in stored]

    async def refresh_all(self, db, user_id: int) -> Dict[str, object]:
        session = crud.get_active_chaoxing_session(db, user_id=user_id)
        if not session:
            raise ValueError("学习通会话不存在或已失效")

        courses = await self.list_courses(db, user_id, refresh=True)
        course_count = len(courses)
        class_count = 0
        assignment_count = 0
        errors: List[str] = []

        cookies = crud.session_cookies(session)
        max_workers = self._resolve_max_workers()
        browser = self._create_browser(max_contexts=max_workers)
        browser.set_cookies(cookies)
        await browser.start()
        try:
            class_results = await self._fetch_classes_concurrent(courses, browser, max_workers)
            list_urls = {}
            class_records: List[Tuple[str, str, str]] = []
            for course_id, list_url, classes, error in class_results:
                list_urls[course_id] = list_url
                if error:
                    errors.append(f"课程 {course_id} 班级刷新失败: {error}")
                    continue
                for class_id, name in classes:
                    class_records.append((class_id, course_id, name))
                    crud.upsert_class(db, class_id=class_id, course_id=course_id, name=name)
            class_count = len(class_records)

            assignment_results = await self._fetch_assignments_concurrent(
                class_records, list_urls, browser, max_workers
            )
            for class_id, assignments, error in assignment_results:
                if error:
                    errors.append(f"班级 {class_id} 作业刷新失败: {error}")
                    continue
                try:
                    crud.refresh_assignments(db, class_id, assignments)
                except (ValueError, KeyError) as exc:
                    errors.append(f"班级 {class_id} 作业数据无效: {exc}")
                    continue
                assignment_count += len(self._filter_assignments_by_pending(assignments))
        finally:
            await browser.stop()

        status = "ok" if not errors else "partial"
        return {
            "status": status,
            "courses": course_count,
            "classes": class_count,
            "assignments": assignment_count,
            "errors": errors,
        }

    async def start_refresh(self, user_id: int) -> Dict[str, object]:
        async with self._refresh_lock:
            task = self._refresh_tasks.get(user_id)
            if task and not task.done():
                return self._refresh_states.get(user_id, self._build_refresh_state("running"))
            state = self._build_refresh_state("running", started_at=datetime.utcnow())
            self._refresh_states[user_id] = state
            self._refresh_tasks[user_id] = asyncio.create_task(self._run_refresh(user_id))
            return state

    def get_refresh_state(self, user_id: int) -> Dict[str, object]:
        return self._refresh_states.get(user_id, self._build_refresh_state("idle"))

    async def _run_refresh(self, user_id: int) -> None:
        db = database.SessionLocal()
        try:
            result = await self.refresh_all(db, user_id)
            self._refresh_states[user_id] = self._build_refresh_state(
                result.get("status", "ok"),
                courses=result.get("courses", 0),
                classes=result.get("classes", 0),
                assignments=result.get("assignments", 0),
                errors=result.get("errors", []),
                started_at=self._refresh_states.get(user_id, {}).get("started_at"),
                finished_at=datetime.utcnow(),
            )
        except Exception as exc:
            self._refresh_states[user_id] = self._build_refresh_state(
                "failed",
                errors=[str(exc)],
                started_at=self._refresh_states.get(user_id, {}).get("started_at"),
                finished_at=datetime.utcnow(),
            )
        finally:
            db.close()

    def _build_refresh_state(
        self,
        status: str,
        courses: int = 0,
        classes: int = 0,
        assignments: int = 0,
        errors: Optional[List[str]] = None,
        started_at: Optional[datetime] = None,
        finished_at: Optional[datetime] = None,
    ) -> Dict[str, object]:
        return {
            "status": status,
            "courses": courses,
            "classes": classes,
            "assignments": assignments,
            "errors": errors or [],
            "started_at": started_at,
            "finished_at": finished_at,
        }

    def _create_browser(self, max_contexts: Optional[int] = None) -> BrowserManager:
        headless = bool(config_provider.get("headless", True))
        max_contexts = max_contexts or self._resolve_max_workers()
        return BrowserManager(headless=headless, max_contexts=max_contexts)

    def _login_url(self) -> str:
        return str(config_provider.get("login_url", "https://passport2.chaoxing.com/"))

    def _qr_is_expired(self) -> bool:
        if not self._qr_session:
            return True
        timeout_ms = int(config_provider.get("login_wait_timeout", 300000) or 300000)
        timeout = timedelta(milliseconds=timeout_ms)
        return datetime.utcnow() - self._qr_session.created_at > timeout

    async def _close_qr_session(self) -> None:
        if not self._qr_session:
            return
        try:
            await self._qr_session.page.close()
        except Exception:
            pass
        try:
            await self._qr_session.context.close()
        except Exception:
            pass
        try:
            await self._qr_session.browser.stop()
        except Exception:
            pass
        self._qr_session = None

    async def _fetch_courses_with_cookies(
        self,
        cookies: List[Dict],
    ) -> List[Tuple[str, str, Optional[str]]]:
        browser = self._create_browser()
        await browser.start()
        browser.set_cookies(cookies)
        try:
            async with browser.new_context() as context:
                page = await context.new_page()
                client = CrawlerClient(page)
                for url in COURSE_LIST_URLS:
                    try:
                        await client.goto(url)
                        await page.wait_for_timeout(2000)
                        html = await page.content()
                        courses = self._parse_courses(html, url)
                        if courses:
                            return courses
                    except Exception:
                        continue
        finally:
            await browser.stop()
        return []

    async def _fetch_classes(
        self,
        course_url: str,
        cookies: List[Dict],
    ) -> List[Tuple[str, str]]:
        browser = self._create_browser()
        await browser.start()
        browser.set_cookies(cookies)
        try:
            async with browser.new_context() as context:
                page = await context.new_page()
                client = CrawlerClient(page)
                list_url = await self._resolve_homework_list_url(client, course_url)
                if not list_url:
                    return []
                html = await client.fetch_html(list_url)
                class_map = self._parse_class_id_map(html)
                return [(class_id, name) for name, class_id in class_map.items()]
        finally:
            await browser.stop()

    async def _fetch_assignments(
        self,
        course_url: str,
        class_id: str,
        cookies: List[Dict],
    ) -> List[Dict[str, Optional[str]]]:
        browser = self._create_browser()
        await browser.start()
        browser.set_cookies(cookies)
        try:
            async with browser.new_context() as context:
                page = await context.new_page()
                client = CrawlerClient(page)
                list_url = await self._resolve_homework_list_url(client, course_url)
                if not list_url:
                    return []
                class_url = self._construct_class_url(list_url, class_id)
                return await self._parse_assignment_pages(client, class_url)
        finally:
            await browser.stop()

    async def _resolve_homework_list_url(self, client: CrawlerClient, course_url: str) -> Optional[str]:
        pattern = "mooc2-ans/work/list"
        await client.setup_response_capture([pattern])
        try:
            await client.goto(course_url, wait_until="domcontentloaded", timeout=20000)
        except (PlaywrightTimeoutError, asyncio.TimeoutError):
            # A redirect may have loaded the tab even if navigation hasn't settled.
            logging.warning("Course navigation timed out; checking the homework tab")
        list_url = client.get_captured_url(pattern)
        if list_url:
            return list_url
        try:
            await client.page.get_by_role("link", name="作业").click(timeout=5000)
        except (PlaywrightError, asyncio.TimeoutError):
            logging.warning("Failed to click homework tab; attempting iframe fallback")

        # A response can arrive during the click, before the iframe has a usable src.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 5
        while True:
            list_url = client.get_captured_url(pattern)
            if list_url:
                return list_url
            try:
                iframe = await client.page.query_selector("iframe[name='frame_content-zy']")
                src = await iframe.get_attribute("src") if iframe else None
                if src and src.strip():
                    candidate = urljoin("https://mooc2-ans.chaoxing.com/", src.strip())
                    if urlparse(candidate).scheme in ("http", "https"):
                        return client.get_captured_url(pattern) or candidate
            except PlaywrightError:
                if client.page.is_closed():
                    raise
            if loop.time() >= deadline:
                return client.get_captured_url(pattern)
            await asyncio.sleep(0.1)

    async def _parse_assignment_pages(
        self,
        client: CrawlerClient,
        list_url: str,
    ) -> List[Dict[str, Optional[str]]]:
        assignments: List[Dict[str, Optional[str]]] = []
        page_num = 1
        while True:
            url = convert_url(list_url, page_num)
            html = await client.fetch_html(url)
            page_items = self._parse_assignment_list(html)
            if not page_items:
                break
            assignments.extend(page_items)
            page_num += 1
        return assignments

    def _parse_courses(self, html: str, base_url: str) -> List[Tuple[str, str, Optional[str]]]:
        soup = BeautifulSoup(html, "html.parser")
        def course_name(node):
            title = node.get("title") or " ".join(node.stripped_strings)
            return re.sub(r"[【\[（(]?(?:已结课|未开始|进行中|已结束|已开课)[】\]）)]?", "", title).strip()

        found: List[Tuple[str, str, Optional[str]]] = []
        for element in soup.select("[data-courseid], [data-course-id]"):
            course_id = element.get("data-courseid") or element.get("data-course-id")
            name = course_name(element)
            href = element.get("href")
            if course_id and name:
                found.append((course_id, name, urljoin(base_url, href) if href else None))

        for link in soup.find_all("a", href=True):
            href = urljoin(base_url, link["href"])
            query = parse_qs(urlparse(href).query)
            course_id = query.get("courseId") or query.get("courseid")
            if not course_id:
                continue
            name = course_name(link)
            if name:
                found.append((course_id[0], name, href))

        unique: Dict[str, Tuple[str, str, Optional[str]]] = {}
        for course_id, name, href in found:
            if course_id not in unique or (href and not unique[course_id][2]):
                unique[course_id] = (course_id, name, href)
        return list(unique.values())

    def _parse_class_id_map(self, html: str) -> Dict[str, str]:
        soup = BeautifulSoup(html, "html.parser")
        class_map: Dict[str, str] = {}
        for item in soup.select("li.classli"):
            name = item.get("title", "").strip()
            class_id = item.get("data", "")
            if name and class_id:
                class_map[name] = class_id
        return class_map

    def _construct_class_url(self, base_url: str, class_id: str) -> str:
        if "selectClassid=" in base_url:
            return re.sub(r"selectClassid=\d+", f"selectClassid={class_id}", base_url)
        separator = "&" if "?" in base_url else "?"
        return f"{base_url}{separator}selectClassid={class_id}"

    def _parse_assignment_list(self, html: str) -> List[Dict[str, Optional[str]]]:
        soup = BeautifulSoup(html, "html.parser")
        assignments: List[Dict[str, Optional[str]]] = []

        null_data = soup.find("div", class_="nullData")
        if null_data and "暂无数据" in null_data.text:
            return assignments

        for item in soup.find_all("li", id=lambda x: x and x.startswith("work")):
            parsed = self._parse_assignment_item(item)
            if parsed:
                assignments.append(parsed)
        return assignments

    def _parse_assignment_item(self, item) -> Optional[Dict[str, Optional[str]]]:
        class_div = item.find("div", class_="list_class")
        title_h2 = item.find("h2", class_="list_li_tit")
        review_a = item.find("a", class_="piyueBtn")
        if not class_div or not title_h2 or not review_a or "href" not in review_a.attrs:
            return None

        review_url = "https://mooc2-ans.chaoxing.com" + review_a["href"]
        assignment_id = self._extract_assignment_id(item.get("id"), review_url)
        title = title_h2.text.strip()
        pending_em = item.find("em", class_="fs28")
        try:
            pending_count = int(pending_em.text.strip()) if pending_em else 0
        except (TypeError, ValueError):
            pending_count = 0

        return {
            "id": assignment_id,
            "title": title,
            "status": "unknown",
            "due_at": None,
            "review_url": review_url,
            "pending_count": pending_count,
        }

    def _filter_assignments_by_pending(
        self, assignments: List[Dict[str, Optional[str]]]
    ) -> List[Dict[str, Optional[str]]]:
        min_ungraded = config_provider.get("min_ungraded_students", None)
        if min_ungraded is None:
            return assignments
        try:
            min_ungraded_value = int(min_ungraded)
        except (TypeError, ValueError):
            return assignments
        if min_ungraded_value < 0:
            return assignments
        filtered: List[Dict[str, Optional[str]]] = []
        for assignment in assignments:
            pending_raw = assignment.get("pending_count", 0)
            try:
                pending_value = int(pending_raw) if pending_raw is not None else 0
            except (TypeError, ValueError):
                pending_value = 0
            if pending_value > min_ungraded_value:
                filtered.append(assignment)
        return filtered

    def _filter_cached_assignments_by_pending(self, assignments: List[object]) -> List[object]:
        min_ungraded = config_provider.get("min_ungraded_students", None)
        if min_ungraded is None:
            return assignments
        try:
            min_ungraded_value = int(min_ungraded)
        except (TypeError, ValueError):
            return assignments
        if min_ungraded_value < 0:
            return assignments
        filtered: List[object] = []
        for assignment in assignments:
            pending_raw = getattr(assignment, "pending_count", None)
            try:
                pending_value = int(pending_raw) if pending_raw is not None else 0
            except (TypeError, ValueError):
                pending_value = 0
            if pending_value > min_ungraded_value:
                filtered.append(assignment)
        return filtered

    def _latest_timestamp(self, items: List[object], field_name: str) -> Optional[datetime]:
        latest = None
        for item in items:
            field_value = getattr(item, field_name, None)
            if not field_value:
                continue
            if latest is None or field_value > latest:
                latest = field_value
        return latest

    def _is_timestamp_fresh(self, cached_at: Optional[datetime], session_at: Optional[datetime]) -> bool:
        if not cached_at:
            return False
        if not session_at:
            return True
        return cached_at >= session_at

    def _extract_assignment_id(self, item_id: Optional[str], review_url: str) -> str:
        if item_id and item_id.startswith("work"):
            return item_id.replace("work", "")
        query = parse_qs(urlparse(review_url).query)
        for key in ("workId", "workid", "id"):
            value = query.get(key)
            if value:
                return value[0]
        return hashlib.sha1(review_url.encode("utf-8")).hexdigest()

    def _fallback_courses_from_config(self) -> List[Tuple[str, str, Optional[str]]]:
        course_urls = config_provider.get("course_urls", []) or []
        results: List[Tuple[str, str, Optional[str]]] = []
        for url in course_urls:
            course_id = hashlib.sha1(url.encode("utf-8")).hexdigest()
            results.append((course_id, url, url))
        return results
    def _resolve_max_workers(self) -> int:
        configured = int(config_provider.get("max_workers_prepare", 8) or 8)
        return max(1, configured)

    async def _fetch_classes_with_browser(
        self,
        browser: BrowserManager,
        course_url: str,
    ) -> Tuple[str, List[Tuple[str, str]]]:
        async with browser.new_context() as context:
            page = await context.new_page()
            client = CrawlerClient(page)
            list_url = await self._resolve_homework_list_url(client, course_url)
            if not list_url:
                raise ValueError("课程作业链接不存在")
            html = await client.fetch_html(list_url)
            class_map = self._parse_class_id_map(html)
            return list_url, [(class_id, name) for name, class_id in class_map.items()]

    async def _fetch_assignments_with_browser(
        self,
        browser: BrowserManager,
        list_url: str,
        class_id: str,
    ) -> List[Dict[str, Optional[str]]]:
        async with browser.new_context() as context:
            page = await context.new_page()
            client = CrawlerClient(page)
            class_url = self._construct_class_url(list_url, class_id)
            return await self._parse_assignment_pages(client, class_url)

    async def _fetch_classes_concurrent(
        self,
        courses: List[schemas.Course],
        browser: BrowserManager,
        max_workers: int,
    ) -> List[Tuple[str, Optional[str], List[Tuple[str, str]], Optional[str]]]:
        semaphore = asyncio.Semaphore(max_workers)

        async def run(course: schemas.Course):
            if not course.course_url:
                return (course.id, None, [], "课程链接不存在")
            async with semaphore:
                try:
                    list_url, data = await self._fetch_classes_with_browser(browser, course.course_url)
                    return (course.id, list_url, data, None)
                except Exception as exc:
                    return (course.id, None, [], str(exc))

        tasks = [asyncio.create_task(run(course)) for course in courses]
        return await asyncio.gather(*tasks)

    async def _fetch_assignments_concurrent(
        self,
        class_records: List[Tuple[str, str, str]],
        list_urls: Dict[str, Optional[str]],
        browser: BrowserManager,
        max_workers: int,
    ) -> List[Tuple[str, List[Dict[str, Optional[str]]], Optional[str]]]:
        semaphore = asyncio.Semaphore(max_workers)

        async def run(record: Tuple[str, str, str]):
            class_id, course_id, _name = record
            list_url = list_urls.get(course_id)
            if not list_url:
                return (class_id, [], "课程链接不存在")
            async with semaphore:
                try:
                    data = await self._fetch_assignments_with_browser(
                        browser, list_url, class_id
                    )
                    return (class_id, data, None)
                except Exception as exc:
                    return (class_id, [], str(exc))

        tasks = [asyncio.create_task(run(record)) for record in class_records]
        return await asyncio.gather(*tasks)


chaoxing_client = ChaoxingClient()
