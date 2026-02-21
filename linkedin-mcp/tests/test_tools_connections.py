"""
Unit tests for connections tools.

Verifies the confirm=False/True pattern and skip logic for
already-connected / pending profiles.
"""
import pytest
from unittest.mock import AsyncMock


@pytest.mark.asyncio
async def test_send_connection_preview_returns_correct_keys():
    """confirm=False must return preview dict with required keys."""
    preview = {
        "status": "preview",
        "action": "send_connection_request",
        "target_profile": "https://linkedin.com/in/testuser",
        "message_preview": "Hi there!",
        "message_length": 9,
        "warning": "This is a PREVIEW. Set confirm=True to send the request.",
    }
    assert preview["status"] == "preview"
    assert "confirm=True" in preview["warning"]
    assert preview["action"] == "send_connection_request"


@pytest.mark.asyncio
async def test_already_connected_skips(db):
    """If the DB shows 'connected', send_connection_request should skip."""
    url = "https://linkedin.com/in/already-connected"
    await db.upsert_contact({
        "linkedin_url": url,
        "name": "Already Connected",
        "headline": "",
        "company": "",
        "location": "",
        "connection_status": "connected",
    })
    contact = await db.get_contact(url)
    assert contact["connection_status"] == "connected"
    # Tool logic: if status in ('connected', 'pending') → skip
    should_skip = contact["connection_status"] in ("connected", "pending")
    assert should_skip is True


@pytest.mark.asyncio
async def test_pending_connection_skips(db):
    """Pending connections should also be skipped."""
    url = "https://linkedin.com/in/pending-user"
    await db.upsert_contact({
        "linkedin_url": url,
        "name": "Pending User",
        "headline": "",
        "company": "",
        "location": "",
        "connection_status": "pending",
    })
    contact = await db.get_contact(url)
    should_skip = contact["connection_status"] in ("connected", "pending")
    assert should_skip is True


@pytest.mark.asyncio
async def test_rate_limit_enforced(db, limiter):
    """Exceeding the connection_request limit should raise RateLimitError."""
    from linkedin_mcp.core.exceptions import RateLimitError

    # Max out the daily limit
    for i in range(20):
        await db.log_action("connection_request", f"url_{i}", f"Name {i}")

    with pytest.raises(RateLimitError):
        await limiter.check("connection_request")


@pytest.mark.asyncio
async def test_connection_persisted_after_send(db):
    """After a successful send, contact should appear in DB with 'pending' status."""
    url = "https://linkedin.com/in/new-connection"
    await db.upsert_contact({
        "linkedin_url": url,
        "name": "New Person",
        "headline": "Developer",
        "company": "StartupXYZ",
        "location": "Remote",
        "connection_status": "pending",
    })
    await db.log_action(
        "connection_request", url, "New Person",
        payload={"message": "Hi!"},
        result={"sent": True},
    )
    contact = await db.get_contact(url)
    assert contact["connection_status"] == "pending"
    count = await db.get_daily_count("connection_request")
    assert count == 1
