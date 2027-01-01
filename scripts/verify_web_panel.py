import asyncio
import os
import pathlib
import subprocess
import sys
from playwright.async_api import async_playwright

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    # 允许从 scripts/ 直接执行时保持顶层包导入路径可用
    sys.path.insert(0, str(PROJECT_ROOT))


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.lower() in {"1", "true", "yes", "y", "on"}


async def verify():
    # 1. Start Uvicorn Server
    port = int(os.getenv("WEB_PANEL_PORT", "8003"))
    admin_user = os.getenv("ADMIN_USER", "admin")
    admin_password = os.getenv("ADMIN_PASSWORD", "admin")

    print(f"Starting Uvicorn server on port {port}...")
    env = os.environ.copy()
    env["ADMIN_USER"] = admin_user
    env["ADMIN_PASSWORD"] = admin_password

    server_process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "web_panel.main:app", "--port", str(port)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )

    # Wait for server to start
    await asyncio.sleep(5)

    base_url = os.getenv("WEB_PANEL_BASE_URL", f"http://127.0.0.1:{port}")

    try:
        async with async_playwright() as p:
            print("Launching browser...")
            browser = await p.chromium.launch(headless=_env_bool("HEADLESS", True))
            page = await browser.new_page()

            # Subscribe to all console logs
            page.on("console", lambda msg: print(f"Browser Console [{msg.type}]: {msg.text}"))
            page.on("pageerror", lambda exc: print(f"Browser Uncaught Exception: {exc}"))
            page.on("requestfailed", lambda request: print(f"Request failed: {request.url} {request.failure}"))

            # 2. Login
            print(f"Navigating to login page {base_url}...")
            await page.goto(base_url)

            print("Filling login form...")
            await page.fill("#username", admin_user)
            await page.fill("#password", admin_password)
            await page.click("button[type='submit']")

            # Wait for navigation to dashboard
            print("Waiting for dashboard...")
            await page.wait_for_url("**/dashboard")

            # 3. Verify Dashboard & Configs
            print("Verifying dashboard content...")
            title = await page.title()
            print(f"Page title: {title}")
            assert "仪表盘" in title

            # Wait for configs to load
            print("Waiting for configs to load...")
            try:
                # Wait explicitly for the fetch request if possible, but selector is safer
                await page.wait_for_selector("#config-groups .card", timeout=10000)
            except Exception as e:
                print("Timeout waiting for cards.")
                raise e

            config_count = await page.locator(".config-input").count()
            print(f"Found {config_count} configuration inputs.")
            assert config_count > 0, "No configurations found!"

            # 4. Verify Tasks
            print("Switching to Tasks tab...")
            await page.click("#list-tasks-list")
            await page.wait_for_selector("button:has-text('开始爬取')")

            print("Starting a task...")
            page.on("dialog", lambda dialog: dialog.accept())

            await page.click("button:has-text('开始爬取')")

            print("Waiting for task to appear in list...")
            await page.wait_for_selector("#tasks-table-body tr", timeout=5000)

            status = await page.inner_text("#tasks-table-body tr:first-child .badge")
            print(f"Task status: {status}")
            assert status in ["运行中", "成功", "完成"], f"Unexpected task status: {status}"

            # Check logs
            print("Checking logs...")
            await page.click("#tasks-table-body tr:first-child button")  # Click view logs

            await page.wait_for_selector("#log-window:not(.d-none)", timeout=5000)
            log_content = await page.inner_text("#log-content")
            print(f"Log content length: {len(log_content)}")

            print("✅ Verification Successful!")

            await browser.close()

    except Exception as e:
        print(f"❌ Verification Failed: {e}")
        server_process.terminate()
        outs, errs = server_process.communicate()
        print("Server Stdout:", outs.decode())
        print("Server Stderr:", errs.decode())
    finally:
        if server_process.poll() is None:
            print("Stopping server...")
            server_process.terminate()
            server_process.wait()


if __name__ == "__main__":
    asyncio.run(verify())
