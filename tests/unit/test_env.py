"""load_env on made-up files. No test here reads the real .env."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import pytest

from harness.env import ENV_FILE, load_env
from harness.llm import LlmSettings

ROOT = Path(__file__).parents[2]
MODEL = "ollama_chat/test-model:1b"
PRIVATE = "made-up-private-value"


@pytest.fixture(autouse=True)
def no_harness_settings() -> Iterator[None]:
    """Hide the developer's own settings, and undo what the test loads."""
    with mock.patch.dict(os.environ):
        for name in list(os.environ):
            if name.upper().startswith(("HARNESS_", "OLLAMA_")):
                del os.environ[name]
        yield


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    return tmp_path / ".env"


def test_default_file_is_in_the_project_root() -> None:
    assert ENV_FILE.name == ".env"
    assert (ENV_FILE.parent / "pyproject.toml").is_file()


def test_model_reaches_the_settings(env_file: Path) -> None:
    env_file.write_text(f"HARNESS_MODEL={MODEL}\nHARNESS_THINK=true\n", encoding="utf-8")
    load_env(env_file)
    settings = LlmSettings.from_env()
    assert settings.model == MODEL
    assert settings.think is True


@pytest.mark.parametrize(("shell", "expected"), [("from-shell", "from-shell"), ("", "from-file")])
def test_shell_wins_unless_empty(env_file: Path, shell: str, expected: str) -> None:
    os.environ["HARNESS_X"] = shell
    env_file.write_text("HARNESS_X=from-file\n", encoding="utf-8")
    load_env(env_file)
    assert os.environ["HARNESS_X"] == expected


def test_missing_file_changes_nothing(env_file: Path) -> None:
    before = dict(os.environ)
    load_env(env_file)
    assert dict(os.environ) == before


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("HARNESS_X=a b", "a b"),
        ("  export HARNESS_X = a  ", "a"),
        ("HARNESS_X=a # note", "a"),
        ("HARNESS_X=a#b", "a#b"),
        ("HARNESS_X=# note", ""),
        ("HARNESS_X=", ""),
        ("HARNESS_X=a=b", "a=b"),
        ('HARNESS_X="a # b" # note', "a # b"),
        ("HARNESS_X='a \"b\"'", 'a "b"'),
        (r"HARNESS_X=C:\new\temp", r"C:\new\temp"),
        (r'HARNESS_X="C:\new folder"', r"C:\new folder"),
        ("HARNESS_X=old\nHARNESS_X=new", "new"),
    ],
)
def test_line_formats(env_file: Path, line: str, expected: str) -> None:
    env_file.write_text(f"# comment\n\n{line}\n", encoding="utf-8")
    load_env(env_file)
    assert os.environ["HARNESS_X"] == expected


def test_windows_line_endings_and_byte_order_mark(env_file: Path) -> None:
    env_file.write_bytes(b"\xef\xbb\xbfHARNESS_X=a\r\nHARNESS_Y=b\r\n")
    load_env(env_file)
    assert (os.environ["HARNESS_X"], os.environ["HARNESS_Y"]) == ("a", "b")


@pytest.mark.parametrize(
    "name", ["HTTPS_PROXY", "OPENAI_API_KEY", "LITELLM_MODE", "PATH", "OLLAMA_HOST", "harness_x"]
)
def test_other_variables_are_ignored(
    env_file: Path, name: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    env_file.write_text(f"{name}={PRIVATE}\n", encoding="utf-8")
    before = dict(os.environ)
    load_env(env_file)
    assert dict(os.environ) == before
    assert "line 1 ignored" in caplog.text
    assert name not in caplog.text
    assert PRIVATE not in caplog.text


@pytest.mark.parametrize(
    "bad",
    [
        PRIVATE,
        f'HARNESS_Y="{PRIVATE}',
        f'HARNESS_Y="{PRIVATE}" x',
        f'HARNESS_Y="a" "{PRIVATE}"',
        f"HARNESS_Y={PRIVATE}\0",
    ],
)
def test_bad_line_is_named_by_number_only_and_loads_nothing(
    env_file: Path, bad: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    env_file.write_text(f"HARNESS_X=a\n{bad}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"\.env line 2") as raised:
        load_env(env_file)
    # pytest prints the arguments of failing functions, so render the failure the way it does,
    # without this test's own frame.
    report = raised.getrepr(style="long", funcargs=True, tbfilter=lambda e: e.traceback[1:])
    assert "load_env" in str(report)
    assert PRIVATE not in str(report) + caplog.text
    assert "HARNESS_X" not in os.environ


def test_utf16_file_gives_a_clear_error(env_file: Path) -> None:
    env_file.write_text(f"HARNESS_X={PRIVATE}\n", encoding="utf-16")
    with pytest.raises(ValueError, match="save it again as UTF-8") as raised:
        load_env(env_file)
    assert raised.value.__suppress_context__


def test_every_example_setting_loads(caplog: pytest.LogCaptureFixture) -> None:
    load_env(ROOT / ".env.example")
    assert "ignored" not in caplog.text
    assert LlmSettings.from_env().model.startswith("ollama_chat/")
