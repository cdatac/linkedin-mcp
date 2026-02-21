"""
Custom exception hierarchy for linkedin-mcp.

All exceptions inherit from LinkedInMCPError so callers can catch broadly
or specifically. Tool handlers convert these to fastmcp.exceptions.ToolError
with human-readable messages.
"""


class LinkedInMCPError(Exception):
    """Base exception for all linkedin-mcp errors."""


class RateLimitError(LinkedInMCPError):
    """Daily rate limit exceeded for an action type."""

    def __init__(self, action_type: str, current: int, limit: int):
        self.action_type = action_type
        self.current = current
        self.limit = limit
        super().__init__(
            f"Daily rate limit reached for '{action_type}': "
            f"{current}/{limit}. Try again tomorrow."
        )


class SessionExpiredError(LinkedInMCPError):
    """LinkedIn session cookie has expired; re-login required."""


class CaptchaDetectedError(LinkedInMCPError):
    """
    LinkedIn served a CAPTCHA or security checkpoint.
    Automation MUST stop immediately when this is raised.
    """


class AccountRestrictedError(LinkedInMCPError):
    """
    LinkedIn has restricted or flagged the account.
    Automation MUST stop immediately when this is raised.
    """


class AlreadyConnectedError(LinkedInMCPError):
    """Profile is already a 1st-degree connection — skip gracefully."""


class PendingConnectionError(LinkedInMCPError):
    """A connection request to this profile is already pending."""


class AlreadyAppliedError(LinkedInMCPError):
    """Already applied to this job (detected in local DB or on LinkedIn)."""


class ProfileNotFoundError(LinkedInMCPError):
    """LinkedIn profile URL not found, removed, or set to private."""


class NotAConnectionError(LinkedInMCPError):
    """Cannot send a message to a non-connection (1st-degree required)."""


class EasyApplyUnavailableError(LinkedInMCPError):
    """The job does not support Easy Apply (external application required)."""


class NetworkError(LinkedInMCPError):
    """Transient network or timeout error communicating with LinkedIn."""
