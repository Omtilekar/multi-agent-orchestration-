"""The local dashboard: past runs in the browser, for this PC only (ADR 0010)."""

from __future__ import annotations

from harness.api.dashboard.server import DashboardServer, serve

__all__ = ["DashboardServer", "serve"]
