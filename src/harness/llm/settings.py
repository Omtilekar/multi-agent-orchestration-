"""Model settings, and the checks that keep model calls on this machine."""

from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from typing import Annotated, Self
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

_MODEL_NAME = re.compile(r"ollama_chat/[A-Za-z0-9][\w.\-/]*(:[\w.\-]+)?", re.ASCII)

_ENV_VARS = {
    "model": "HARNESS_MODEL",
    "api_base": "OLLAMA_API_BASE",
    "timeout_s": "HARNESS_MODEL_TIMEOUT_S",
    "num_ctx": "HARNESS_NUM_CTX",
    "think": "HARNESS_THINK",
    "embed_model": "HARNESS_EMBED_MODEL",
    "small_model": "HARNESS_SMALL_MODEL",
}


def require_local_model(name: str) -> str:
    """Return `name` if it is a model Ollama runs on this machine, else raise ValueError."""
    if not _MODEL_NAME.fullmatch(name):
        raise ValueError("model must look like 'ollama_chat/<model>'")
    # Ollama forwards these tags (":cloud", ":120b-cloud") to its hosted service.
    tag = name.rpartition(":")[2].lower()
    if tag == "cloud" or tag.endswith("-cloud"):
        raise ValueError("Ollama cloud models are not allowed: the prompt would leave this machine")
    return name


def require_local_embed_model(name: str) -> str:
    """The same for an embedding model, whose name has no `ollama_chat/` in front."""
    require_local_model(f"ollama_chat/{name}")
    return name


def require_loopback_url(url: str) -> str:
    """Return `url` if it points at this machine, else raise ValueError."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    try:
        is_loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loopback = False
    if parts.scheme not in {"http", "https"} or not is_loopback:
        raise ValueError("Ollama URL must be http(s) on localhost or another loopback address")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Ollama URL must not contain credentials")
    return url


class LlmSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    model: Annotated[str, AfterValidator(require_local_model)]
    # Not "localhost": Windows tries IPv6 first, which costs about 0.25 s per call.
    api_base: Annotated[str, AfterValidator(require_loopback_url)] = "http://127.0.0.1:11434"
    timeout_s: float = Field(default=300.0, gt=0)
    num_ctx: int = Field(default=8192, gt=0)
    think: bool = False  # much slower when on (ADR 0005)
    embed_model: Annotated[str, AfterValidator(require_local_embed_model)] = "nomic-embed-text"
    # For easy work (harness.llm.model_choice). None: the main model does everything.
    small_model: Annotated[str, AfterValidator(require_local_model)] | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Self:
        """Read settings from environment variables. Empty values count as unset."""
        source = os.environ if env is None else env
        values = {field: source[var] for field, var in _ENV_VARS.items() if source.get(var)}
        if "model" not in values:
            raise ValueError(
                "HARNESS_MODEL is not set: copy .env.example to .env, or set it in the shell"
            )
        return cls.model_validate(values)
