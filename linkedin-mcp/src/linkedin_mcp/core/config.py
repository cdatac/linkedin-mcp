"""
Settings loaded from environment variables.
All credentials come from env — no hardcoded values.

Usage:
    from linkedin_mcp.core.config import settings
    print(settings.linkedin_email)
"""
from pathlib import Path
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,  # allows both alias and field name
    )

    # ── Credentials (bare env var names: LINKEDIN_EMAIL, LINKEDIN_PASSWORD) ──
    linkedin_email: str = Field(alias="LINKEDIN_EMAIL", default="")
    linkedin_password: str = Field(alias="LINKEDIN_PASSWORD", default="")

    # ── Storage ───────────────────────────────────────────────────────────────
    db_path: Path = Field(
        default=Path.home() / ".linkedin-mcp" / "linkedin.db",
        alias="LINKEDIN_MCP_DB_PATH",
    )
    session_path: Path = Field(
        default=Path.home() / ".linkedin-mcp" / "session.json",
        alias="LINKEDIN_MCP_SESSION_PATH",
    )

    # ── Browser ───────────────────────────────────────────────────────────────
    headless: bool = Field(default=True, alias="LINKEDIN_MCP_HEADLESS")
    browser: str = Field(default="chromium", alias="LINKEDIN_MCP_BROWSER")
    slow_mo: int = Field(default=0, alias="LINKEDIN_MCP_SLOW_MO")

    # ── Rate limits (conservative LinkedIn-safe defaults) ─────────────────────
    max_connections_per_day: int = Field(
        default=20, alias="LINKEDIN_MCP_MAX_CONNECTIONS_PER_DAY"
    )
    max_messages_per_day: int = Field(
        default=50, alias="LINKEDIN_MCP_MAX_MESSAGES_PER_DAY"
    )
    max_job_applies_per_day: int = Field(
        default=10, alias="LINKEDIN_MCP_MAX_JOB_APPLIES_PER_DAY"
    )
    max_profile_views_per_day: int = Field(
        default=100, alias="LINKEDIN_MCP_MAX_PROFILE_VIEWS_PER_DAY"
    )
    max_searches_per_day: int = Field(
        default=200, alias="LINKEDIN_MCP_MAX_SEARCHES_PER_DAY"
    )
    max_likes_per_day: int = Field(
        default=100, alias="LINKEDIN_MCP_MAX_LIKES_PER_DAY"
    )
    max_comments_per_day: int = Field(
        default=20, alias="LINKEDIN_MCP_MAX_COMMENTS_PER_DAY"
    )

    # ── Human-like delays (seconds) ───────────────────────────────────────────
    delay_min: float = Field(default=2.0, alias="LINKEDIN_MCP_DELAY_MIN")
    delay_max: float = Field(default=8.0, alias="LINKEDIN_MCP_DELAY_MAX")
    delay_after_write_min: float = Field(
        default=5.0, alias="LINKEDIN_MCP_DELAY_AFTER_WRITE_MIN"
    )
    delay_after_write_max: float = Field(
        default=15.0, alias="LINKEDIN_MCP_DELAY_AFTER_WRITE_MAX"
    )

    @model_validator(mode="after")
    def _validate_credentials(self) -> "Settings":
        if not self.linkedin_email or not self.linkedin_password:
            import warnings
            warnings.warn(
                "LINKEDIN_EMAIL and LINKEDIN_PASSWORD are not set. "
                "The server will fail to authenticate with LinkedIn. "
                "Copy .env.example to .env and fill in your credentials.",
                stacklevel=2,
            )
        return self

    @property
    def rate_limits(self) -> dict[str, int]:
        """Mapping of action_type → daily limit, for convenience."""
        return {
            "connection_request": self.max_connections_per_day,
            "send_message": self.max_messages_per_day,
            "job_apply": self.max_job_applies_per_day,
            "profile_view": self.max_profile_views_per_day,
            "search": self.max_searches_per_day,
            "like_post": self.max_likes_per_day,
            "comment_post": self.max_comments_per_day,
        }


# Module-level singleton — import from here everywhere
settings = Settings()
