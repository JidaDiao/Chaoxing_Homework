from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import AsyncIterator, Dict, List, Optional

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright


class BrowserManager:
    """Manage Playwright lifecycle, context pooling, and shared cookies."""

    def __init__(
        self,
        headless: bool = True,
        max_contexts: int = 10,
        download_path: Optional[str] = None,
    ) -> None:
        self.headless = headless
        self.max_contexts = max_contexts
        self.download_path = download_path

        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._shared_cookies: List[Dict] = []
        self._lifecycle_lock = asyncio.Lock()
        self.generation = 0
        self._context_semaphore = asyncio.Semaphore(max_contexts)

    def is_alive(self) -> bool:
        return bool(self._browser and self._browser.is_connected())

    async def start(self) -> None:
        async with self._lifecycle_lock:
            if not self.is_alive():
                await self._launch()

    async def restart(self, failed_generation: int | None = None) -> None:
        async with self._lifecycle_lock:
            if failed_generation is not None and self.generation != failed_generation and self.is_alive():
                return
            await self._launch()

    async def _launch(self) -> None:
        await self._close()
        self._playwright = await async_playwright().start()
        launch_options: Dict[str, object] = {
            "headless": self.headless,
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        }
        if self.download_path:
            launch_options["downloads_path"] = self.download_path
        try:
            try:
                self._browser = await self._playwright.chromium.launch(**launch_options)
            except Exception as exc:
                if not isinstance(exc, FileNotFoundError) and "executable doesn't exist" not in str(exc).lower():
                    raise
                logging.warning("Playwright Chromium missing, trying system Chrome")
                self._browser = await self._playwright.chromium.launch(channel="chrome", **launch_options)
        except BaseException:
            await self._close()
            raise
        self.generation += 1

    async def stop(self) -> None:
        async with self._lifecycle_lock:
            await self._close()

    async def _close(self) -> None:
        browser, self._browser = self._browser, None
        driver, self._playwright = self._playwright, None
        if browser:
            with suppress(Exception):
                await browser.close()
        if driver:
            with suppress(Exception):
                await driver.stop()

    async def __aenter__(self) -> "BrowserManager":
        await self.start()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.stop()

    def set_cookies(self, cookies: List[Dict]) -> None:
        """Store cookies for reuse across contexts."""
        self._shared_cookies = cookies

    def get_cookies(self) -> List[Dict]:
        """Return a copy of the shared cookies."""
        return list(self._shared_cookies)

    @asynccontextmanager
    async def new_context(self, with_cookies: bool = True) -> AsyncIterator[BrowserContext]:
        """Create a new context guarded by the semaphore."""
        async with self._context_semaphore:
            context = await self._create_context()
            try:
                if with_cookies and self._shared_cookies:
                    await context.add_cookies(self._shared_cookies)
                yield context
            finally:
                with suppress(Exception):
                    await context.close()

    async def _create_context(self) -> BrowserContext:
        """Create a browser context with defaults configured."""
        options: Dict[str, object] = {
            "viewport": {"width": 1920, "height": 1080},
            "user_agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        }
        if self.download_path:
            options["accept_downloads"] = True
        # Wait out a launch/restart, but never hold the lifecycle lock during an upload.
        async with self._lifecycle_lock:
            browser = self._browser
            if browser is None:
                raise RuntimeError("Browser is not started")
            context = await browser.new_context(**options)
        context.set_default_timeout(30000)
        return context

    async def new_page(self, url: Optional[str] = None) -> Page:
        """Create a standalone page and optionally navigate to a URL."""
        context = await self._create_context()
        if self._shared_cookies:
            await context.add_cookies(self._shared_cookies)
        page = await context.new_page()
        if url:
            await page.goto(url, wait_until="domcontentloaded")
        return page
