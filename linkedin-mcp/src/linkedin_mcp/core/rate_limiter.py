"""
Rate limiter backed by the SQLite action_log table.

Design:
- check()  → reads current count; raises RateLimitError if at/over limit.
             Does NOT write anything (pure read).
- human_delay() → async sleep with randomized duration to mimic human pace.

The write side (logging a completed action) is handled by
Database.log_action() AFTER the LinkedIn operation succeeds.
This means failed browser operations do not consume the daily allowance.
"""
import asyncio
import random

from linkedin_mcp.core.config import settings
from linkedin_mcp.core.exceptions import RateLimitError
from linkedin_mcp.db.database import Database


class RateLimiter:
    """
    Enforces per-action daily limits defined in Settings.
    One instance is created in the FastMCP lifespan and shared across tools.
    """

    def __init__(self, db: Database):
        self._db = db

    # ── Public API ────────────────────────────────────────────────────────────

    async def check(self, action_type: str) -> tuple[int, int]:
        """
        Read today's count for action_type and compare to the configured limit.

        Returns:
            (current_count, daily_limit) — for informational use by callers.

        Raises:
            RateLimitError: if current_count >= daily_limit.
        """
        limit = settings.rate_limits.get(action_type, 10)
        count = await self._db.get_daily_count(action_type)
        if count >= limit:
            raise RateLimitError(action_type, count, limit)
        return count, limit

    async def human_delay(self, is_write_action: bool = False) -> None:
        """
        Sleep for a randomized, human-like interval.

        Write actions (send_message, easy_apply, etc.) get a longer pause
        to reduce the chance of LinkedIn detecting automation patterns.

        Args:
            is_write_action: True for state-changing LinkedIn operations.
        """
        if is_write_action:
            delay = random.uniform(
                settings.delay_after_write_min,
                settings.delay_after_write_max,
            )
        else:
            delay = random.uniform(settings.delay_min, settings.delay_max)
        await asyncio.sleep(delay)

    async def status(self) -> dict[str, dict]:
        """
        Return current usage for all tracked action types.
        Useful for the linkedin://rate-limits resource.

        Returns:
            {action_type: {used: int, limit: int, remaining: int}}
        """
        result = {}
        for action_type, limit in settings.rate_limits.items():
            used = await self._db.get_daily_count(action_type)
            result[action_type] = {
                "used": used,
                "limit": limit,
                "remaining": max(0, limit - used),
            }
        return result
