"""Scaffold smoke test: the package imports and its layout matches CLAUDE.md."""

from __future__ import annotations

import importlib

import pytest

import harness

SUBPACKAGES = [
    "agents",
    "connectors",
    "connectors.gmail",
    "llm",
    "core",
    "memory",
    "storage",
    "schemas",
    "api",
]


def test_version() -> None:
    assert harness.__version__


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name: str) -> None:
    importlib.import_module(f"harness.{name}")
