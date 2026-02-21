# linkedin-mcp

> **A public LinkedIn MCP server with human-in-the-loop safety.**
> All write operations require explicit `confirm=True` — nothing happens without your approval.

---

## Features

| Module | Read-only tools | Write tools (confirm required) |
|--------|----------------|-------------------------------|
| **Jobs** | `search_jobs`, `get_job_detail`, `get_job_tracker`, `research_company`, `update_job_status` | `easy_apply` |
| **Connections** | `search_people`, `get_connections` | `send_connection_request` |
| **Messaging** | `get_conversations` | `send_message` |
| **Profile** | `get_profile` | `update_profile` |
| **Feed** | `get_feed` | `like_post`, `comment_post`, `save_post` |

**17 tools total.** Every write operation uses a two-step pattern:

```
Step 1: confirm=False  →  preview (zero side effects)
Step 2: confirm=True   →  executes the action
```

---

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/yourname/linkedin-mcp.git
cd linkedin-mcp
```

### 2. Install dependencies

```bash
pip install -e .
playwright install chromium
```

### 3. Configure credentials

```bash
cp .env.example .env
# Edit .env and fill in your LINKEDIN_EMAIL and LINKEDIN_PASSWORD
```

### 4. Add to Claude Desktop

Copy the contents of `server.json` to your `claude_desktop_config.json`:

**macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
**Windows:** `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "linkedin": {
      "command": "python",
      "args": ["-m", "linkedin_mcp.server"],
      "env": {
        "LINKEDIN_EMAIL": "your@email.com",
        "LINKEDIN_PASSWORD": "your_password"
      }
    }
  }
}
```

Restart Claude Desktop. You should see `linkedin` listed in the MCP servers panel.

---

## Usage Examples

### Job Search

```
Search for Python developer jobs in Istanbul posted this week
```

Claude will call `search_jobs(["python developer"], "Istanbul", date_posted="past_week")`.

### Apply to a Job

```
Apply to job ID 1234567 with my phone 555-0000 and 5 years experience
```

Claude first calls `easy_apply(job_id="1234567", ..., confirm=False)` to show you a preview.
After you approve, it calls with `confirm=True` to submit.

### Send a Connection Request

```
Send a connection request to linkedin.com/in/johndoe with a personalized note
```

Claude previews the note and waits for your `confirm=True`.

### Check Application Status

```
Show me all my job applications and which ones haven't responded in 14 days
```

Claude calls `get_job_tracker()` — read-only, no confirmation needed.

---

## Rate Limits

| Action | Daily Limit |
|--------|------------|
| Connection requests | 20 |
| Messages | 50 |
| Job applications | 10 |
| Profile views | 100 |
| Searches | 200 |
| Likes | 100 |
| Comments | 20 |

Limits are enforced automatically. The server raises an error when a limit is reached.

---

## Session Management

- Session cookies are saved to `~/.linkedin-mcp/session.json` after first login.
- On subsequent starts, cookies are reloaded (no password re-entry needed).
- If cookies expire, the server performs a fresh login automatically.

---

## Safety

- **No auto-execution.** Every write operation requires `confirm=True`.
- **CAPTCHA guard.** If LinkedIn shows a security challenge, the server suspends automation immediately and notifies you.
- **Account restriction guard.** Same — automation stops, you are notified.
- **Spam protection.** `send_message` warns if the same person was messaged within 7 days.
- **Duplicate application guard.** `easy_apply` checks local DB before submitting.
- **Human-like delays.** Random 2–8s pauses between read actions, 5–15s after write actions.

---

## Data Storage

All data is stored locally in `~/.linkedin-mcp/linkedin.db` (SQLite):

- `action_log` — audit log of all actions (used for rate limiting)
- `contacts` — synced connections with message history
- `jobs` — found and applied job listings
- `job_alerts` — saved job search alerts

---

## Configuration

All settings are configurable via environment variables. See `.env.example` for the full list.

Key variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `LINKEDIN_EMAIL` | — | LinkedIn account email (required) |
| `LINKEDIN_PASSWORD` | — | LinkedIn account password (required) |
| `LINKEDIN_MCP_HEADLESS` | `true` | Run browser headlessly |
| `LINKEDIN_MCP_BROWSER` | `chromium` | Browser: chromium, firefox, webkit |
| `LINKEDIN_MCP_DB_PATH` | `~/.linkedin-mcp/linkedin.db` | SQLite database location |
| `LINKEDIN_MCP_SESSION_PATH` | `~/.linkedin-mcp/session.json` | Session cookie file |

---

## Development

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests (no browser required — all mocked)
pytest tests/ -v

# Run a single test file
pytest tests/test_database.py -v
```

---

## ⚠️ Disclaimer

This tool uses browser automation to interact with LinkedIn. LinkedIn's Terms of Service restrict automated access. Use responsibly:

- **Personal use only** — do not use for commercial automation or mass outreach.
- **Low volume** — stay within the built-in rate limits.
- **Monitor your account** — if LinkedIn restricts your account, stop using this tool.

The authors are not responsible for any account restrictions resulting from use of this software.

---

## License

MIT
