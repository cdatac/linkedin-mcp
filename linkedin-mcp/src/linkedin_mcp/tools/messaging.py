"""
Messaging tools (2 tools).

Tools (read-only):
    get_conversations — list recent message threads

Tools (write, confirm=False → preview / confirm=True → execute):
    send_message — send a LinkedIn message to an existing connection
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Annotated, Optional

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from linkedin_mcp.core.exceptions import (
    AccountRestrictedError,
    CaptchaDetectedError,
    NotAConnectionError,
    RateLimitError,
)

logger = logging.getLogger(__name__)

# Spam protection: minimum days between messages to the same person
_MIN_DAYS_BETWEEN_MESSAGES = 7


def register(mcp: FastMCP) -> None:

    # ── send_message ──────────────────────────────────────────────────────────

    @mcp.tool(annotations={"destructiveHint": True, "readOnlyHint": False})
    async def send_message(
        profile_url: Annotated[
            str, Field(description="LinkedIn profile URL of the recipient")
        ],
        message_text: Annotated[
            str,
            Field(
                min_length=1,
                max_length=1900,
                description="Message content (max 1900 characters)",
            ),
        ],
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
        Send a LinkedIn message to an existing 1st-degree connection.

        Call with confirm=False to preview the message and check for
        spam-guard warnings (e.g. messaged within the last 7 days).
        Call with confirm=True to send.

        Rate limits: 50 messages per day.
        Refuses to send to non-connections.
        Warns if the same person was messaged within 7 days.
        """
        lc = ctx.request_context.lifespan_context
        db = lc["db"]
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        profile_url = profile_url.split("?")[0].rstrip("/")

        # Check recent message history from local DB
        contact = await db.get_contact(profile_url)
        recent_message_warning: Optional[str] = None

        if contact and contact.get("last_messaged_at"):
            try:
                last = datetime.fromisoformat(contact["last_messaged_at"].rstrip("Z"))
                days_ago = (datetime.utcnow() - last).days
                if days_ago < _MIN_DAYS_BETWEEN_MESSAGES:
                    recent_message_warning = (
                        f"This person was last messaged {days_ago} day(s) ago "
                        f"(threshold: {_MIN_DAYS_BETWEEN_MESSAGES} days). "
                        "Sending anyway may appear as spam."
                    )
            except Exception:
                pass

        preview = {
            "status": "preview",
            "action": "send_message",
            "recipient_profile": profile_url,
            "recipient_name": contact.get("name", "") if contact else "",
            "message_preview": message_text[:200] + ("..." if len(message_text) > 200 else ""),
            "message_length": len(message_text),
            "recent_message_warning": recent_message_warning,
            "warning": "This is a PREVIEW. Set confirm=True to send the message.",
        }

        if not confirm:
            return preview

        # ── Execute ──────────────────────────────────────────────────────────
        try:
            await limiter.check("send_message")
        except RateLimitError as exc:
            raise ToolError(str(exc))

        try:
            # Navigate to the messaging compose for this profile
            # LinkedIn's messaging can be opened via a profile message button
            await scraper.goto(profile_url)
            await scraper.page.wait_for_timeout(2_000)

            # Look for the Message button on the profile
            msg_btn_sel = "button[aria-label*='Message']"
            if not await scraper.element_exists(msg_btn_sel, timeout=5_000):
                raise ToolError(
                    f"Message button not found on {profile_url}. "
                    "The user may not be a 1st-degree connection or "
                    "may have messaging restricted."
                )
            await scraper.click(msg_btn_sel)
            await scraper.page.wait_for_timeout(1_500)

            # Type and send message in the compose box
            compose_sel = ".msg-form__contenteditable"
            if not await scraper.element_exists(compose_sel, timeout=5_000):
                raise ToolError("Message compose box did not appear.")

            await scraper.fill(compose_sel, message_text)
            await scraper.page.wait_for_timeout(500)

            send_btn_sel = ".msg-form__send-button"
            if not await scraper.element_exists(send_btn_sel):
                raise ToolError("Send button not found in message compose.")
            await scraper.click(send_btn_sel)
            await scraper.page.wait_for_timeout(1_000)

        except ToolError:
            raise
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            await db.log_action(
                "send_message", profile_url, "",
                payload={"message": message_text[:100]},
                result={"error": str(exc)},
                status="failed",
            )
            raise ToolError(f"Failed to send message: {exc}")

        # Persist
        recipient_name = contact.get("name", "") if contact else ""
        await db.update_last_messaged(profile_url)
        await db.log_action(
            "send_message",
            profile_url,
            recipient_name,
            payload={"message_length": len(message_text)},
            result={"sent": True},
        )
        await limiter.human_delay(is_write_action=True)

        return {
            "status": "success",
            "action": "send_message",
            "recipient_profile": profile_url,
            "recipient_name": recipient_name,
            "message_length": len(message_text),
        }

    # ── get_conversations ─────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_conversations(
        max_results: Annotated[int, Field(ge=1, le=20)] = 10,
        ctx: Context = ...,
    ) -> dict:
        """
        Return recent LinkedIn message conversations.

        Each entry includes participant name, profile URL, last message snippet,
        and timestamp. Read-only — no confirmation needed.
        """
        lc = ctx.request_context.lifespan_context
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        try:
            convs = await scraper.extract_conversations(max_results=max_results)
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Failed to retrieve conversations: {exc}")

        await limiter.human_delay()
        return {
            "status": "success",
            "total_returned": len(convs),
            "conversations": convs,
        }
