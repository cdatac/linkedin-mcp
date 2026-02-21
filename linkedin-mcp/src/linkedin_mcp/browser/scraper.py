"""
LinkedIn page scraper — all CSS selectors and extraction logic live here.

Design principle:
    LinkedIn frequently updates its DOM. By centralising ALL selectors in
    this single file, a DOM change requires editing only one place.
    Tool code never contains selector strings.

All methods are async and wrap a Playwright Page instance.
"""
import logging
from typing import Optional

from playwright.async_api import Page, TimeoutError as PlaywrightTimeout

logger = logging.getLogger(__name__)

# ── Selector constants ─────────────────────────────────────────────────────────
# Group by page type so related selectors stay together.

# Job search results page
SEL_JOB_CARD             = ".job-card-container"
SEL_JOB_CARD_ID          = "data-job-id"          # attribute
SEL_JOB_CARD_TITLE       = ".job-card-list__title"
SEL_JOB_CARD_COMPANY     = ".job-card-container__company-name"
SEL_JOB_CARD_LOCATION    = ".job-card-container__metadata-item"
SEL_JOB_CARD_APPLY_TYPE  = ".job-card-container__apply-method"

# Job detail page
SEL_JOB_TITLE            = "h1.top-card-layout__title"
SEL_JOB_COMPANY_LINK     = "a.topcard__org-name-link"
SEL_JOB_LOCATION         = "span.topcard__flavor--bullet"
SEL_JOB_APPLICANT_COUNT  = "span.num-applicants__caption"
SEL_JOB_POSTED_AT        = "span.posted-time-ago__text"
SEL_JOB_DESCRIPTION      = "div.show-more-less-html__markup"
SEL_JOB_EASY_APPLY_BTN   = "button.jobs-apply-button"
SEL_JOB_EXTERNAL_APPLY   = "a.apply-button"
SEL_JOB_SKILLS           = "li.job-details-skill-match-status-list__unmatched-skill"

# Profile page
SEL_PROFILE_NAME         = "h1.top-card-layout__title"
SEL_PROFILE_HEADLINE     = "h2.top-card-layout__headline"
SEL_PROFILE_LOCATION     = ".top-card-layout__first-subline"
SEL_PROFILE_ABOUT        = "div.summary"
SEL_PROFILE_SKILLS       = "span.skill-category-entity__name"

# People search results
SEL_PEOPLE_CARD          = ".reusable-search__result-container"
SEL_PEOPLE_NAME          = ".actor-name"
SEL_PEOPLE_HEADLINE      = ".subline-level-1"
SEL_PEOPLE_LOCATION      = ".subline-level-2"
SEL_PEOPLE_LINK          = "a.app-aware-link"

# Easy Apply form
SEL_EASY_APPLY_CONTENT   = "div.jobs-easy-apply-content"
SEL_EASY_APPLY_NEXT      = "button[aria-label='Continue to next step']"
SEL_EASY_APPLY_SUBMIT    = "button[aria-label='Submit application']"
SEL_EASY_APPLY_DISMISS   = "button[aria-label='Dismiss']"
SEL_COVER_LETTER_FIELD   = "textarea[name*='cover'], div[data-field='cover_letter'] textarea"

# Messaging
SEL_CONVERSATION_ITEM    = ".msg-conversation-listitem"
SEL_CONV_PARTICIPANT     = ".msg-conversation-listitem__participant-names"
SEL_CONV_SNIPPET         = ".msg-conversation-listitem__message-snippet"
SEL_CONV_TIMESTAMP       = ".msg-conversation-listitem__time-stamp"
SEL_MSG_COMPOSE          = ".msg-form__contenteditable"
SEL_MSG_SEND_BTN         = ".msg-form__send-button"

# Connections page
SEL_CONNECTION_CARD      = ".mn-connection-card"
SEL_CONNECTION_NAME      = ".mn-connection-card__name"
SEL_CONNECTION_HEADLINE  = ".mn-connection-card__occupation"
SEL_CONNECTION_LINK      = "a.mn-connection-card__link"

# Feed
SEL_FEED_POST            = ".feed-shared-update-v2"
SEL_POST_AUTHOR          = ".update-components-actor__name"
SEL_POST_TEXT            = ".feed-shared-update-v2__description"
SEL_POST_LIKE_BTN        = "button[aria-label*='Like']"
SEL_POST_COMMENT_BTN     = "button[aria-label*='Comment']"
SEL_POST_SAVE_BTN        = "button[aria-label*='Save']"
SEL_POST_LIKE_COUNT      = ".social-details-social-counts__reactions-count"
SEL_POST_COMMENT_COUNT   = ".social-details-social-counts__comments"

# Company page
SEL_COMPANY_NAME         = "h1.org-top-card-summary__title"
SEL_COMPANY_INDUSTRY     = "span.org-top-card-summary__industry"
SEL_COMPANY_SIZE         = ".org-top-card-summary-info-list__info-item"
SEL_COMPANY_ABOUT        = "p.org-about-module__description"
SEL_COMPANY_WEBSITE      = "a.org-about-module__website"

# Send connection
SEL_CONNECT_BTN          = "button[aria-label*='Connect']"
SEL_CONNECT_NOTE_BTN     = "button[aria-label='Add a note']"
SEL_CONNECT_NOTE_FIELD   = "textarea[name='message']"
SEL_CONNECT_SEND_BTN     = "button[aria-label='Send now']"
SEL_CONNECT_SEND_W_NOTE  = "button[aria-label='Send invitation']"


class LinkedInScraper:
    """
    Playwright Page wrapper with LinkedIn-aware helpers.

    One instance is created per server lifespan and shared via context dict.
    """

    def __init__(self, page: Page) -> None:
        self.page = page

    # ── Navigation ────────────────────────────────────────────────────────────

    async def goto(self, url: str, timeout: int = 30_000) -> None:
        await self.page.goto(url, wait_until="domcontentloaded", timeout=timeout)

    async def scroll_down(self, pixels: int = 800) -> None:
        await self.page.evaluate(f"window.scrollBy(0, {pixels})")

    async def scroll_to_bottom(self) -> None:
        await self.page.evaluate(
            "window.scrollTo(0, document.body.scrollHeight)"
        )

    # ── Generic extraction helpers ────────────────────────────────────────────

    async def text(self, selector: str, default: str = "") -> str:
        """Return inner text of the first matching element, stripped."""
        try:
            el = self.page.locator(selector).first
            return (await el.inner_text(timeout=3_000)).strip()
        except Exception:
            return default

    async def attr(self, selector: str, attribute: str, default: str = "") -> str:
        """Return an attribute value of the first matching element."""
        try:
            el = self.page.locator(selector).first
            val = await el.get_attribute(attribute, timeout=3_000)
            return (val or default).strip()
        except Exception:
            return default

    async def texts(self, selector: str) -> list[str]:
        """Return inner text of all matching elements."""
        els = self.page.locator(selector)
        count = await els.count()
        result = []
        for i in range(count):
            try:
                result.append((await els.nth(i).inner_text()).strip())
            except Exception:
                continue
        return result

    async def element_exists(self, selector: str, timeout: int = 2_000) -> bool:
        """Return True if at least one matching element is visible."""
        try:
            await self.page.wait_for_selector(selector, timeout=timeout, state="visible")
            return True
        except PlaywrightTimeout:
            return False
        except Exception:
            return False

    async def click(self, selector: str, timeout: int = 5_000) -> None:
        await self.page.locator(selector).first.click(timeout=timeout)

    async def fill(self, selector: str, text: str) -> None:
        await self.page.locator(selector).first.fill(text)

    async def select_option(self, selector: str, value: str) -> None:
        await self.page.locator(selector).first.select_option(value)

    # ── Job search results ────────────────────────────────────────────────────

    async def extract_job_cards(self) -> list[dict]:
        """
        Extract job listing cards from the current search results page.
        Returns lightweight dicts (title, company, location, ID).
        """
        cards = self.page.locator(SEL_JOB_CARD)
        count = await cards.count()
        results: list[dict] = []

        for i in range(count):
            card = cards.nth(i)
            try:
                job_id = await card.get_attribute(SEL_JOB_CARD_ID) or ""
                title = await card.locator(SEL_JOB_CARD_TITLE).first.inner_text()
                company = await card.locator(SEL_JOB_CARD_COMPANY).first.inner_text()
                location_els = card.locator(SEL_JOB_CARD_LOCATION)
                location = (
                    (await location_els.first.inner_text()).strip()
                    if await location_els.count() > 0
                    else ""
                )
                apply_els = card.locator(SEL_JOB_CARD_APPLY_TYPE)
                apply_type_text = (
                    (await apply_els.first.inner_text()).strip().lower()
                    if await apply_els.count() > 0
                    else ""
                )
                apply_type = "easy_apply" if "easy" in apply_type_text else "external"

                results.append(
                    {
                        "linkedin_job_id": job_id.strip(),
                        "title": title.strip(),
                        "company": company.strip(),
                        "location": location,
                        "apply_type": apply_type,
                        "url": f"https://www.linkedin.com/jobs/view/{job_id.strip()}/",
                    }
                )
            except Exception as exc:
                logger.debug("Skipping job card %d: %s", i, exc)
                continue

        return results

    # ── Job detail page ───────────────────────────────────────────────────────

    async def extract_job_detail(self) -> dict:
        """Extract full job detail from a /jobs/view/{id}/ page."""
        apply_type = await self._detect_apply_type()
        apply_url = (
            await self.attr(SEL_JOB_EXTERNAL_APPLY, "href")
            if apply_type == "external"
            else ""
        )
        return {
            "title":           await self.text(SEL_JOB_TITLE),
            "company":         await self.text(SEL_JOB_COMPANY_LINK),
            "company_url":     await self.attr(SEL_JOB_COMPANY_LINK, "href"),
            "location":        await self.text(SEL_JOB_LOCATION),
            "applicant_count": await self._parse_applicant_count(),
            "posted_at":       await self.text(SEL_JOB_POSTED_AT),
            "description":     await self.text(SEL_JOB_DESCRIPTION),
            "apply_type":      apply_type,
            "apply_url":       apply_url,
            "required_skills": await self.texts(SEL_JOB_SKILLS),
        }

    async def _detect_apply_type(self) -> str:
        btn_text = await self.text(SEL_JOB_EASY_APPLY_BTN, "")
        if "easy apply" in btn_text.lower():
            return "easy_apply"
        return "external"

    async def _parse_applicant_count(self) -> int:
        raw = await self.text(SEL_JOB_APPLICANT_COUNT)
        # e.g. "47 applicants", "Over 200 applicants"
        import re
        m = re.search(r"(\d[\d,]*)", raw.replace(",", ""))
        return int(m.group(1)) if m else 0

    # ── Easy Apply form ───────────────────────────────────────────────────────

    async def extract_easy_apply_fields(self) -> list[dict]:
        """
        Inspect the Easy Apply modal and return all visible form fields.
        Each field: {key, label, field_type, required, options}
        """
        fields: list[dict] = []
        form = self.page.locator(SEL_EASY_APPLY_CONTENT)
        inputs = form.locator("input, select, textarea")
        count = await inputs.count()

        for i in range(count):
            el = inputs.nth(i)
            try:
                tag = await el.evaluate("e => e.tagName.toLowerCase()")
                field_type = (
                    tag if tag in ("select", "textarea")
                    else (await el.get_attribute("type") or "text")
                )
                fields.append(
                    {
                        "key":        await el.get_attribute("name") or f"field_{i}",
                        "label":      await self._get_label_for_input(el),
                        "field_type": field_type,
                        "required":   bool(await el.get_attribute("required")),
                        "options":    (
                            await el.evaluate(
                                "el => Array.from(el.options).map(o => o.text)"
                            )
                            if tag == "select"
                            else []
                        ),
                    }
                )
            except Exception as exc:
                logger.debug("Skipping form field %d: %s", i, exc)
                continue

        return fields

    async def _get_label_for_input(self, locator) -> str:
        try:
            el_id = await locator.get_attribute("id")
            if el_id:
                label = self.page.locator(f"label[for='{el_id}']").first
                return (await label.inner_text(timeout=1_000)).strip()
        except Exception:
            pass
        return ""

    async def requires_cover_letter(self) -> bool:
        return await self.element_exists(SEL_COVER_LETTER_FIELD)

    async def submit_easy_apply(
        self,
        answers: dict[str, str],
        cover_letter: Optional[str] = None,
    ) -> None:
        """
        Fill all form fields and click through multi-step Easy Apply form.
        Should only be called after explicit user confirmation.
        """
        # Fill basic fields
        for key, value in answers.items():
            if value:
                try:
                    field = self.page.locator(f"[name='{key}']").first
                    tag = await field.evaluate("e => e.tagName.toLowerCase()")
                    if tag == "select":
                        await field.select_option(label=value)
                    else:
                        await field.fill(value)
                except Exception as exc:
                    logger.warning("Could not fill field '%s': %s", key, exc)

        # Cover letter
        if cover_letter and await self.requires_cover_letter():
            await self.fill(SEL_COVER_LETTER_FIELD, cover_letter)

        # Multi-step: click "Next" until "Submit" appears
        for _ in range(10):  # safety limit
            if await self.element_exists(SEL_EASY_APPLY_NEXT, timeout=2_000):
                await self.click(SEL_EASY_APPLY_NEXT)
                await self.page.wait_for_load_state("domcontentloaded")
            elif await self.element_exists(SEL_EASY_APPLY_SUBMIT, timeout=2_000):
                await self.click(SEL_EASY_APPLY_SUBMIT)
                return
            else:
                break

    # ── Profile page ──────────────────────────────────────────────────────────

    async def extract_profile(self) -> dict:
        """Extract profile data from a /in/{slug}/ page."""
        return {
            "name":     await self.text(SEL_PROFILE_NAME),
            "headline": await self.text(SEL_PROFILE_HEADLINE),
            "location": await self.text(SEL_PROFILE_LOCATION),
            "about":    await self.text(SEL_PROFILE_ABOUT),
            "skills":   await self.texts(SEL_PROFILE_SKILLS),
        }

    # ── People search ─────────────────────────────────────────────────────────

    async def extract_people_cards(self) -> list[dict]:
        """Extract profile cards from a people search results page."""
        cards = self.page.locator(SEL_PEOPLE_CARD)
        count = await cards.count()
        results: list[dict] = []

        for i in range(count):
            card = cards.nth(i)
            try:
                link_el = card.locator(SEL_PEOPLE_LINK).first
                profile_url = await link_el.get_attribute("href") or ""
                # Normalise to canonical profile URL
                if "linkedin.com/in/" in profile_url:
                    profile_url = profile_url.split("?")[0]

                results.append(
                    {
                        "name":        (await card.locator(SEL_PEOPLE_NAME).first.inner_text()).strip(),
                        "headline":    (await card.locator(SEL_PEOPLE_HEADLINE).first.inner_text()).strip()
                                       if await card.locator(SEL_PEOPLE_HEADLINE).count() > 0
                                       else "",
                        "location":    (await card.locator(SEL_PEOPLE_LOCATION).first.inner_text()).strip()
                                       if await card.locator(SEL_PEOPLE_LOCATION).count() > 0
                                       else "",
                        "profile_url": profile_url,
                    }
                )
            except Exception as exc:
                logger.debug("Skipping people card %d: %s", i, exc)
                continue

        return results

    # ── Connection request ────────────────────────────────────────────────────

    async def send_connection(self, message: str = "") -> bool:
        """
        Click Connect on the current profile page and optionally add a note.
        Returns True on success, False if the button was not found.
        """
        if not await self.element_exists(SEL_CONNECT_BTN):
            return False

        await self.click(SEL_CONNECT_BTN)
        await self.page.wait_for_timeout(1_000)

        if message:
            if await self.element_exists(SEL_CONNECT_NOTE_BTN, timeout=3_000):
                await self.click(SEL_CONNECT_NOTE_BTN)
                await self.page.wait_for_timeout(500)
                await self.fill(SEL_CONNECT_NOTE_FIELD, message[:300])
                await self.page.wait_for_timeout(500)
                await self.click(SEL_CONNECT_SEND_W_NOTE)
            else:
                await self.click(SEL_CONNECT_SEND_BTN)
        else:
            await self.click(SEL_CONNECT_SEND_BTN)

        return True

    # ── Messaging ─────────────────────────────────────────────────────────────

    async def extract_conversations(self, max_results: int = 10) -> list[dict]:
        """Extract recent conversation summaries from the messaging page."""
        await self.goto("https://www.linkedin.com/messaging/")
        items = self.page.locator(SEL_CONVERSATION_ITEM)
        count = min(await items.count(), max_results)
        results: list[dict] = []

        for i in range(count):
            item = items.nth(i)
            try:
                link_el = item.locator("a").first
                href = await link_el.get_attribute("href") or ""
                results.append(
                    {
                        "participant": (await item.locator(SEL_CONV_PARTICIPANT).first.inner_text()).strip()
                                        if await item.locator(SEL_CONV_PARTICIPANT).count() > 0
                                        else "",
                        "snippet":    (await item.locator(SEL_CONV_SNIPPET).first.inner_text()).strip()
                                      if await item.locator(SEL_CONV_SNIPPET).count() > 0
                                      else "",
                        "timestamp":  (await item.locator(SEL_CONV_TIMESTAMP).first.inner_text()).strip()
                                      if await item.locator(SEL_CONV_TIMESTAMP).count() > 0
                                      else "",
                        "thread_url": f"https://www.linkedin.com{href}" if href.startswith("/") else href,
                    }
                )
            except Exception as exc:
                logger.debug("Skipping conversation %d: %s", i, exc)
                continue

        return results

    # ── Feed ─────────────────────────────────────────────────────────────────

    async def extract_feed_posts(self, max_posts: int = 10) -> list[dict]:
        """Extract recent posts from the LinkedIn feed."""
        await self.goto("https://www.linkedin.com/feed/")
        await self.page.wait_for_timeout(2_000)

        posts = self.page.locator(SEL_FEED_POST)
        count = min(await posts.count(), max_posts)
        results: list[dict] = []

        for i in range(count):
            post = posts.nth(i)
            try:
                # Try to get a stable post URL
                share_btn = post.locator("button[aria-label*='share']").first
                post_url = ""
                try:
                    data_id = await post.get_attribute("data-urn") or ""
                    if data_id:
                        post_url = f"https://www.linkedin.com/feed/update/{data_id}/"
                except Exception:
                    pass

                like_count_text = (
                    await post.locator(SEL_POST_LIKE_COUNT).first.inner_text()
                    if await post.locator(SEL_POST_LIKE_COUNT).count() > 0
                    else "0"
                )
                comment_count_text = (
                    await post.locator(SEL_POST_COMMENT_COUNT).first.inner_text()
                    if await post.locator(SEL_POST_COMMENT_COUNT).count() > 0
                    else "0"
                )

                results.append(
                    {
                        "author":        (await post.locator(SEL_POST_AUTHOR).first.inner_text()).strip()
                                         if await post.locator(SEL_POST_AUTHOR).count() > 0
                                         else "",
                        "text_snippet":  (await post.locator(SEL_POST_TEXT).first.inner_text()).strip()[:300]
                                         if await post.locator(SEL_POST_TEXT).count() > 0
                                         else "",
                        "post_url":      post_url,
                        "like_count":    like_count_text.strip(),
                        "comment_count": comment_count_text.strip(),
                    }
                )
            except Exception as exc:
                logger.debug("Skipping feed post %d: %s", i, exc)
                continue

        return results

    # ── Connections list ──────────────────────────────────────────────────────

    async def extract_connections(self, max_results: int = 50) -> list[dict]:
        """Extract connections from the My Network page."""
        await self.goto("https://www.linkedin.com/mynetwork/invite-connect/connections/")
        await self.page.wait_for_timeout(2_000)

        cards = self.page.locator(SEL_CONNECTION_CARD)
        count = min(await cards.count(), max_results)
        results: list[dict] = []

        for i in range(count):
            card = cards.nth(i)
            try:
                link_el = card.locator(SEL_CONNECTION_LINK).first
                href = await link_el.get_attribute("href") or ""
                results.append(
                    {
                        "name":        (await card.locator(SEL_CONNECTION_NAME).first.inner_text()).strip()
                                       if await card.locator(SEL_CONNECTION_NAME).count() > 0
                                       else "",
                        "headline":    (await card.locator(SEL_CONNECTION_HEADLINE).first.inner_text()).strip()
                                       if await card.locator(SEL_CONNECTION_HEADLINE).count() > 0
                                       else "",
                        "profile_url": href.split("?")[0] if "linkedin.com/in/" in href else href,
                    }
                )
            except Exception as exc:
                logger.debug("Skipping connection %d: %s", i, exc)
                continue

        return results

    # ── Company page ──────────────────────────────────────────────────────────

    async def extract_company_info(self) -> dict:
        """Extract company information from a /company/{slug}/ page."""
        return {
            "name":       await self.text(SEL_COMPANY_NAME),
            "industry":   await self.text(SEL_COMPANY_INDUSTRY),
            "size":       await self.text(SEL_COMPANY_SIZE),
            "about":      await self.text(SEL_COMPANY_ABOUT),
            "website":    await self.attr(SEL_COMPANY_WEBSITE, "href"),
        }
