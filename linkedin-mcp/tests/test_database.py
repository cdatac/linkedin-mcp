"""
Unit tests for Database class.
Uses in-memory SQLite — no disk I/O.
"""
import pytest


@pytest.mark.asyncio
async def test_get_daily_count_empty(db):
    count = await db.get_daily_count("connection_request")
    assert count == 0


@pytest.mark.asyncio
async def test_log_action_increments_count(db):
    await db.log_action("connection_request", "https://linkedin.com/in/foo", "Foo Bar")
    count = await db.get_daily_count("connection_request")
    assert count == 1


@pytest.mark.asyncio
async def test_log_action_failed_does_not_count(db):
    await db.log_action(
        "connection_request", "https://linkedin.com/in/foo", "Foo Bar",
        status="failed"
    )
    count = await db.get_daily_count("connection_request")
    assert count == 0  # failed actions don't count against the rate limit


@pytest.mark.asyncio
async def test_multiple_action_types_counted_separately(db):
    await db.log_action("connection_request", "", "")
    await db.log_action("send_message", "", "")
    await db.log_action("send_message", "", "")

    assert await db.get_daily_count("connection_request") == 1
    assert await db.get_daily_count("send_message") == 2


@pytest.mark.asyncio
async def test_upsert_contact_and_get(db):
    data = {
        "linkedin_url": "https://linkedin.com/in/testuser",
        "name": "Test User",
        "headline": "Engineer",
        "company": "Acme",
        "location": "Istanbul",
        "connection_status": "connected",
    }
    await db.upsert_contact(data)
    contact = await db.get_contact("https://linkedin.com/in/testuser")
    assert contact is not None
    assert contact["name"] == "Test User"
    assert contact["connection_status"] == "connected"


@pytest.mark.asyncio
async def test_upsert_contact_updates_existing(db):
    url = "https://linkedin.com/in/testuser"
    await db.upsert_contact({
        "linkedin_url": url, "name": "Old Name", "headline": "",
        "company": "", "location": "", "connection_status": "none",
    })
    await db.upsert_contact({
        "linkedin_url": url, "name": "New Name", "headline": "",
        "company": "", "location": "", "connection_status": "pending",
    })
    contact = await db.get_contact(url)
    assert contact["name"] == "New Name"
    assert contact["connection_status"] == "pending"


@pytest.mark.asyncio
async def test_get_contact_not_found(db):
    result = await db.get_contact("https://linkedin.com/in/nobody")
    assert result is None


@pytest.mark.asyncio
async def test_update_last_messaged(db):
    url = "https://linkedin.com/in/testuser"
    await db.upsert_contact({
        "linkedin_url": url, "name": "Test", "headline": "",
        "company": "", "location": "", "connection_status": "connected",
    })
    await db.update_last_messaged(url)
    contact = await db.get_contact(url)
    assert contact["last_messaged_at"] is not None


@pytest.mark.asyncio
async def test_is_already_applied_false_for_unknown(db):
    result = await db.is_already_applied("99999999")
    assert result is False


@pytest.mark.asyncio
async def test_upsert_and_mark_applied(db):
    job_id = "12345678"
    await db.upsert_job({
        "linkedin_job_id": job_id,
        "title": "Python Developer",
        "company": "TechCorp",
        "company_url": "",
        "location": "Istanbul",
        "remote_type": "hybrid",
        "url": f"https://linkedin.com/jobs/view/{job_id}/",
        "apply_url": "",
        "apply_type": "easy_apply",
        "description": "Test job",
        "required_skills": ["Python", "FastAPI"],
        "preferred_skills": [],
        "experience_level": "mid_senior",
        "salary_range": "",
        "applicant_count": 42,
        "posted_at": "2024-02-20",
        "match_score": 88.5,
        "match_breakdown": {},
    })

    assert not await db.is_already_applied(job_id)

    await db.mark_applied(job_id, "My cover letter", {"phone": "555-0000"})

    assert await db.is_already_applied(job_id)


@pytest.mark.asyncio
async def test_update_job_status(db):
    job_id = "99887766"
    await db.upsert_job({
        "linkedin_job_id": job_id, "title": "Dev", "company": "Co",
        "company_url": "", "location": "", "remote_type": "", "url": "",
        "apply_url": "", "apply_type": "easy_apply", "description": "",
        "required_skills": [], "preferred_skills": [], "experience_level": "",
        "salary_range": "", "applicant_count": 0, "posted_at": "",
        "match_score": 0, "match_breakdown": {},
    })
    await db.mark_applied(job_id)
    await db.update_job_status(job_id, "interview", "Technical interview scheduled")

    apps = await db.get_all_applications(status_filter="interview")
    assert any(a["linkedin_job_id"] == job_id for a in apps)


@pytest.mark.asyncio
async def test_save_and_get_job_alert(db):
    await db.save_job_alert(
        alert_id="alert_001",
        keywords=["python", "backend"],
        location="Istanbul",
        filters={"remote": "hybrid"},
        frequency="daily",
    )
    alerts = await db.get_active_alerts()
    assert len(alerts) == 1
    assert alerts[0]["alert_id"] == "alert_001"
