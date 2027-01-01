from __future__ import annotations

import logging

from playwright.async_api import Page

from .base import LoginStrategy


class QRCodeLoginStrategy(LoginStrategy):
    """QR code login strategy."""

    async def prepare_qr(self, page: Page, login_url: str) -> bytes:
        await page.goto(login_url, wait_until="domcontentloaded")
        await page.wait_for_selector("#quickCode", timeout=10000)
        image = await page.query_selector("#quickCode img")
        if image:
            return await image.screenshot(type="png")
        container = await page.query_selector("#quickCode")
        if not container:
            raise RuntimeError("QR code container not found")
        return await container.screenshot(type="png")

    async def wait_for_login(self, page: Page, timeout_ms: int = 300000) -> bool:
        try:
            await page.wait_for_function(
                "() => !location.href.includes('passport2.chaoxing.com')",
                timeout=timeout_ms,
            )
            logging.info("QR code login succeeded")
            return True
        except Exception:
            logging.error("QR code login timed out")
            return False

    async def login(self, page: Page, login_url: str) -> bool:
        """Login by scanning a QR code."""
        try:
            logging.info("Starting QR code login")
            await self.prepare_qr(page, login_url)
            logging.info("QR code is ready; waiting for scan")
            return await self.wait_for_login(page)
        except Exception as exc:
            logging.error("QR code login failed: %s", exc)
            return False
