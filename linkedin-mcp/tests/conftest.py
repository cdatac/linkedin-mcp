"""
Shared pytest fixtures for linkedin-mcp tests.

All browser interactions use mocked scrapers and sessions — no real
Playwright or LinkedIn connections in unit tests.
"""
import pytest
import pytest_asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from linkedin_mcp.db.database import Database
from linkedin_mcp.core.rate_limiter import RateLimiter
from linkedin_mcp.core.config import settings


@pytest_asyncio.fixture
async def db():
    """
    Real Database instance connected to an in-memory SQLite DB.
    Schema is applied identically to production.
    """
    # Patch the db_path so Database uses :memory: via aiosqlite
    test_db = Database.__new__(Database)
    test_db._db_path = Path(":memory:")
    import aiosqlite
    test_db._conn = await aiosqlite.connect(":memory:")
    test_db._conn.row_factory = aiosqlite.Row
    schema_path = Path(__file__).parent.parent / "src" / "linkedin_mcp" / "db" / "schema.sql"
    await test_db._conn.executescript(schema_path.read_text(encoding="utf-8"))
    await test_db._conn.commit()
    yield test_db
    await test_db.close()


@pytest.fixture
def limiter(db):
    """RateLimiter backed by the in-memory test database."""
    return RateLimiter(db)


@pytest.fixture
def mock_scraper():
    """
    Fully mocked LinkedInScraper.
    Tests should configure return values as needed:
        mock_scraper.extract_job_cards.return_value = [...]
    """
    scraper = AsyncMock()
    scraper.page = MagicMock()
    scraper.page.url = "https://www.linkedin.com/feed/"
    return scraper


@pytest.fixture
def mock_session():
    """
    Mocked LinkedInSession that never touches a browser.
    """
    session = AsyncMock()
    session.page = MagicMock()
    session._suspended = False
    return session


@pytest.fixture
def lifespan_context(db, limiter, mock_scraper, mock_session):
    """
    Simulates the dict yielded by the FastMCP lifespan.
    Inject into tool calls via ctx.request_context.lifespan_context.
    """
    return {
        "db":      db,
        "session": mock_session,
        "scraper": mock_scraper,
        "limiter": limiter,
    }


@pytest.fixture
def mock_ctx(lifespan_context):
    """
    Mocked FastMCP Context with a lifespan_context attached.
    """
    ctx = MagicMock()
    ctx.request_context.lifespan_context = lifespan_context
    return ctx
