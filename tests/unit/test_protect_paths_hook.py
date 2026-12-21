"""The protect_paths hook must block personal data and finished prompts, and allow normal work."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "protect_paths.py"


def run_hook(payload: dict[str, object], root: Path = ROOT) -> int:
    result = subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env={"CLAUDE_PROJECT_DIR": str(root), "SYSTEMROOT": "C:\\Windows"},
        check=False,
    )
    return result.returncode


@pytest.mark.parametrize(
    "path",
    ["secrets/token.json", "data/harness.db", "logs/run.jsonl", ".env", ".env.local"],
)
def test_blocks_writes_to_protected_paths(path: str) -> None:
    assert run_hook({"tool_name": "Write", "tool_input": {"file_path": str(ROOT / path)}}) == 2


@pytest.mark.parametrize(
    "path", ["src/harness/core/board.py", ".env.example", "secrets/README.md", "docs/security.md"]
)
def test_allows_normal_writes(path: str) -> None:
    assert run_hook({"tool_name": "Edit", "tool_input": {"file_path": str(ROOT / path)}}) == 0


@pytest.mark.parametrize(
    "command",
    [
        "cat secrets/token.json",
        "type .env",
        "Get-Content ./data/harness.db",
        "python x.py > logs/a",
    ],
)
def test_blocks_bash_on_protected_paths(command: str) -> None:
    assert run_hook({"tool_name": "Bash", "tool_input": {"command": command}}) == 2


@pytest.mark.parametrize(
    "command",
    ["uv run pytest", "git status", "cat .env.example", "ls tests/fixtures/data/x.json"],
)
def test_allows_normal_bash(command: str) -> None:
    assert run_hook({"tool_name": "Bash", "tool_input": {"command": command}}) == 0


def test_finished_prompt_is_immutable(tmp_path: Path) -> None:
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "001-done.md").write_text("# 001\n\nStatus: done\n", encoding="utf-8")
    (prompts / "002-open.md").write_text("# 002\n\nStatus: in progress\n", encoding="utf-8")

    def write(name: str) -> int:
        payload = {"tool_name": "Edit", "tool_input": {"file_path": str(prompts / name)}}
        return run_hook(payload, root=tmp_path)

    assert write("001-done.md") == 2
    assert write("002-open.md") == 0


def test_staged_mode_blocks_secrets() -> None:
    result = subprocess.run(
        [sys.executable, str(HOOK), "--staged", "secrets/token.json", "src/harness/__init__.py"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    assert result.returncode == 2
