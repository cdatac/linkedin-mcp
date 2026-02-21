"""
Async SQLite wrapper using aiosqlite.

All SQL lives here — no raw SQL outside this module.
Uses aiosqlite to avoid blocking the FastMCP asyncio event loop.

Usage:
    db = Database(Path("~/.linkedin-mcp/linkedin.db").expanduser())
    await db.connect()
    count = await db.get_daily_count("connection_request")
    await db.close()
"""
import json
from datetime import date
from pathlib import Path
from typing import Optional

import aiosqlite


class Database:
    def __init__(self, db_path: Path):
        self._db_path = Path(db_path).expanduser()
        self._conn: Optional[aiosqlite.Connection] = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self) -> None:
        """Open connection and apply schema. Call once at server startup."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._db_path)
        self._conn.row_factory = aiosqlite.Row
        schema_path = Path(__file__).parent / "schema.sql"
        await self._conn.executescript(schema_path.read_text(encoding="utf-8"))
        await self._conn.commit()

    async def close(self) -> None:
        """Close the database connection."""
        if self._conn:
            await self._conn.close()
            self._conn = None

    def _require_conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self._conn

    # ── Rate limiting ─────────────────────────────────────────────────────────

    async def get_daily_count(self, action_type: str) -> int:
        """Count successful actions of this type performed today (UTC date)."""
        today = date.today().isoformat()  # "2024-02-21"
        conn = self._require_conn()
        async with conn.execute(
            "SELECT COUNT(*) FROM action_log "
            "WHERE action_type = ? AND status = 'completed' "
            "AND DATE(created_at) = ?",
            (action_type, today),
        ) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0

    # ── Action audit ──────────────────────────────────────────────────────────

    async def log_action(
        self,
        action_type: str,
        target_url: str = "",
        target_name: str = "",
        payload: Optional[dict] = None,
        result: Optional[dict] = None,
        status: str = "completed",
    ) -> None:
        """Insert a row into the action audit log."""
        conn = self._require_conn()
        await conn.execute(
            "INSERT INTO action_log "
            "(action_type, target_url, target_name, payload, result, status) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                action_type,
                target_url,
                target_name,
                json.dumps(payload or {}),
                json.dumps(result or {}),
                status,
            ),
        )
        await conn.commit()

    # ── Contacts ──────────────────────────────────────────────────────────────

    async def upsert_contact(self, data: dict) -> None:
        """Insert or update a contact record."""
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO contacts
                (linkedin_url, name, headline, company, location, connection_status)
            VALUES
                (:linkedin_url, :name, :headline, :company, :location, :connection_status)
            ON CONFLICT(linkedin_url) DO UPDATE SET
                name              = excluded.name,
                headline          = excluded.headline,
                company           = excluded.company,
                location          = excluded.location,
                connection_status = excluded.connection_status,
                synced_at         = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
            """,
            {
                "linkedin_url": data.get("linkedin_url", ""),
                "name": data.get("name", ""),
                "headline": data.get("headline", ""),
                "company": data.get("company", ""),
                "location": data.get("location", ""),
                "connection_status": data.get("connection_status", "none"),
            },
        )
        await conn.commit()

    async def get_contact(self, linkedin_url: str) -> Optional[dict]:
        """Fetch a single contact by URL, or None if not found."""
        conn = self._require_conn()
        async with conn.execute(
            "SELECT * FROM contacts WHERE linkedin_url = ?", (linkedin_url,)
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

    async def update_last_messaged(self, linkedin_url: str) -> None:
        """Mark the timestamp of the most recent message to this contact."""
        conn = self._require_conn()
        await conn.execute(
            "UPDATE contacts "
            "SET last_messaged_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') "
            "WHERE linkedin_url = ?",
            (linkedin_url,),
        )
        await conn.commit()

    # ── Jobs ──────────────────────────────────────────────────────────────────

    async def is_already_applied(self, linkedin_job_id: str) -> bool:
        """Return True if we have a completed application for this job ID."""
        conn = self._require_conn()
        async with conn.execute(
            "SELECT applied FROM jobs WHERE linkedin_job_id = ?",
            (linkedin_job_id,),
        ) as cur:
            row = await cur.fetchone()
            return bool(row and row["applied"])

    async def job_exists(self, linkedin_job_id: str) -> bool:
        """Return True if this job ID is already in the database."""
        conn = self._require_conn()
        async with conn.execute(
            "SELECT 1 FROM jobs WHERE linkedin_job_id = ?",
            (linkedin_job_id,),
        ) as cur:
            return await cur.fetchone() is not None

    async def upsert_job(self, data: dict) -> None:
        """
        Insert a job record if not already present (INSERT OR IGNORE).
        Does not overwrite existing records (preserves applied status).
        """
        conn = self._require_conn()
        fields = {
            "linkedin_job_id": data.get("linkedin_job_id", ""),
            "title": data.get("title", ""),
            "company": data.get("company", ""),
            "company_url": data.get("company_url", ""),
            "location": data.get("location", ""),
            "remote_type": data.get("remote_type", ""),
            "url": data.get("url", ""),
            "apply_url": data.get("apply_url", ""),
            "apply_type": data.get("apply_type", ""),
            "description": data.get("description", ""),
            "required_skills": json.dumps(data.get("required_skills", [])),
            "preferred_skills": json.dumps(data.get("preferred_skills", [])),
            "experience_level": data.get("experience_level", ""),
            "salary_range": data.get("salary_range", ""),
            "applicant_count": data.get("applicant_count", 0),
            "posted_at": data.get("posted_at", ""),
            "match_score": data.get("match_score", 0),
            "match_breakdown": json.dumps(data.get("match_breakdown", {})),
        }
        cols = ", ".join(fields.keys())
        placeholders = ", ".join(f":{k}" for k in fields.keys())
        await conn.execute(
            f"INSERT OR IGNORE INTO jobs ({cols}) VALUES ({placeholders})",
            fields,
        )
        await conn.commit()

    async def mark_applied(
        self,
        linkedin_job_id: str,
        cover_letter: str = "",
        form_answers: Optional[dict] = None,
    ) -> None:
        """Mark a job as applied and persist cover letter / form answers."""
        conn = self._require_conn()
        await conn.execute(
            "UPDATE jobs SET "
            "  applied = 1, "
            "  applied_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), "
            "  status = 'applied', "
            "  cover_letter = ?, "
            "  form_answers = ? "
            "WHERE linkedin_job_id = ?",
            (cover_letter, json.dumps(form_answers or {}), linkedin_job_id),
        )
        await conn.commit()

    async def update_job_status(
        self,
        linkedin_job_id: str,
        status: str,
        notes: str = "",
    ) -> None:
        """Update the tracking status (interview, offer, rejected, etc.)."""
        conn = self._require_conn()
        await conn.execute(
            "UPDATE jobs SET status = ?, notes = ? WHERE linkedin_job_id = ?",
            (status, notes, linkedin_job_id),
        )
        await conn.commit()

    async def get_all_applications(
        self,
        status_filter: Optional[str] = None,
    ) -> list[dict]:
        """Return all applied jobs, optionally filtered by status."""
        conn = self._require_conn()
        if status_filter:
            query = (
                "SELECT * FROM jobs WHERE applied = 1 AND status = ? "
                "ORDER BY applied_at DESC"
            )
            params = (status_filter,)
        else:
            query = "SELECT * FROM jobs WHERE applied = 1 ORDER BY applied_at DESC"
            params = ()
        async with conn.execute(query, params) as cur:
            rows = await cur.fetchall()
        result = []
        for row in rows:
            d = dict(row)
            # Deserialise JSON fields
            for field in ("required_skills", "preferred_skills", "form_answers",
                          "match_breakdown"):
                try:
                    d[field] = json.loads(d[field]) if d[field] else None
                except (json.JSONDecodeError, TypeError):
                    pass
            result.append(d)
        return result

    # ── Job alerts ────────────────────────────────────────────────────────────

    async def save_job_alert(
        self,
        alert_id: str,
        keywords: list[str],
        location: str,
        filters: dict,
        frequency: str = "daily",
    ) -> None:
        conn = self._require_conn()
        await conn.execute(
            "INSERT OR REPLACE INTO job_alerts "
            "(alert_id, keywords, location, filters, frequency) "
            "VALUES (?, ?, ?, ?, ?)",
            (alert_id, json.dumps(keywords), location, json.dumps(filters), frequency),
        )
        await conn.commit()

    async def get_active_alerts(self) -> list[dict]:
        conn = self._require_conn()
        async with conn.execute(
            "SELECT * FROM job_alerts WHERE active = 1"
        ) as cur:
            rows = await cur.fetchall()
        return [dict(row) for row in rows]

    async def update_alert_timestamp(self, alert_id: str) -> None:
        conn = self._require_conn()
        await conn.execute(
            "UPDATE job_alerts "
            "SET last_checked = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') "
            "WHERE alert_id = ?",
            (alert_id,),
        )
        await conn.commit()
