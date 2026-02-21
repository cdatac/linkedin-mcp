"""
Unit tests for RateLimiter.
"""
import pytest
from linkedin_mcp.core.exceptions import RateLimitError


@pytest.mark.asyncio
async def test_check_passes_under_limit(limiter):
    count, limit = await limiter.check("connection_request")
    assert count == 0
    assert limit == 20  # default from settings


@pytest.mark.asyncio
async def test_check_raises_at_limit(db, limiter):
    """Simulate reaching the daily connection_request limit."""
    # Insert 20 completed connection_request rows for today
    for i in range(20):
        await db.log_action("connection_request", f"url_{i}", f"Person {i}")

    with pytest.raises(RateLimitError) as exc_info:
        await limiter.check("connection_request")

    err = exc_info.value
    assert err.action_type == "connection_request"
    assert err.current == 20
    assert err.limit == 20
    assert "Try again tomorrow" in str(err)


@pytest.mark.asyncio
async def test_check_allows_at_limit_minus_one(db, limiter):
    """19 actions should still allow one more."""
    for i in range(19):
        await db.log_action("connection_request", f"url_{i}", f"Person {i}")

    count, limit = await limiter.check("connection_request")
    assert count == 19
    assert limit == 20


@pytest.mark.asyncio
async def test_failed_actions_not_counted(db, limiter):
    """Failed actions should not count against the limit."""
    for i in range(20):
        await db.log_action("connection_request", "", "", status="failed")

    # Should still pass because all were 'failed'
    count, limit = await limiter.check("connection_request")
    assert count == 0


@pytest.mark.asyncio
async def test_different_action_types_independent(db, limiter):
    """Rate limits for different action types are independent."""
    for i in range(20):
        await db.log_action("connection_request", "", "")

    # send_message limit is 50, should still pass
    count, limit = await limiter.check("send_message")
    assert count == 0
    assert limit == 50


@pytest.mark.asyncio
async def test_status_returns_all_actions(db, limiter):
    await db.log_action("send_message", "", "")
    await db.log_action("send_message", "", "")

    status = await limiter.status()
    assert "send_message" in status
    assert status["send_message"]["used"] == 2
    assert status["send_message"]["limit"] == 50
    assert status["send_message"]["remaining"] == 48


@pytest.mark.asyncio
async def test_human_delay_does_not_raise(limiter):
    """human_delay should complete without errors (just check no exception)."""
    import asyncio

    # Patch asyncio.sleep so tests don't actually wait
    original_sleep = asyncio.sleep

    async def fast_sleep(duration):
        pass  # no-op in tests

    asyncio.sleep = fast_sleep
    try:
        await limiter.human_delay(is_write_action=False)
        await limiter.human_delay(is_write_action=True)
    finally:
        asyncio.sleep = original_sleep
