"""
Feed / Content tools (4 tools).

Tools (read-only):
    get_feed — retrieve recent posts from the LinkedIn feed

Tools (write, confirm=False → preview / confirm=True → execute):
    like_post    — like a LinkedIn post
    comment_post — add a comment to a post
    save_post    — bookmark/save a post
"""
from __future__ import annotations

import logging
from typing import Annotated

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from linkedin_mcp.core.exceptions import (
    AccountRestrictedError,
    CaptchaDetectedError,
    RateLimitError,
)

logger = logging.getLogger(__name__)


def register(mcp: FastMCP) -> None:

    # ── get_feed ──────────────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_feed(
        max_posts: Annotated[int, Field(ge=1, le=20)] = 10,
        ctx: Context = ...,
    ) -> dict:
        """
        Retrieve recent posts from the LinkedIn feed.

        Returns: author, text snippet (first 300 chars), post URL,
        like count, comment count. Read-only — no confirmation needed.
        """
        lc = ctx.request_context.lifespan_context
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        try:
            posts = await scraper.extract_feed_posts(max_posts=max_posts)
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Failed to retrieve feed: {exc}")

        await limiter.human_delay()
        return {
            "status": "success",
            "total_returned": len(posts),
            "posts": posts,
        }

    # ── like_post ─────────────────────────────────────────────────────────────

    @mcp.tool(annotations={"idempotentHint": True, "readOnlyHint": False})
    async def like_post(
        post_url: Annotated[
            str, Field(description="Full LinkedIn post URL")
        ],
        confirm: Annotated[
            bool,
            Field(
                description=(
                    "Set to True to like. "
                    "Call with confirm=False first to preview."
                )
            ),
        ] = False,
        ctx: Context = ...,
    ) -> dict:
        """
        Like a LinkedIn post.

        Call with confirm=False to preview. Call with confirm=True to like.
        Rate limit: 100 likes per day. Idempotent — liking an already-liked
        post is a no-op on LinkedIn's side.
        """
        lc = ctx.request_context.lifespan_context
        db = lc["db"]
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        preview = {
            "status": "preview",
            "action": "like_post",
            "post_url": post_url,
            "warning": "This is a PREVIEW. Set confirm=True to like the post.",
        }

        if not confirm:
            return preview

        try:
            await limiter.check("like_post")
        except RateLimitError as exc:
            raise ToolError(str(exc))

        try:
            await scraper.goto(post_url)
            await scraper.page.wait_for_timeout(2_000)

            like_btn_sel = "button[aria-label*='Like']"
            if not await scraper.element_exists(like_btn_sel, timeout=5_000):
                raise ToolError("Like button not found on this post page.")

            # Check if already liked (aria-pressed="true")
            btn = scraper.page.locator(like_btn_sel).first
            already_liked = await btn.get_attribute("aria-pressed") == "true"

            if already_liked:
                return {
                    "status": "skipped",
                    "reason": "already_liked",
                    "post_url": post_url,
                }

            await scraper.click(like_btn_sel)
            await scraper.page.wait_for_timeout(1_000)

        except ToolError:
            raise
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Failed to like post: {exc}")

        await db.log_action(
            "like_post", post_url, "",
            result={"liked": True},
        )
        await limiter.human_delay(is_write_action=True)

        return {
            "status": "success",
            "action": "like_post",
            "post_url": post_url,
        }

    # ── comment_post ──────────────────────────────────────────────────────────

    @mcp.tool(annotations={"destructiveHint": False, "readOnlyHint": False})
    async def comment_post(
        post_url: Annotated[
            str, Field(description="Full LinkedIn post URL")
        ],
        comment_text: Annotated[
            str,
            Field(
                min_length=1,
                max_length=1200,
                description="Comment text (max 1200 characters)",
            ),
        ],
        confirm: Annotated[
            bool,
            Field(
                description=(
                    "Set to True to post the comment. "
                    "Always call with confirm=False first to preview."
                )
            ),
        ] = False,
        ctx: Context = ...,
    ) -> dict:
        """
        Comment on a LinkedIn post.

        Call with confirm=False to preview the comment text.
        Call with confirm=True to post the comment.
        Rate limit: 20 comments per day.
        """
        lc = ctx.request_context.lifespan_context
        db = lc["db"]
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        preview = {
            "status": "preview",
            "action": "comment_post",
            "post_url": post_url,
            "comment_preview": comment_text[:200] + ("..." if len(comment_text) > 200 else ""),
            "comment_length": len(comment_text),
            "warning": "This is a PREVIEW. Set confirm=True to post the comment.",
        }

        if not confirm:
            return preview

        try:
            await limiter.check("comment_post")
        except RateLimitError as exc:
            raise ToolError(str(exc))

        try:
            await scraper.goto(post_url)
            await scraper.page.wait_for_timeout(2_000)

            comment_btn_sel = "button[aria-label*='Comment']"
            if not await scraper.element_exists(comment_btn_sel, timeout=5_000):
                raise ToolError("Comment button not found on this post page.")
            await scraper.click(comment_btn_sel)
            await scraper.page.wait_for_timeout(1_000)

            compose_sel = ".comments-comment-box__form-container .ql-editor"
            if not await scraper.element_exists(compose_sel, timeout=5_000):
                compose_sel = "[contenteditable='true'][data-placeholder*='comment']"
            if not await scraper.element_exists(compose_sel, timeout=3_000):
                raise ToolError("Comment text box did not appear.")

            await scraper.page.locator(compose_sel).first.fill(comment_text)
            await scraper.page.wait_for_timeout(500)

            submit_sel = "button[class*='comments-comment-box__submit-button']"
            if not await scraper.element_exists(submit_sel, timeout=3_000):
                submit_sel = "button[aria-label='Post comment']"
            if not await scraper.element_exists(submit_sel, timeout=3_000):
                raise ToolError("Submit button for comment not found.")

            await scraper.click(submit_sel)
            await scraper.page.wait_for_timeout(1_500)

        except ToolError:
            raise
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            await db.log_action(
                "comment_post", post_url, "",
                payload={"comment": comment_text[:100]},
                result={"error": str(exc)},
                status="failed",
            )
            raise ToolError(f"Failed to post comment: {exc}")

        await db.log_action(
            "comment_post", post_url, "",
            payload={"comment_length": len(comment_text)},
            result={"commented": True},
        )
        await limiter.human_delay(is_write_action=True)

        return {
            "status": "success",
            "action": "comment_post",
            "post_url": post_url,
            "comment_length": len(comment_text),
        }

    # ── save_post ─────────────────────────────────────────────────────────────

    @mcp.tool(annotations={"idempotentHint": True, "readOnlyHint": False})
    async def save_post(
        post_url: Annotated[
            str, Field(description="Full LinkedIn post URL to bookmark")
        ],
        confirm: Annotated[
            bool,
            Field(
                description=(
                    "Set to True to save. "
                    "Call with confirm=False first to preview."
                )
            ),
        ] = False,
        ctx: Context = ...,
    ) -> dict:
        """
        Save (bookmark) a LinkedIn post.

        Call with confirm=False to preview. Call with confirm=True to save.
        Idempotent — saving an already-saved post is harmless.
        """
        lc = ctx.request_context.lifespan_context
        db = lc["db"]
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        preview = {
            "status": "preview",
            "action": "save_post",
            "post_url": post_url,
            "warning": "This is a PREVIEW. Set confirm=True to save/bookmark the post.",
        }

        if not confirm:
            return preview

        try:
            await scraper.goto(post_url)
            await scraper.page.wait_for_timeout(2_000)

            # The Save button is usually in the "..." more options menu
            more_btn_sel = "button[aria-label*='More actions']"
            if not await scraper.element_exists(more_btn_sel, timeout=5_000):
                raise ToolError("More actions button not found on this post page.")
            await scraper.click(more_btn_sel)
            await scraper.page.wait_for_timeout(700)

            save_btn_sel = "button[aria-label*='Save']"
            if not await scraper.element_exists(save_btn_sel, timeout=3_000):
                # May already be saved
                unsave_btn_sel = "button[aria-label*='Unsave']"
                if await scraper.element_exists(unsave_btn_sel, timeout=1_000):
                    # Close the menu
                    await scraper.page.keyboard.press("Escape")
                    return {
                        "status": "skipped",
                        "reason": "already_saved",
                        "post_url": post_url,
                    }
                raise ToolError("Save button not found in post options menu.")

            await scraper.click(save_btn_sel)
            await scraper.page.wait_for_timeout(1_000)

        except ToolError:
            raise
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Failed to save post: {exc}")

        await db.log_action(
            "save_post", post_url, "",
            result={"saved": True},
        )
        await limiter.human_delay(is_write_action=True)

        return {
            "status": "success",
            "action": "save_post",
            "post_url": post_url,
        }
