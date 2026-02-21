"""
Connection Management tools (3 tools).

Tools (read-only):
    search_people   — find LinkedIn profiles
    get_connections — list the authenticated user's connections

Tools (write, confirm=False → preview / confirm=True → execute):
    send_connection_request — send a personalised connection request
"""
from __future__ import annotations

import logging
import urllib.parse
from typing import Annotated, Literal, Optional

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from linkedin_mcp.core.exceptions import (
    AccountRestrictedError,
    AlreadyConnectedError,
    CaptchaDetectedError,
    PendingConnectionError,
    RateLimitError,
)

logger = logging.getLogger(__name__)


def register(mcp: FastMCP) -> None:

    # ── search_people ─────────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": True})
    async def search_people(
        query: Annotated[str, Field(description="Name or keywords to search")],
        company: Annotated[
            Optional[str], Field(description="Filter by company name")
        ] = None,
        title: Annotated[
            Optional[str], Field(description="Filter by job title keyword")
        ] = None,
        location: Annotated[
            Optional[str], Field(description="Filter by location")
        ] = None,
        connection_degree: Annotated[
            Optional[Literal["1st", "2nd", "3rd"]],
            Field(description="Filter by connection degree"),
        ] = None,
        max_results: Annotated[int, Field(ge=1, le=50)] = 10,
        ctx: Context = ...,
    ) -> dict:
        """
        Search LinkedIn for people matching the given criteria.

        Returns profile summaries with name, headline, company, location,
        and profile URL. Use profile_url with send_connection_request or
        get_profile for further actions. Read-only — no confirmation needed.
        """
        lc = ctx.request_context.lifespan_context
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        params: dict[str, str] = {
            "keywords": query,
            "origin": "SWITCH_SEARCH_VERTICAL",
        }
        if company:
            params["currentCompany"] = company
        if title:
            params["title"] = title
        if location:
            params["geoUrn"] = location
        if connection_degree:
            degree_map = {"1st": "F", "2nd": "S", "3rd": "O"}
            params["network"] = degree_map.get(connection_degree, "")

        url = "https://www.linkedin.com/search/results/people/?" + urllib.parse.urlencode(
            {k: v for k, v in params.items() if v}
        )

        try:
            await scraper.goto(url)
            await scraper.page.wait_for_timeout(2_000)
            people = await scraper.extract_people_cards()
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"People search failed: {exc}")

        await limiter.human_delay()
        return {
            "status": "success",
            "total_found": len(people),
            "people": people[:max_results],
        }

    # ── send_connection_request ───────────────────────────────────────────────

    @mcp.tool(annotations={"destructiveHint": True, "readOnlyHint": False})
    async def send_connection_request(
        profile_url: Annotated[
            str, Field(description="Full LinkedIn profile URL (https://linkedin.com/in/slug)")
        ],
        message: Annotated[
            str,
            Field(
                max_length=300,
                description="Optional personalised note (max 300 characters)",
            ),
        ] = "",
        confirm: Annotated[
            bool,
            Field(
                description=(
                    "Set to True to actually send. "
                    "Always call with confirm=False first to preview."
                )
            ),
        ] = False,
        ctx: Context = ...,
    ) -> dict:
        """
        Send a LinkedIn connection request to a profile.

        Call with confirm=False to preview the action (no side effects).
        Call with confirm=True to send the request.

        Automatically skips if already connected or a request is pending.
        Rate limit: 20 requests per day.
        """
        lc = ctx.request_context.lifespan_context
        db = lc["db"]
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        # Normalise URL
        profile_url = profile_url.split("?")[0].rstrip("/")

        preview = {
            "status": "preview",
            "action": "send_connection_request",
            "target_profile": profile_url,
            "message_preview": message[:300] if message else "(no note)",
            "message_length": len(message),
            "warning": "This is a PREVIEW. Set confirm=True to send the request.",
        }

        if not confirm:
            return preview

        # ── Execute ──────────────────────────────────────────────────────────
        try:
            await limiter.check("connection_request")
        except RateLimitError as exc:
            raise ToolError(str(exc))

        # Check local DB first
        contact = await db.get_contact(profile_url)
        if contact and contact.get("connection_status") in ("connected", "pending"):
            return {
                "status": "skipped",
                "reason": contact["connection_status"],
                "target_profile": profile_url,
                "message": (
                    f"Already {contact['connection_status']} with this profile. "
                    "Skipping to avoid duplicate request."
                ),
            }

        try:
            await scraper.goto(profile_url)
            await scraper.page.wait_for_timeout(2_000)
            sent = await scraper.send_connection(message)
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Failed to send connection request: {exc}")

        if not sent:
            return {
                "status": "skipped",
                "reason": "connect_button_not_found",
                "target_profile": profile_url,
                "message": (
                    "Connect button not found. Profile may already be connected, "
                    "pending, or unavailable."
                ),
            }

        # Persist
        profile_name = await scraper.text("h1.top-card-layout__title")
        await db.upsert_contact(
            {
                "linkedin_url": profile_url,
                "name": profile_name,
                "headline": "",
                "company": "",
                "location": "",
                "connection_status": "pending",
            }
        )
        await db.log_action(
            "connection_request",
            profile_url,
            profile_name,
            payload={"message": message},
            result={"sent": True},
        )
        await limiter.human_delay(is_write_action=True)

        return {
            "status": "success",
            "action": "send_connection_request",
            "target_profile": profile_url,
            "target_name": profile_name,
            "message_sent": message or None,
        }

    # ── get_connections ───────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_connections(
        max_results: Annotated[int, Field(ge=1, le=200)] = 50,
        ctx: Context = ...,
    ) -> dict:
        """
        List the authenticated user's LinkedIn connections.

        Returns name, headline, and profile URL for each connection.
        Read-only — no confirmation needed.
        """
        lc = ctx.request_context.lifespan_context
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        try:
            connections = await scraper.extract_connections(max_results=max_results)
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Failed to retrieve connections: {exc}")

        await limiter.human_delay()
        return {
            "status": "success",
            "total_returned": len(connections),
            "connections": connections,
        }
