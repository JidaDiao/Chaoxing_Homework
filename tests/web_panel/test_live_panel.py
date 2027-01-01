"""HTTP smoke test on an ephemeral loopback socket with the suite's isolated DB."""

import asyncio
import json
import os
import socket
from contextlib import closing
from pathlib import Path

import httpx
import uvicorn
from bs4 import BeautifulSoup

from web_panel import crud, models
from web_panel.database import SessionLocal, engine
from web_panel.main import app
from tests.conftest import sandbox


def test_loopback_http_smoke(monkeypatch):
    assert Path(engine.url.database).parent == sandbox

    async def exercise():
        config = uvicorn.Config(app, log_level="error", ws="none", proxy_headers=False)
        server = uvicorn.Server(config)
        with closing(socket.socket()) as sock:
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                for _ in range(500):
                    if server.started or task.done():
                        break
                    await asyncio.sleep(0.02)
                assert server.started
                if os.getenv("RUN_PANEL_BROWSER") == "1":
                    await _login_in_browser(url)
                async with httpx.AsyncClient(base_url=url, trust_env=False) as http:
                    assert (await http.get("/configs/")).status_code == 401
                    assert (await http.get("/tasks/offline/logs")).status_code == 401
                    index = await http.get("/")
                    assert index.status_code == 200
                    for node in BeautifulSoup(index.text, "html.parser").select(
                        "script[src], link[rel=stylesheet]"
                    ):
                        src = node.get("src") or node["href"]
                        if src.startswith("/static/"):
                            assert (await http.get(src)).status_code == 200
                    login = await http.post("/token", data={"username": "tester", "password": "offline-test"})
                    assert login.status_code == 200 and "HttpOnly" in login.headers["set-cookie"]
                    assert (await http.get("/auth/me")).json() == {
                        "username": "tester",
                        "auth_disabled": False,
                    }
                    assert (await http.get("/dashboard")).status_code == 200
                    assert (await http.get("/configs/")).status_code == 200
                    assert (await http.post("/auth/logout")).json() == {"ok": True}
                    assert (await http.get("/configs/")).status_code == 401
                    monkeypatch.setenv("DISABLE_AUTH", "true")
                    assert (await http.get("/auth/me")).json()["auth_disabled"] is True
                    for ip in ("127.0.0.1", "203.0.113.4"):
                        res = await http.get("/configs/", headers={"X-Forwarded-For": ip})
                        assert res.status_code == 401
            finally:
                server.should_exit = True
                await asyncio.wait_for(task, timeout=10)

    asyncio.run(exercise())


async def _login_in_browser(url):
    """Opt in with RUN_PANEL_BROWSER=1 on hosts with Chromium or Chrome."""
    from core.browser import BrowserManager

    async def local_only(route):
        if route.request.url.startswith(url + "/"):
            await route.continue_()
        else:
            await route.abort()

    async with BrowserManager(headless=True) as browser:
        async with browser.new_context() as context:
            await context.route("**/*", local_only)
            page = await context.new_page()
            page.set_default_timeout(10000)
            await page.goto(url)
            username = page.get_by_placeholder("请输入账号")
            password = page.get_by_placeholder("请输入密码")
            assert await username.input_value() == await password.input_value() == ""
            await username.fill("tester")
            await password.fill("offline-test")
            await page.get_by_role("button", name="立即登录").click()
            logout = page.get_by_role("button", name="退出登录")
            await logout.wait_for()
            assert any(c["name"] == "access_token" and c["httpOnly"] for c in await context.cookies())
            await page.reload()
            await _edit_review_in_browser(page)
            await logout.click()
            await username.wait_for()
            assert not any(c["name"] == "access_token" for c in await context.cookies())


async def _edit_review_in_browser(page):
    """Exercise the built panel against the real local API, including a stale per-answer flag."""
    payload = {
        "学生回答": {
            "仅附件": {"q": {"text": [], "attachments": [{"name": "答卷.pdf"}], "needs_manual_review": True}},
            "缺分": {"q": {"text": ["正文"]}},
        },
        "student_meta": {"仅附件": {"needs_manual_review": True}, "缺分": {"grading_review": True}},
    }
    with SessionLocal() as db:
        crud.upsert_course(db, "live", "离线课程")
        crud.upsert_class(db, "live", "live", "离线班级")
        crud.upsert_assignment(db, "live", "live", "离线作业", "graded", None, None)
        db.add(models.CrawlResult(assignment_id="live", job_id="fixture", payload_json=json.dumps(payload)))
        db.commit()

    for title in ("数据管理", "离线课程", "离线班级", "离线作业", "仅附件"):
        await page.get_by_text(title, exact=True).first.click()
    await page.get_by_text("含附件需人工核验 (2)", exact=True).wait_for()
    await page.get_by_text("附件列表 · 答卷.pdf", exact=True).wait_for()
    editor = page.locator("textarea")
    answers = json.loads(await editor.input_value())
    answers["q"]["text"] = ["补充正文"]
    await editor.fill(json.dumps(answers, ensure_ascii=False))
    await page.get_by_role("button", name="保存修改").click()
    await page.get_by_text("需人工核验 (1)", exact=True).wait_for()
    assert await page.get_by_text("含附件需人工核验").count() == 0
    assert not json.loads(await editor.input_value())["q"]["needs_manual_review"]
    await page.get_by_text("附件列表 · 答卷.pdf", exact=True).wait_for()
