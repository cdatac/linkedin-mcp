"""
Job Search & Apply tools (6 tools).

Tools (read-only):
    search_jobs       — keyword + filter job search
    get_job_detail    — full detail for one job listing
    get_job_tracker   — local application status dashboard
    research_company  — company info before applying

Tools (write, confirm=False → preview / confirm=True → execute):
    easy_apply        — LinkedIn Easy Apply submission
    update_job_status — local DB status update (no LinkedIn interaction)
"""
from __future__ import annotations

import json
import logging
import urllib.parse
from datetime import datetime
from typing import Annotated, Literal, Optional

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from linkedin_mcp.core.exceptions import (
    AccountRestrictedError,
    AlreadyAppliedError,
    CaptchaDetectedError,
    EasyApplyUnavailableError,
    RateLimitError,
)

logger = logging.getLogger(__name__)

# ── LinkedIn URL builders ──────────────────────────────────────────────────────

_DATE_FILTER = {
    "past_24h": "r86400",
    "past_week": "r604800",
    "past_month": "r2592000",
}
_EXP_FILTER = {
    "internship": "1",
    "entry": "2",
    "associate": "3",
    "mid_senior": "4",
    "senior": "5",
    "director": "6",
}
_JOB_TYPE_FILTER = {
    "full_time": "F",
    "part_time": "P",
    "contract": "C",
    "temporary": "T",
    "internship": "I",
}
_REMOTE_FILTER = {
    "on_site": "1",
    "remote": "2",
    "hybrid": "3",
}


def _build_job_search_url(
    keyword: str,
    location: str,
    date_posted: str,
    experience_level: list[str],
    job_type: list[str],
    remote: str,
    easy_apply_only: bool,
) -> str:
    params: dict[str, str] = {
        "keywords": keyword,
        "location": location,
    }
    if tp := _DATE_FILTER.get(date_posted):
        params["f_TPR"] = tp
    if exp := ",".join(_EXP_FILTER[e] for e in experience_level if e in _EXP_FILTER):
        params["f_E"] = exp
    if jt := ",".join(_JOB_TYPE_FILTER[t] for t in job_type if t in _JOB_TYPE_FILTER):
        params["f_JT"] = jt
    if remote != "any" and (rm := _REMOTE_FILTER.get(remote)):
        params["f_WT"] = rm
    if easy_apply_only:
        params["f_LF"] = "f_AL"
    return "https://www.linkedin.com/jobs/search/?" + urllib.parse.urlencode(params)


# ── Tool registration ──────────────────────────────────────────────────────────


def register(mcp: FastMCP) -> None:

    # ── search_jobs ───────────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": True})
    async def search_jobs(
        keywords: Annotated[
            list[str],
            Field(description="Search terms, e.g. ['python developer', 'backend engineer']"),
        ],
        location: Annotated[str, Field(description="City name or 'Remote'")],
        date_posted: Annotated[
            Literal["past_24h", "past_week", "past_month"],
            Field(description="How recently the job was posted"),
        ] = "past_week",
        experience_level: Annotated[
            list[Literal["internship", "entry", "associate", "mid_senior", "senior", "director"]],
            Field(description="Experience level filter (can select multiple)"),
        ] = ["mid_senior", "senior"],
        job_type: Annotated[
            list[Literal["full_time", "part_time", "contract", "temporary", "internship"]],
            Field(description="Employment type filter"),
        ] = ["full_time"],
        remote: Annotated[
            Literal["on_site", "remote", "hybrid", "any"],
            Field(description="Work arrangement preference"),
        ] = "any",
        easy_apply_only: Annotated[
            bool, Field(description="Only return Easy Apply listings")
        ] = False,
        max_results: Annotated[int, Field(ge=1, le=100)] = 25,
        ctx: Context = ...,
    ) -> dict:
        """
        Search LinkedIn for jobs matching the given criteria.

        Performs one search per keyword and merges deduplicated results.
        Returns lightweight job summaries; use get_job_detail for full info.
        Read-only — no confirmation needed.
        """
        lc = ctx.request_context.lifespan_context
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        try:
            await limiter.check("search")
        except RateLimitError as exc:
            raise ToolError(str(exc))

        all_jobs: list[dict] = []
        seen_ids: set[str] = set()

        for keyword in keywords:
            url = _build_job_search_url(
                keyword, location, date_posted,
                experience_level, job_type, remote, easy_apply_only,
            )
            try:
                await scraper.goto(url)
                await scraper.page.wait_for_timeout(2_000)

                # Scroll to load more results
                for _ in range(3):
                    await scraper.scroll_down(800)
                    await scraper.page.wait_for_timeout(1_000)

                cards = await scraper.extract_job_cards()
                for card in cards:
                    jid = card.get("linkedin_job_id", "")
                    if jid and jid not in seen_ids:
                        seen_ids.add(jid)
                        all_jobs.append(card)
                        if len(all_jobs) >= max_results:
                            break
            except (CaptchaDetectedError, AccountRestrictedError) as exc:
                lc["session"].suspend()
                raise ToolError(str(exc))
            except Exception as exc:
                logger.warning("search_jobs failed for keyword '%s': %s", keyword, exc)

            await limiter.human_delay(is_write_action=False)

            if len(all_jobs) >= max_results:
                break

        return {
            "status": "success",
            "total_found": len(all_jobs),
            "jobs": all_jobs[:max_results],
        }

    # ── get_job_detail ────────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_job_detail(
        job_id: Annotated[
            str, Field(description="LinkedIn job ID from search_jobs result")
        ],
        ctx: Context = ...,
    ) -> dict:
        """
        Fetch full details for a specific LinkedIn job listing.

        Returns title, company, full description, required skills, apply type,
        and applicant count. Read-only — no confirmation needed.
        """
        lc = ctx.request_context.lifespan_context
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        url = f"https://www.linkedin.com/jobs/view/{job_id}/"
        try:
            await scraper.goto(url)
            await scraper.page.wait_for_timeout(2_000)
            detail = await scraper.extract_job_detail()
            detail["linkedin_job_id"] = job_id
            detail["url"] = url
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Failed to load job {job_id}: {exc}")

        await limiter.human_delay()
        return {"status": "success", "job": detail}

    # ── get_job_tracker ───────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_job_tracker(
        status_filter: Annotated[
            Optional[
                Literal["applied", "interview", "offer", "rejected", "withdrawn"]
            ],
            Field(description="Filter by status, or omit for all applications"),
        ] = None,
        ctx: Context = ...,
    ) -> dict:
        """
        Return a dashboard of all tracked job applications.

        Highlights any applications with no response after 14 days.
        Read-only — no confirmation needed.
        """
        db = ctx.request_context.lifespan_context["db"]
        apps = await db.get_all_applications(status_filter=status_filter)

        now = datetime.utcnow()
        no_response: list[dict] = []
        for app in apps:
            if app.get("status") == "applied" and app.get("applied_at"):
                try:
                    applied = datetime.fromisoformat(
                        app["applied_at"].rstrip("Z")
                    )
                    days = (now - applied).days
                    if days >= 14:
                        no_response.append(
                            {
                                "job_id": app["linkedin_job_id"],
                                "title": app["title"],
                                "company": app["company"],
                                "days_since_apply": days,
                            }
                        )
                except Exception:
                    pass

        summary = {
            "total":     len(apps),
            "applied":   sum(1 for a in apps if a["status"] == "applied"),
            "interview": sum(1 for a in apps if a["status"] == "interview"),
            "offer":     sum(1 for a in apps if a["status"] == "offer"),
            "rejected":  sum(1 for a in apps if a["status"] == "rejected"),
            "no_response_14d": no_response,
        }
        return {"status": "success", "summary": summary, "applications": apps}

    # ── research_company ──────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": True})
    async def research_company(
        company_url: Annotated[
            str, Field(description="LinkedIn company page URL (https://linkedin.com/company/...)")
        ],
        ctx: Context = ...,
    ) -> dict:
        """
        Gather public information about a company before applying.

        Returns: name, industry, size, about, website, recent job count.
        Read-only — no confirmation needed.
        """
        lc = ctx.request_context.lifespan_context
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        try:
            await scraper.goto(company_url)
            await scraper.page.wait_for_timeout(2_000)
            info = await scraper.extract_company_info()
            info["company_url"] = company_url
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"Failed to research company: {exc}")

        await limiter.human_delay()
        return {"status": "success", "company": info}

    # ── easy_apply ────────────────────────────────────────────────────────────

    @mcp.tool(annotations={"destructiveHint": True, "readOnlyHint": False})
    async def easy_apply(
        job_id: Annotated[
            str, Field(description="LinkedIn job ID to apply to")
        ],
        phone: Annotated[
            str, Field(description="Phone number for the application form")
        ],
        years_of_experience: Annotated[
            int, Field(ge=0, description="Years of relevant experience to declare")
        ],
        cover_letter: Annotated[
            Optional[str],
            Field(description="Cover letter text (max 2000 chars). Omit to skip."),
        ] = None,
        custom_answers: Annotated[
            Optional[dict[str, str]],
            Field(
                description=(
                    "Answers to custom form questions as "
                    "{question_label: answer}. Inspect the preview first."
                )
            ),
        ] = None,
        confirm: Annotated[
            bool,
            Field(
                description=(
                    "Set to True to actually submit. "
                    "Always call with confirm=False first to see the preview."
                )
            ),
        ] = False,
        ctx: Context = ...,
    ) -> dict:
        """
        Apply to a LinkedIn Easy Apply job.

        IMPORTANT: Call with confirm=False first to preview the form fields
        and required answers. Then call with confirm=True to submit.

        Never fabricate skills or experience. Use only accurate information.
        Automatically skips if already applied (checked in local DB).
        Rate limit: 10 applications per day.
        """
        lc = ctx.request_context.lifespan_context
        db = lc["db"]
        scraper = lc["scraper"]
        limiter = lc["limiter"]

        # Always check for duplicate application
        if await db.is_already_applied(job_id):
            raise ToolError(
                f"Already applied to job {job_id} according to local records. "
                "Use get_job_tracker to see the application status."
            )

        # Load job detail for the preview
        url = f"https://www.linkedin.com/jobs/view/{job_id}/"
        try:
            await scraper.goto(url)
            await scraper.page.wait_for_timeout(2_000)
            detail = await scraper.extract_job_detail()
        except Exception as exc:
            raise ToolError(f"Could not load job {job_id}: {exc}")

        if detail.get("apply_type") != "easy_apply":
            raise ToolError(
                f"Job {job_id} does not support Easy Apply. "
                f"Apply externally at: {detail.get('apply_url', url)}"
            )

        # Open Easy Apply modal to inspect form fields
        try:
            if not await scraper.element_exists("button.jobs-apply-button"):
                raise ToolError("Easy Apply button not found on this job page.")
            await scraper.click("button.jobs-apply-button")
            await scraper.page.wait_for_timeout(1_500)
            form_fields = await scraper.extract_easy_apply_fields()
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError(f"Could not open Easy Apply form: {exc}")

        preview = {
            "status": "preview",
            "action": "easy_apply",
            "job_id": job_id,
            "title": detail.get("title", ""),
            "company": detail.get("company", ""),
            "location": detail.get("location", ""),
            "requires_cover_letter": await scraper.requires_cover_letter(),
            "form_fields": form_fields,
            "provided_answers": {
                "phone": phone,
                "years_of_experience": years_of_experience,
                **(custom_answers or {}),
            },
            "cover_letter_provided": cover_letter is not None,
            "warning": (
                "This is a PREVIEW. Set confirm=True to submit. "
                "Review form_fields and fill any missing custom_answers."
            ),
        }

        if not confirm:
            # Close the modal without submitting
            try:
                await scraper.click("button[aria-label='Dismiss']")
            except Exception:
                pass
            return preview

        # ── Execute ──────────────────────────────────────────────────────────
        try:
            await limiter.check("job_apply")
        except RateLimitError as exc:
            # Close the modal
            try:
                await scraper.click("button[aria-label='Dismiss']")
            except Exception:
                pass
            raise ToolError(str(exc))

        answers = {
            "phoneNumber": phone,
            "yearsOfExperience": str(years_of_experience),
            **(custom_answers or {}),
        }

        try:
            await scraper.submit_easy_apply(answers, cover_letter)
            await scraper.page.wait_for_timeout(2_000)
        except (CaptchaDetectedError, AccountRestrictedError) as exc:
            lc["session"].suspend()
            raise ToolError(str(exc))
        except Exception as exc:
            await db.log_action(
                "job_apply", url, detail.get("company", ""),
                payload={"job_id": job_id},
                result={"error": str(exc)},
                status="failed",
            )
            raise ToolError(f"Easy Apply submission failed: {exc}")

        # Persist
        await db.upsert_job(
            {
                "linkedin_job_id": job_id,
                **detail,
                "url": url,
            }
        )
        await db.mark_applied(job_id, cover_letter or "", answers)
        await db.log_action(
            "job_apply", url, detail.get("company", ""),
            payload={"job_id": job_id},
            result={"applied": True},
        )
        await limiter.human_delay(is_write_action=True)

        return {
            "status": "success",
            "action": "easy_apply",
            "job_id": job_id,
            "title": detail.get("title", ""),
            "company": detail.get("company", ""),
            "message": "Application submitted successfully.",
        }

    # ── update_job_status ─────────────────────────────────────────────────────

    @mcp.tool(annotations={"readOnlyHint": False})
    async def update_job_status(
        job_id: Annotated[
            str, Field(description="LinkedIn job ID to update")
        ],
        status: Literal["applied", "interview", "offer", "rejected", "withdrawn"],
        notes: Annotated[str, Field(description="Optional notes about this status change")] = "",
        ctx: Context = ...,
    ) -> dict:
        """
        Update the local tracking status of a job application.

        Writes only to the local SQLite database — no LinkedIn interaction.
        No confirmation required (local-only, reversible).

        Valid statuses: applied, interview, offer, rejected, withdrawn.
        """
        db = ctx.request_context.lifespan_context["db"]
        await db.update_job_status(job_id, status, notes)
        return {
            "status": "success",
            "job_id": job_id,
            "new_status": status,
            "notes": notes,
        }
