"""
Profile Management tools (2 tools).

Tools (read-only):
    get_profile — read any LinkedIn profile or the authenticated user's own

Tools (write, confirm=False → preview / confirm=True → execute):
    update_profile — update a section of the authenticated user's profile
"""
from __future__ import annotations

import logging
from typing import Annotated, Literal, Optional

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from linkedin_mcp.core.exceptions import (
    AccountRestrictedError,
    CaptchaDetectedError,
)

logger = logging.getLogger(__name__)

# The authenticated user's profile URL landing point
_OWN_PROFILE_URL = "https://www.linkedin.com/in/me/"

# Selectors for editable sections (only used in update_profile)
_SECTION_EDIT_SELECTORS: dict[str, str] = {
    "headline": "button[aria-label*='Edit intro']",
    "about":    "button[aria-label*='Edit about']",
    "experience": "button[aria-label*='Add experience'], button[aria-label*='Edit experience']",
    "education":  "button[aria-label*='Add education'], button[aria-label*='Edit education']",
    "skills":     "button[aria-label*='Add skills'], button[aria-label*='Edit skills']",
}


def register(mcp: FastMCP) -> None:

    # ── get_profile ───────────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_profile(
        profile_url: Annotated[
            Optional[str],
            Field(
                description=(
                    "LinkedIn profile URL (https://linkedin.com/in/slug). "
                    "Omit to get the authenticated user's own profile."
                )
            ),
        ] = None,
        ctx: Context = ...,
    ) -> dict:
        """
        Read a LinkedIn profile's public information.

        If profile_url is omitted, returns the authenticated user's own profile.
        Returns: name, headline, about, location, skills.
        Also logs a profile_view action for rate-limit tracking.
        Read-only — no confirmation needed.
        """
        lc = ctx.request_context.lifespan_context
        scraper = lc["scraper"]
        db = lc["db"]
        limiter = lc["limiter"]

        url = (profile_url or _OWN_PROFILE_URL).split("?")[0]

        try:
            await scraper.goto(url)
            await scraper.page.wait_for_timeout(2_000)
            profile = await scraper.extract_profile()
            profile["profile_url"] = url
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Failed to load profile {url}: {exc}")

        if profile_url:  # only log views of other people's profiles
            await db.log_action(
                "profile_view", url, profile.get("name", ""),
                result={"viewed": True},
            )

        await limiter.human_delay()
        return {"status": "success", "profile": profile}

    # ── update_profile ────────────────────────────────────────────────────────

    @mcp.tool(annotations={"destructiveHint": True, "readOnlyHint": False})
    async def update_profile(
        section: Annotated[
            Literal["headline", "about", "experience", "education", "skills"],
            Field(description="Which profile section to update"),
        ],
        new_value: Annotated[
            str,
            Field(
                description=(
                    "New content for the section. "
                    "For 'headline': plain text string (max 220 chars). "
                    "For 'about': plain text string (max 2600 chars). "
                    "For 'experience', 'education', 'skills': describe what to add/edit."
                )
            ),
        ],
        confirm: Annotated[
            bool,
            Field(
                description=(
                    "Set to True to apply the change. "
                    "Always call with confirm=False first to see the before/after diff."
                )
            ),
        ] = False,
        ctx: Context = ...,
    ) -> dict:
        """
        Update a section of the authenticated user's LinkedIn profile.

        Call with confirm=False to see the current value alongside the new value
        (before/after diff). Call with confirm=True to apply the change.

        Supported sections: headline, about, experience, education, skills.
        Note: experience, education, and skills updates navigate to the edit
        modal — complex structured changes may require manual confirmation.
        """
        lc = ctx.request_context.lifespan_context
        scraper = lc["scraper"]
        db = lc["db"]

        # Load current profile to show in preview
        try:
            await scraper.goto(_OWN_PROFILE_URL)
            await scraper.page.wait_for_timeout(2_000)
            current = await scraper.extract_profile()
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Could not load own profile: {exc}")

        current_value = current.get(section, "")
        if isinstance(current_value, list):
            current_value = ", ".join(current_value)

        preview = {
            "status": "preview",
            "action": "update_profile",
            "section": section,
            "current_value": current_value,
            "new_value": new_value,
            "diff": f"BEFORE: {current_value!r}\nAFTER:  {new_value!r}",
            "warning": "This is a PREVIEW. Set confirm=True to apply the change.",
        }

        if not confirm:
            return preview

        # ── Execute ──────────────────────────────────────────────────────────
        edit_selector = _SECTION_EDIT_SELECTORS.get(section)
        if not edit_selector:
            raise ToolError(f"Unknown section '{section}'. Cannot update.")

        try:
            # Find and click the edit button for this section
            if not await scraper.element_exists(edit_selector, timeout=5_000):
                raise ToolError(
                    f"Edit button for '{section}' not found on profile page. "
                    "LinkedIn may have updated its UI."
                )
            await scraper.click(edit_selector)
            await scraper.page.wait_for_timeout(1_500)

            # For simple text sections (headline, about)
            if section in ("headline", "about"):
                field_map = {
                    "headline": "input[name='headline'], input[id*='headline']",
                    "about":    "textarea[name='summary'], textarea[id*='summary']",
                }
                field_sel = field_map[section]
                if not await scraper.element_exists(field_sel, timeout=5_000):
                    raise ToolError(
                        f"Text field for '{section}' not found in edit modal. "
                        "LinkedIn may have updated its UI."
                    )
                # Clear and fill
                field = scraper.page.locator(field_sel).first
                await field.clear()
                await field.fill(new_value)
                await scraper.page.wait_for_timeout(500)

                # Save
                save_btn = "button[aria-label='Save'], button[type='submit']"
                if await scraper.element_exists(save_btn, timeout=3_000):
                    await scraper.click(save_btn)
                    await scraper.page.wait_for_timeout(2_000)
                else:
                    raise ToolError("Save button not found in edit modal.")
            else:
                # Structured sections (experience, education, skills) are complex.
                # We open the modal and provide guidance — full automation would
                # require mapping each field type individually.
                raise ToolError(
                    f"Automated editing of '{section}' is not yet supported due to "
                    "LinkedIn's complex structured form. "
                    "The edit modal has been opened in the browser. "
                    "Please complete the edit manually."
                )

        except ToolError:
            raise
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Profile update failed for '{section}': {exc}")

        await db.log_action(
            "update_profile", _OWN_PROFILE_URL, "",
            payload={"section": section, "new_value": new_value[:200]},
            result={"updated": True},
        )

        return {
            "status": "success",
            "action": "update_profile",
            "section": section,
            "previous_value": current_value,
            "new_value": new_value,
        }
