"""The database file: location, schema upgrades and transactions."""

from __future__ import annotations

import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from harness.storage import Database, database, database_path

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("env", "folder"),
    [
        ({}, ROOT / "data"),
        ({"HARNESS_DATA_DIR": ""}, ROOT / "data"),
        ({"HARNESS_DATA_DIR": "./elsewhere"}, ROOT / "elsewhere"),
    ],
)
def test_path_starts_at_the_project_root(env: dict[str, str], folder: Path) -> None:
    assert database_path(env) == folder / "harness.db"


def test_absolute_data_folder_is_used_as_is(tmp_path: Path) -> None:
    assert database_path({"HARNESS_DATA_DIR": str(tmp_path)}) == tmp_path / "harness.db"


def test_made_up_runs_have_a_file_of_their_own(tmp_path: Path) -> None:
    env = {"HARNESS_DATA_DIR": str(tmp_path)}
    assert database_path(env, made_up=True) == tmp_path / "demo.db"


def test_a_failed_transaction_leaves_nothing_behind(tmp_path: Path) -> None:
    db = Database(tmp_path / "new folder" / "harness.db")
    with pytest.raises(ZeroDivisionError), db.transaction() as connection:
        connection.execute("CREATE TABLE extra (id INTEGER)")
        _ = 1 / 0
    with db.transaction() as connection:
        found = connection.execute("SELECT * FROM sqlite_master WHERE name = 'extra'").fetchall()
    assert found == []


def test_upgrade_runs_only_the_new_steps_and_keeps_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "harness.db"
    monkeypatch.setattr(database, "_MIGRATIONS", (("CREATE TABLE a (x)",),))
    with Database(path).transaction() as connection:
        connection.execute("INSERT INTO a VALUES (1)")

    steps = (("CREATE TABLE a (x)",), ("ALTER TABLE a ADD COLUMN y DEFAULT 2",))
    monkeypatch.setattr(database, "_MIGRATIONS", steps)
    for _ in range(2):
        with Database(path).transaction() as connection:
            assert [tuple(row) for row in connection.execute("SELECT x, y FROM a")] == [(1, 2)]


def test_a_failed_upgrade_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "harness.db"
    monkeypatch.setattr(database, "_MIGRATIONS", (("CREATE TABLE a (x)", "not sql"),))
    with pytest.raises(sqlite3.OperationalError):
        Database(path)
    monkeypatch.setattr(database, "_MIGRATIONS", (("CREATE TABLE a (x)",),))
    Database(path)


def test_a_database_from_a_newer_harness_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "harness.db"
    Database(path)
    monkeypatch.setattr(database, "_MIGRATIONS", ())
    with pytest.raises(RuntimeError, match="update the harness"):
        Database(path)


def test_first_start_in_several_threads_at_once(tmp_path: Path) -> None:
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(Database, [tmp_path / "harness.db"] * 4))


def test_a_busy_writer_does_not_keep_another_one_waiting(tmp_path: Path) -> None:
    base = Database(tmp_path / "harness.db")
    started, done = threading.Event(), threading.Event()

    def write_all_the_time() -> None:
        while not done.is_set():
            with base.transaction():
                started.set()
                time.sleep(0.02)

    with ThreadPoolExecutor(1) as pool:
        busy = pool.submit(write_all_the_time)
        assert started.wait(5)
        try:
            begin = time.monotonic()
            for _ in range(5):
                with base.transaction():
                    pass
            waited = time.monotonic() - begin
        finally:
            done.set()
        busy.result()
    assert waited < 3


def test_a_writer_that_gives_up_leaves_the_queue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = Database(tmp_path / "harness.db")
    monkeypatch.setattr(database, "_MAX_WAIT_S", 0.05)
    with base.transaction(), pytest.raises(sqlite3.OperationalError), base.transaction():
        pass
    with base.transaction():
        pass
