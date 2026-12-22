"""Keeps LiteLLM's tokenizers offline when its bundled files have damaged line endings."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import tempfile
from importlib.util import find_spec
from pathlib import Path

logger = logging.getLogger(__name__)

# The files LiteLLM bundles, by tiktoken's cache name, with the checksums tiktoken expects.
_CL100K = "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"  # the one LiteLLM loads on every install
_SHA256 = {
    _CL100K: "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
    # p50k_base
    "ec7223a39ce59f226a68acc30dc1af2788490e15": (
        "94b5ca7dff4d00767bc256fdd1b27e5b17361d7b8a5f968547f9f23eb70d2069"
    ),
    # o200k_base
    "fb374d419588a4632f3f557e76b4b70aebbca790": (
        "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
    ),
}
_CACHE_NAME = re.compile(r"[0-9a-f]{40}")


def use_bundled_tokenizers(bundled: Path | None = None, folder: Path | None = None) -> None:
    """Point LiteLLM at repaired copies of its tokenizer files if the bundled ones are damaged.

    LiteLLM's Windows wheel has these files with CRLF line endings. tiktoken then rejects their
    checksum and downloads them, so the first model call fails offline. Call this before LiteLLM is
    imported. What cannot be repaired is logged and left for LiteLLM to deal with as before.
    """
    if os.environ.get("CUSTOM_TIKTOKEN_CACHE_DIR"):
        return
    folder = folder or Path(tempfile.gettempdir()) / "local-harness-tiktoken"
    try:
        files = _read_all(bundled or _bundled_folder())
        if _CL100K in files and all(_is_good(name, data) for name, data in files.items()):
            return
        usable = {}
        for name, data in {_CL100K: b"", **files}.items():
            repaired = data if _is_good(name, data) else data.replace(b"\r\n", b"\n")
            if _is_good(name, repaired):
                usable[name] = repaired
            else:
                logger.warning("LiteLLM's bundled tokenizer file %s is missing or corrupt", name)
        if _CL100K not in usable:
            return
        # Copy every usable file: LiteLLM looks only in this folder, and downloads what is not there.
        for name, data in usable.items():
            _save(name, data, folder)
    except OSError as error:
        logger.warning("LiteLLM's tokenizer files could not be repaired: %s", type(error).__name__)
        return
    os.environ["CUSTOM_TIKTOKEN_CACHE_DIR"] = str(folder)


def _bundled_folder() -> Path:
    spec = find_spec("litellm")  # finds the package without importing it
    if not spec or not spec.origin:
        raise FileNotFoundError("litellm is not installed")
    return Path(spec.origin).parent / "litellm_core_utils" / "tokenizers"


def _read_all(folder: Path) -> dict[str, bytes]:
    paths = [path for path in folder.iterdir() if _CACHE_NAME.fullmatch(path.name)]
    return {path.name: path.read_bytes() for path in paths}


def _is_good(name: str, data: bytes) -> bool:
    """A file we have no checksum for counts as good: tiktoken still checks it before use."""
    expected = _SHA256.get(name)
    return expected is None or hashlib.sha256(data).hexdigest() == expected


def _save(name: str, data: bytes, folder: Path) -> None:
    """Write the file in one step, so another process never reads half of it."""
    target = folder / name
    if target.exists() and target.read_bytes() == data:
        return
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{name}.{os.getpid()}.tmp"
    try:
        partial.write_bytes(data)
        partial.replace(target)
    except PermissionError:
        # Windows refuses to replace a file another process has open; its copy may be fine.
        if not (target.exists() and target.read_bytes() == data):
            raise
    finally:
        partial.unlink(missing_ok=True)
