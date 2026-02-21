-- linkedin-mcp SQLite schema
-- All timestamps are stored as ISO-8601 UTC strings.

-- ─── Action audit log (also used for rate-limit counting) ───────────────────
CREATE TABLE IF NOT EXISTS action_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    action_type TEXT    NOT NULL,               -- e.g. connection_request, send_message
    target_url  TEXT    DEFAULT '',
    target_name TEXT    DEFAULT '',
    payload     TEXT    DEFAULT '{}',           -- JSON blob of inputs
    result      TEXT    DEFAULT '{}',           -- JSON blob of output / error
    status      TEXT    NOT NULL DEFAULT 'completed', -- completed | failed
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_action_log_type_date
    ON action_log (action_type, created_at);

-- ─── Contacts / network ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS contacts (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    linkedin_url      TEXT    UNIQUE NOT NULL,
    name              TEXT    DEFAULT '',
    headline          TEXT    DEFAULT '',
    company           TEXT    DEFAULT '',
    location          TEXT    DEFAULT '',
    connection_status TEXT    DEFAULT 'none',   -- none | pending | connected
    last_messaged_at  TEXT,
    notes             TEXT    DEFAULT '',
    synced_at         TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- ─── Jobs ────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS jobs (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    linkedin_job_id   TEXT    UNIQUE NOT NULL,
    title             TEXT    DEFAULT '',
    company           TEXT    DEFAULT '',
    company_url       TEXT    DEFAULT '',
    location          TEXT    DEFAULT '',
    remote_type       TEXT    DEFAULT '',       -- on_site | remote | hybrid
    url               TEXT    DEFAULT '',
    apply_url         TEXT    DEFAULT '',       -- external apply link
    apply_type        TEXT    DEFAULT '',       -- easy_apply | external
    description       TEXT    DEFAULT '',
    required_skills   TEXT    DEFAULT '[]',     -- JSON array
    preferred_skills  TEXT    DEFAULT '[]',     -- JSON array
    experience_level  TEXT    DEFAULT '',
    salary_range      TEXT    DEFAULT '',
    applicant_count   INTEGER DEFAULT 0,
    posted_at         TEXT    DEFAULT '',
    match_score       REAL    DEFAULT 0,
    match_breakdown   TEXT    DEFAULT '{}',     -- JSON breakdown per criterion
    applied           INTEGER DEFAULT 0,        -- 0 | 1
    applied_at        TEXT,
    status            TEXT    DEFAULT 'found',
        -- found | skipped | applied | interview | offer | rejected | withdrawn
    cover_letter      TEXT    DEFAULT '',
    form_answers      TEXT    DEFAULT '{}',     -- JSON answers submitted
    notes             TEXT    DEFAULT '',
    found_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs (status);
CREATE INDEX IF NOT EXISTS idx_jobs_applied ON jobs (applied, applied_at);

-- ─── Job search alerts ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS job_alerts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id     TEXT    UNIQUE NOT NULL,
    keywords     TEXT    NOT NULL DEFAULT '[]', -- JSON array of keyword strings
    location     TEXT    DEFAULT '',
    filters      TEXT    DEFAULT '{}',          -- JSON blob of extra filters
    frequency    TEXT    DEFAULT 'daily',       -- daily | weekly
    last_checked TEXT,
    active       INTEGER DEFAULT 1,
    created_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
