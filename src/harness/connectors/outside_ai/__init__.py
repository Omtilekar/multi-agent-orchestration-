"""AI of other companies, for public news only (ADR 0021). Only `harness.agents.outside` may send text here."""

from __future__ import annotations

from harness.connectors.outside_ai.api import OutsideAiError, ask, connect
from harness.connectors.outside_ai.key import (
    Connected,
    KeyStore,
    MemoryKeyStore,
    WindowsKeyStore,
)
from harness.connectors.outside_ai.providers import PROVIDERS, Provider, find_provider

__all__ = [
    "PROVIDERS",
    "Connected",
    "KeyStore",
    "MemoryKeyStore",
    "OutsideAiError",
    "Provider",
    "WindowsKeyStore",
    "ask",
    "connect",
    "find_provider",
]
