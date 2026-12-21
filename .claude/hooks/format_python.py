"""PostToolUse hook: format and lint the Python file Claude just edited.

Runs ``ruff format`` then ``ruff check --fix`` on that one file. If lint errors remain,
exits 2 so Claude sees them and fixes them before moving on.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys


def ruff_cmd() -> list[str]:
    if shutil.which("uv"):
        return ["uv", "run", "--quiet", "ruff"]
    return [sys.executable, "-m", "ruff"]


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    tool_input = payload.get("tool_input") or {}
    path = str(tool_input.get("file_path", ""))
    if not path.endswith(".py"):
        return 0

    ruff = ruff_cmd()
    subprocess.run([*ruff, "format", "--quiet", path], check=False)
    result = subprocess.run(
        [*ruff, "check", "--fix", "--quiet", path], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        print(f"ruff found problems in {path}:\n{result.stdout}{result.stderr}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
