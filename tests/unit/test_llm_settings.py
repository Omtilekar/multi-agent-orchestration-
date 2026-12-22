"""Settings must reject anything that could send a prompt off this machine."""

from __future__ import annotations

import pytest

from harness.llm import LlmSettings

MODEL = "ollama_chat/fake:8b"


def test_from_env_reads_every_variable() -> None:
    settings = LlmSettings.from_env(
        {
            "HARNESS_MODEL": MODEL,
            "OLLAMA_API_BASE": "http://127.0.0.1:9999",
            "HARNESS_MODEL_TIMEOUT_S": "12.5",
            "HARNESS_NUM_CTX": "8192",
            "HARNESS_THINK": "true",
        }
    )
    assert settings == LlmSettings(
        model=MODEL, api_base="http://127.0.0.1:9999", timeout_s=12.5, num_ctx=8192, think=True
    )


def test_default_url_is_the_ipv4_loopback_address() -> None:
    # On Windows, "localhost" tries IPv6 first, which costs about 0.25 s per call.
    assert LlmSettings.from_env({"HARNESS_MODEL": MODEL}).api_base == "http://127.0.0.1:11434"


@pytest.mark.parametrize(
    ("value", "think"), [(None, False), ("", False), ("false", False), ("0", False), ("1", True)]
)
def test_thinking_is_off_unless_asked_for(value: str | None, think: bool) -> None:
    env = {"HARNESS_MODEL": MODEL} | ({} if value is None else {"HARNESS_THINK": value})
    assert LlmSettings.from_env(env).think is think


def test_unclear_thinking_value_is_an_error() -> None:
    with pytest.raises(ValueError):
        LlmSettings.from_env({"HARNESS_MODEL": MODEL, "HARNESS_THINK": "maybe"})


@pytest.mark.parametrize("env", [{}, {"HARNESS_MODEL": ""}])
def test_missing_model_is_a_clear_error(env: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="HARNESS_MODEL is not set"):
        LlmSettings.from_env(env)


@pytest.mark.parametrize(
    "name", ["ollama_chat/granite4.2:8b", "ollama_chat/user/model:9b-instruct"]
)
def test_accepts_local_models(name: str) -> None:
    assert LlmSettings(model=name).model == name


@pytest.mark.parametrize(
    "name",
    [
        "ollama/fake:8b",
        "gemini-3.5-flash",
        "openai/gpt-5",
        "ollama_chat/",
        "fake:8b",
        "ollama_chat/fake:cloud",
        "ollama_chat/fake:120b-cloud",
        "ollama_chat/fake:8b\n",
    ],
)
def test_rejects_other_models(name: str) -> None:
    with pytest.raises(ValueError):
        LlmSettings(model=name)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434",
        "http://127.0.0.1:11434",
        "http://127.0.0.2:1",
        "http://[::1]:11434",
    ],
)
def test_accepts_loopback_urls(url: str) -> None:
    assert LlmSettings(model=MODEL, api_base=url).api_base == url


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com:11434",
        "http://192.168.1.5:11434",
        "http://0.0.0.0:11434",
        "http://localhost@example.com",
        "http://user:pass@localhost:11434",
        "http://localhost.example.com",
        "localhost:11434",
        "ftp://localhost",
    ],
)
def test_rejects_other_urls(url: str) -> None:
    with pytest.raises(ValueError):
        LlmSettings(model=MODEL, api_base=url)
