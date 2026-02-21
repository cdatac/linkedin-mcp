"""
Playwright session management for LinkedIn.

Responsibilities:
- Launch / close the browser
- Load and save session cookies (avoids re-login on every start)
- Perform initial LinkedIn login if no valid session exists
- Detect CAPTCHA / account restriction pages and raise immediately

One LinkedInSession instance is created in the FastMCP lifespan and
shared across all tool calls via the lifespan context dict.
"""
import json
import logging
from pathlib import Path
from typing import Optional

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)

from linkedin_mcp.core.config import settings
from linkedin_mcp.core.exceptions import (
    AccountRestrictedError,
    CaptchaDetectedError,
    SessionExpiredError,
)

logger = logging.getLogger(__name__)

# LinkedIn URL constants
_LOGIN_URL = "https://www.linkedin.com/login"
_FEED_URL = "https://www.linkedin.com/feed/"

# Common user-agent (looks like a real Chrome install)
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/121.0.0.0 Safari/537.36"
)


class LinkedInSession:
    """
    Owns a persistent Playwright browser context for LinkedIn.

    Lifecycle (managed by server.py lifespan):
        session = LinkedInSession()
        await session.start()      # at startup
        # ... tool calls use session.page ...
        await session.stop()       # at shutdown
    """

    def __init__(self) -> None:
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._suspended: bool = False  # set True on CAPTCHA / restriction

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> None:
        """
        Launch the browser, restore session cookies if available, and
        verify / perform LinkedIn login.

        Raises:
            CaptchaDetectedError: if LinkedIn shows a CAPTCHA/checkpoint.
            RuntimeError: if credentials are wrong or page is unexpected.
        """
        self._playwright = await async_playwright().start()
        browser_type = getattr(self._playwright, settings.browser)
        self._browser = await browser_type.launch(
            headless=settings.headless,
            slow_mo=settings.slow_mo,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        self._context = await self._browser.new_context(
            user_agent=_USER_AGENT,
            viewport={"width": 1280, "height": 900},
            locale="en-US",
        )

        await self._load_cookies()
        self._page = await self._context.new_page()
        await self._ensure_logged_in()
        logger.info("LinkedIn session started successfully.")

    async def stop(self) -> None:
        """Save cookies and gracefully close the browser."""
        if self._context:
            try:
                await self._save_cookies()
            except Exception as exc:
                logger.warning("Could not save session cookies: %s", exc)
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("LinkedIn session closed.")

    # ── Public interface for tools ────────────────────────────────────────────

    @property
    def page(self) -> Page:
        """The active Playwright page. All tool scraping goes through this."""
        if self._page is None:
            raise RuntimeError("Session not started. Call start() first.")
        if self._suspended:
            raise AccountRestrictedError(
                "Automation is suspended due to a previous CAPTCHA or account "
                "restriction. Please resolve the issue manually before restarting."
            )
        return self._page

    async def check_health(self) -> bool:
        """
        Navigate to /feed and confirm we are not on the login page.
        Returns True if session is healthy, False if it has expired.
        Does NOT raise — callers can decide how to handle a False result.
        """
        try:
            await self._page.goto(_FEED_URL, wait_until="domcontentloaded", timeout=15_000)
            return "/feed" in self._page.url
        except Exception as exc:
            logger.warning("Session health check failed: %s", exc)
            return False

    def suspend(self) -> None:
        """Mark this session as suspended (e.g. after CAPTCHA detected)."""
        self._suspended = True
        logger.error(
            "LinkedIn session SUSPENDED. Automation stopped. "
            "Resolve the issue manually and restart the server."
        )

    # ── Cookie persistence ────────────────────────────────────────────────────

    async def _load_cookies(self) -> None:
        path = Path(settings.session_path).expanduser()
        if path.exists():
            try:
                cookies = json.loads(path.read_text(encoding="utf-8"))
                await self._context.add_cookies(cookies)
                logger.debug("Loaded %d cookies from %s", len(cookies), path)
            except Exception as exc:
                logger.warning("Failed to load cookies from %s: %s", path, exc)

    async def _save_cookies(self) -> None:
        path = Path(settings.session_path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        cookies = await self._context.cookies()
        path.write_text(json.dumps(cookies, indent=2), encoding="utf-8")
        logger.debug("Saved %d cookies to %s", len(cookies), path)

    # ── Login logic ───────────────────────────────────────────────────────────

    async def _ensure_logged_in(self) -> None:
        """
        Navigate to the LinkedIn feed. If redirected to login or a checkpoint,
        attempt credential login. Raise on any unrecoverable state.
        """
        await self._page.goto(_FEED_URL, wait_until="domcontentloaded", timeout=30_000)
        url = self._page.url

        if "/feed" in url:
            logger.debug("Session cookies valid — already logged in.")
            return

        if "/login" in url or "/uas/login" in url:
            logger.info("No valid session found. Attempting credential login.")
            await self._do_login()
            return

        if "/checkpoint" in url or "/challenge" in url:
            self.suspend()
            raise CaptchaDetectedError(
                f"LinkedIn security checkpoint at: {url}. "
                "Please log in manually to resolve the CAPTCHA, then restart the server."
            )

        raise RuntimeError(
            f"Unexpected LinkedIn page after navigation: {url}. "
            "Possible account restriction or page change. "
            "Check the browser window and try again."
        )

    async def _do_login(self) -> None:
        """
        Perform email + password login.

        Raises:
            CaptchaDetectedError: if LinkedIn presents a security challenge.
            RuntimeError: if credentials are rejected.
        """
        if not settings.linkedin_email or not settings.linkedin_password:
            raise RuntimeError(
                "LINKEDIN_EMAIL and LINKEDIN_PASSWORD must be set "
                "in environment variables or .env file."
            )

        await self._page.goto(_LOGIN_URL, wait_until="domcontentloaded")
        await self._page.fill("#username", settings.linkedin_email)
        await self._page.fill("#password", settings.linkedin_password)
        await self._page.click("button[type='submit']")
        await self._page.wait_for_load_state("domcontentloaded")

        url = self._page.url

        if "/checkpoint" in url or "/challenge" in url:
            self.suspend()
            raise CaptchaDetectedError(
                "LinkedIn security checkpoint after login attempt. "
                "Please resolve the CAPTCHA manually in the browser, "
                "then restart the server."
            )

        if "/login" in url or "/uas/login" in url:
            raise RuntimeError(
                "LinkedIn login failed — credentials rejected. "
                "Check LINKEDIN_EMAIL and LINKEDIN_PASSWORD."
            )

        if "/feed" not in url:
            raise RuntimeError(
                f"Login succeeded but landed on unexpected page: {url}. "
                "Check the browser window."
            )

        # Persist the fresh session cookies immediately
        await self._save_cookies()
        logger.info("LinkedIn login successful. Session cookies saved.")
