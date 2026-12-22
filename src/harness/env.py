"""Loads the project's `.env` file. Each harness entry point must call `load_env()` once, first."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

logger = logging.getLogger(__name__)

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
"""The project root's `.env`, whatever folder the command is started from."""

_LINE = re.compile(r"(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)")
_QUOTED = re.compile(r"""(?:"([^"]*)"|'([^']*)')\s*(?:#.*)?""")
_COMMENT = re.compile(r"(?:^|\s+)#.*")
# Nothing else is loaded, so the file cannot turn on a proxy, a cloud key or a LiteLLM option.
_ALLOWED = re.compile(r"HARNESS_[A-Z0-9_]+|OLLAMA_API_BASE")


def load_env(path: Path = ENV_FILE) -> None:
    """Copy the harness settings in `path` into the environment. A missing file is fine.

    Variables already set in the shell win; empty ones count as unset. Problems are reported by line
    number only, because the file may hold credentials.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")  # Notepad may add a byte order mark
    except FileNotFoundError:
        logger.info("no .env file, using the shell environment only")
        return
    except UnicodeDecodeError:  # PowerShell 5 writes UTF-16 by default
        raise ValueError(".env is not UTF-8 text: save it again as UTF-8") from None

    values: dict[str, str] = {}
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        setting = _parse(line)
        if setting is None:  # raised here because pytest prints the arguments of failing functions
            raise ValueError(f".env line {number} is not NAME=value, or its quotes do not match")
        name, value = setting
        if _ALLOWED.fullmatch(name):
            values[name] = value
        else:
            logger.warning(".env line %d ignored: not a harness setting", number)

    for name, value in values.items():
        if not os.environ.get(name):
            os.environ[name] = value


def _parse(line: str) -> tuple[str, str] | None:
    """Split a line into name and value, or return None if it is malformed."""
    match = _LINE.fullmatch(line)
    if not match or "\0" in line:
        return None
    name, value = match.groups()
    if value[:1] in {'"', "'"}:
        # Taken literally, with no escapes: "C:\new" must stay a Windows path.
        quoted = _QUOTED.fullmatch(value)
        return (name, quoted[1] or quoted[2] or "") if quoted else None
    return name, _COMMENT.sub("", value)
