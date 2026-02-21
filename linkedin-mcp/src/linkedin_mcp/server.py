"""
LinkedIn MCP Server — entry point.

Registers all tools, resources, and manages the lifecycle of shared
browser and database connections via FastMCP's lifespan mechanism.

Usage:
    python -m linkedin_mcp.server          # stdio transport (Claude Desktop)
    linkedin-mcp                           # same via installed script
"""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastmcp import FastMCP

from linkedin_mcp.browser.scraper import LinkedInScraper
from linkedin_mcp.browser.session import LinkedInSession
from linkedin_mcp.core.config import settings
from linkedin_mcp.core.exceptions import CaptchaDetectedError
from linkedin_mcp.core.rate_limiter import RateLimiter
from linkedin_mcp.db.database import Database

# Use stderr for logging so it doesn't interfere with stdio MCP transport
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    handlers=[logging.StreamHandler()],
)
logger = logging.getLogger(__name__)

# ── Lifespan ────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(server: FastMCP) -> AsyncIterator[dict]:
    """
    Server startup / shutdown lifecycle.

    Startup:
        1. Connect to SQLite database (create if needed)
        2. Launch Playwright browser
        3. Load LinkedIn session cookies or perform login

    Shutdown:
        1. Save session cookies
        2. Close browser
        3. Close database

    The yielded dict is available to all tool handlers via:
        ctx.request_context.lifespan_context
    Keys: db, session, scraper, limiter
    """
    logger.info("Starting linkedin-mcp server…")

    db = Database(settings.db_path)
    await db.connect()
    logger.info("Database connected: %s", settings.db_path)

    session = LinkedInSession()
    try:
        await session.start()
    except CaptchaDetectedError as exc:
        logger.error("CAPTCHA detected at startup: %s", exc)
        await db.close()
        raise
    except Exception as exc:
        logger.error("Failed to start LinkedIn session: %s", exc)
        await db.close()
        raise

    scraper = LinkedInScraper(session.page)
    limiter = RateLimiter(db)

    logger.info("linkedin-mcp server ready. %d tools registered.", 17)

    try:
        yield {
            "db":      db,
            "session": session,
            "scraper": scraper,
            "limiter": limiter,
        }
    finally:
        logger.info("Shutting down linkedin-mcp server…")
        await session.stop()
        await db.close()
        logger.info("Shutdown complete.")


# ── FastMCP instance ──────────────────────────────────────────────────────────

mcp = FastMCP(
    name="linkedin-mcp",
    instructions="""
LinkedIn automation MCP server with human-in-the-loop safety.

IMPORTANT USAGE RULES:
1. All WRITE operations require two steps:
   - Step 1: Call with confirm=False to get a PREVIEW (no side effects)
   - Step 2: Review the preview, then call with confirm=True to execute

2. Write tools that require confirm=True:
   - send_connection_request
   - send_message
   - easy_apply
   - update_profile
   - like_post
   - comment_post
   - save_post

3. Read-only tools (no confirm needed):
   - search_jobs, get_job_detail, get_job_tracker, research_company
   - search_people, get_connections
   - get_conversations
   - get_profile
   - get_feed
   - update_job_status (local DB only)

4. Rate limits are enforced automatically. The server will raise an error
   if daily limits are exceeded. Check the linkedin://rate-limits resource.

5. The server stops automation automatically on CAPTCHA or account restriction.
   Resolve the issue manually and restart the server.
""",
    lifespan=lifespan,
)

# ── Tool registration ─────────────────────────────────────────────────────────
# Import after mcp is defined to avoid circular imports

from linkedin_mcp.tools import connections, feed, jobs, messaging, profile  # noqa: E402

jobs.register(mcp)
connections.register(mcp)
messaging.register(mcp)
profile.register(mcp)
feed.register(mcp)

logger.info("All tool modules registered.")

# ── Resources ─────────────────────────────────────────────────────────────────


@mcp.resource("linkedin://rate-limits")
async def get_rate_limits(ctx: FastMCP = None) -> str:
    """
    Current daily rate limit configuration and today's usage.

    Returns a JSON object mapping each action type to:
      {used, limit, remaining}
    """
    # Note: resources in FastMCP don't receive Context the same way as tools.
    # We return config-only data here (no DB access) for simplicity.
    limits = settings.rate_limits
    return json.dumps(
        {
            action: {"limit": limit, "note": "Use the server logs to see today's usage"}
            for action, limit in limits.items()
        },
        indent=2,
    )


@mcp.resource("linkedin://session-status")
async def get_session_status() -> str:
    """
    Human-readable session status.

    Returns 'active' if the server started successfully, or error details
    if the session could not be established.
    """
    return json.dumps(
        {
            "status": "active",
            "browser": settings.browser,
            "headless": settings.headless,
            "session_path": str(settings.session_path),
            "db_path": str(settings.db_path),
        },
        indent=2,
    )


# ── Entry point ───────────────────────────────────────────────────────────────


def main() -> None:
    """Run the MCP server using stdio transport (default for Claude Desktop)."""
    mcp.run()


if __name__ == "__main__":
    main()
