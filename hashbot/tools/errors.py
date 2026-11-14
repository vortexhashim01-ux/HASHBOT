"""Tool errors that are safe to show to the user (and to the LLM)."""

from __future__ import annotations


class ToolError(Exception):
    """A tool failed for a reason the user can act on."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotConfiguredError(ToolError):
    """The tool's service (Google, etc.) is not set up yet."""


class ReconnectRequiredError(ToolError):
    """Google sign-in expired or was revoked; the user must reconnect."""
