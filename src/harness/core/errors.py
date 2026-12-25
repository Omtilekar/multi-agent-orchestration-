"""Errors that are safe to log."""

from __future__ import annotations


class ToolError(Exception):
    """A tool failed. Holds no text from the cause, because ADK logs exceptions with tracebacks and the
    cause can quote an email. Raise it outside the `except` block, so the cause is not attached."""

    def __init__(self, tool: str, cause: Exception) -> None:
        self.tool = tool
        self.error_type = type(cause).__name__
        super().__init__(f"{tool} failed: {self.error_type}")
