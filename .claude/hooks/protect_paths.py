"""Guard personal data and finished task prompts.

Used three ways (standard library only, so it runs on Windows with no extra tools):

* Claude Code PreToolUse hook for Edit/Write/MultiEdit/NotebookEdit: blocks writes to
  secrets/, data/, logs/, .env files and finished prompts in prompts/.
* Claude Code PreToolUse hook for Bash: blocks shell commands that touch those paths.
* pre-commit hook (``--staged FILE...``): blocks committing them.

Exit code 2 blocks the action and sends the reason on stderr back to Claude.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

PROTECTED_DIRS = ("secrets", "data", "logs")
ALLOWED_FILES = {"secrets/README.md", "data/README.md", "logs/README.md", ".env.example"}
DONE_MARKER = re.compile(r"^Status:\s*done\b", re.IGNORECASE | re.MULTILINE)

# Matches secrets/, data/, logs/ as a path segment, or a .env file (not .env.example).
BASH_PATTERN = re.compile(
    r"(?:^|[\s\"'=(])(?:\.[/\\])?(?:secrets|data|logs)[/\\]"
    r"|(?:^|[\s\"'=(/\\])\.env(?!\.example)(?:\.[\w-]+)?(?=$|[\s\"';|&)])"
    r"|token[\w-]*\.json|client_secret[\w-]*\.json"
)


def project_root() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()).resolve()


def relative(path_str: str, root: Path) -> str | None:
    """Path relative to the project root with forward slashes, or None if outside it."""
    path = Path(path_str)
    if not path.is_absolute():
        path = root / path
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return None


def is_protected(rel: str) -> bool:
    if rel in ALLOWED_FILES:
        return False
    first = rel.split("/", 1)[0]
    if first in PROTECTED_DIRS and "/" in rel:
        return True
    name = rel.rsplit("/", 1)[-1]
    return name == ".env" or (name.startswith(".env.") and name != ".env.example")


def is_finished_prompt(rel: str, root: Path) -> bool:
    if not rel.startswith("prompts/") or not rel.endswith(".md"):
        return False
    target = root / rel
    try:
        return bool(DONE_MARKER.search(target.read_text(encoding="utf-8")))
    except OSError:
        return False


def block(reason: str) -> int:
    print(reason, file=sys.stderr)
    return 2


def check_staged(files: list[str]) -> int:
    root = project_root()
    bad = [f for f in files if (rel := relative(f, root)) is not None and is_protected(rel)]
    if bad:
        return block(
            "Refusing to commit personal data or secrets: "
            + ", ".join(bad)
            + "\nThese paths are gitignored on purpose. Unstage them with `git restore --staged`."
        )
    return 0


def check_hook(payload: dict[str, object]) -> int:
    root = project_root()
    tool = str(payload.get("tool_name", ""))
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return 0

    if tool == "Bash":
        command = str(tool_input.get("command", ""))
        if BASH_PATTERN.search(command):
            return block(
                "Blocked: this command touches secrets/, data/, logs/ or a .env file. "
                "Those hold credentials and personal email data and are off-limits to Claude. "
                "If it is really needed, ask Om to run it."
            )
        return 0

    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not path:
        return 0
    rel = relative(str(path), root)
    if rel is None:
        return 0
    if is_protected(rel):
        return block(
            f"Blocked: {rel} is in a protected path (secrets, personal data, logs or .env)."
        )
    if is_finished_prompt(rel, root):
        return block(
            f"Blocked: {rel} is a finished task prompt and is immutable. "
            "Write a new numbered prompt for corrections instead."
        )
    return 0


def main(argv: list[str]) -> int:
    if len(argv) > 1 and argv[1] == "--staged":
        return check_staged(argv[2:])
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    return check_hook(payload if isinstance(payload, dict) else {})


if __name__ == "__main__":
    sys.exit(main(sys.argv))
