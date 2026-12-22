"""The tokenizer files LiteLLM bundles must work offline, even with damaged line endings."""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

import pytest
import tiktoken.load

from harness.llm import tokenizer

GOOD = b"IQ== 0\nIg== 1\nIw== 2\n"
DAMAGED = GOOD.replace(b"\n", b"\r\n")  # what LiteLLM's Windows wheel does to the real files
CORRUPT = b"IQ== 0\r\nnot the tokenizer"
CL100K = tokenizer._CL100K
OTHER = "fb374d419588a4632f3f557e76b4b70aebbca790"
FUTURE = "0" * 40
URL = "https://openaipublic.blob.core.windows.net/encodings/{}_base.tiktoken"
VARIABLE = "CUSTOM_TIKTOKEN_CACHE_DIR"


@pytest.fixture(autouse=True)
def fake_checksums(monkeypatch: pytest.MonkeyPatch) -> None:
    checksum = hashlib.sha256(GOOD).hexdigest()
    monkeypatch.setattr(tokenizer, "_SHA256", {CL100K: checksum, OTHER: checksum})
    monkeypatch.setenv(VARIABLE, "")  # recorded, so what the code sets is undone afterwards


def bundle(tmp_path: Path, **files: bytes) -> Path:
    folder = tmp_path / "bundled"
    folder.mkdir()
    (folder / "vocabulary.json").write_bytes(b"{}")  # LiteLLM keeps other files there too
    names = {"cl100k": CL100K, "other": OTHER, "future": FUTURE}
    for key, data in files.items():
        (folder / names[key]).write_bytes(data)
    return folder


def contents(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def test_damaged_files_are_repaired_in_a_copy(tmp_path: Path) -> None:
    bundled = bundle(tmp_path, cl100k=DAMAGED, other=DAMAGED)
    before = contents(bundled)
    tokenizer.use_bundled_tokenizers(bundled, tmp_path / "copy")
    assert os.environ[VARIABLE] == str(tmp_path / "copy")
    assert contents(tmp_path / "copy") == {CL100K: GOOD, OTHER: GOOD}  # and no temporary files
    assert contents(bundled) == before, "the installed package must not be changed"


def test_tiktoken_accepts_every_copy_without_downloading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_download(url: str) -> bytes:
        raise AssertionError(f"tried to download {url}")

    bundled = bundle(tmp_path, cl100k=GOOD, other=DAMAGED)
    tokenizer.use_bundled_tokenizers(bundled, tmp_path / "copy")
    monkeypatch.setattr(tiktoken.load, "read_file", no_download)
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", os.environ[VARIABLE] or str(tmp_path / "none"))
    checksum = hashlib.sha256(GOOD).hexdigest()
    for name in ("cl100k", "o200k"):
        assert tiktoken.load.read_file_cached(URL.format(name), checksum) == GOOD


def test_a_bad_earlier_copy_is_replaced(tmp_path: Path) -> None:
    folder = tmp_path / "copy"
    folder.mkdir()
    (folder / CL100K).write_bytes(b"half written")
    tokenizer.use_bundled_tokenizers(bundle(tmp_path, cl100k=DAMAGED), folder)
    assert contents(folder) == {CL100K: GOOD}


def test_losing_a_race_to_another_process_is_fine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def other_process_wins(self: Path, target: Path) -> Path:
        target.write_bytes(GOOD)
        raise PermissionError("Windows refuses to replace a file that is open")

    monkeypatch.setattr(Path, "replace", other_process_wins)
    tokenizer.use_bundled_tokenizers(bundle(tmp_path, cl100k=DAMAGED), tmp_path / "copy")
    assert os.environ[VARIABLE] == str(tmp_path / "copy")
    assert contents(tmp_path / "copy") == {CL100K: GOOD}


def test_good_files_are_left_alone(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    bundled = bundle(tmp_path, cl100k=GOOD, other=GOOD, future=b"unknown")
    tokenizer.use_bundled_tokenizers(bundled, tmp_path / "copy")
    assert not os.environ[VARIABLE]
    assert not (tmp_path / "copy").exists()
    assert not caplog.records


def test_a_file_we_do_not_know_is_copied_unchanged(tmp_path: Path) -> None:
    bundled = bundle(tmp_path, cl100k=DAMAGED, future=b"unknown\r\n")
    tokenizer.use_bundled_tokenizers(bundled, tmp_path / "copy")
    assert contents(tmp_path / "copy") == {CL100K: GOOD, FUTURE: b"unknown\r\n"}


def test_a_folder_the_user_chose_is_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(VARIABLE, "chosen")
    tokenizer.use_bundled_tokenizers(bundle(tmp_path, cl100k=DAMAGED), tmp_path / "copy")
    assert os.environ[VARIABLE] == "chosen"
    assert not (tmp_path / "copy").exists()


@pytest.mark.parametrize("files", [{}, {"cl100k": CORRUPT}, {"cl100k": CORRUPT, "other": DAMAGED}])
def test_an_unusable_main_file_is_reported(
    files: dict[str, bytes], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    tokenizer.use_bundled_tokenizers(bundle(tmp_path, **files), tmp_path / "copy")
    assert not os.environ[VARIABLE], "LiteLLM must not be pointed at a folder without the file"
    assert CL100K in caplog.text


def test_another_corrupt_file_is_reported_but_does_not_block_the_repair(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bundled = bundle(tmp_path, cl100k=DAMAGED, other=CORRUPT)
    tokenizer.use_bundled_tokenizers(bundled, tmp_path / "copy")
    assert contents(tmp_path / "copy") == {CL100K: GOOD}
    assert OTHER in caplog.text


@pytest.mark.parametrize("problem", ["bundled", "copy"])
def test_an_unusable_folder_is_reported(
    problem: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)
    bundled = bundle(tmp_path, cl100k=DAMAGED) if problem == "copy" else tmp_path / "nowhere"
    (tmp_path / "copy").write_bytes(b"a file, not a folder")
    tokenizer.use_bundled_tokenizers(bundled, tmp_path / "copy")
    assert not os.environ[VARIABLE]
    assert "tokenizer" in caplog.text
