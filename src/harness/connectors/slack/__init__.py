"""Slack connector: read-only. `SlackWorkspace` is the real one, `FakeWorkspace` is made up."""

from __future__ import annotations

from harness.connectors.slack.auth import (
    WindowsSlackStore,
    client_id,
    log_in,
    log_out,
)
from harness.connectors.slack.fake import FakeWorkspace
from harness.connectors.slack.real import SlackWorkspace
from harness.connectors.slack.tools import SlackTools
from harness.connectors.slack.workspace import SlackError, Workspace

__all__ = [
    "FakeWorkspace",
    "SlackError",
    "SlackTools",
    "SlackWorkspace",
    "WindowsSlackStore",
    "Workspace",
    "client_id",
    "log_in",
    "log_out",
]
