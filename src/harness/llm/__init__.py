"""Model client: GPU-locked LiteLlm wrapper for Ollama (ollama_chat/...)."""

from __future__ import annotations

from harness.llm.client import (
    LocalLlm,
    ModelCallError,
    ModelCallRecorder,
    RunLimitError,
    current_run_id,
    run_context,
)
from harness.llm.embed import LocalEmbedder
from harness.llm.model_choice import settings_for
from harness.llm.settings import LlmSettings

__all__ = [
    "LlmSettings",
    "LocalEmbedder",
    "LocalLlm",
    "ModelCallError",
    "ModelCallRecorder",
    "RunLimitError",
    "current_run_id",
    "run_context",
    "settings_for",
]
