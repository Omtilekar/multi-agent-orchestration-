"""The home page: what is new in mail, AI news, GitHub and Slack, for this PC only (ADR 0015)."""

from __future__ import annotations

from harness.api.home.app import Home, serve_home
from harness.api.home.desk import Desk

__all__ = ["Desk", "Home", "serve_home"]
