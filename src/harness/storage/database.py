"""The harness database file: where it is, its tables, and transactions on it."""

from __future__ import annotations

import os
import sqlite3
import threading
from collections import deque
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from functools import partial
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]

# One entry per schema version. Only append: databases that ran an entry will not run it again.
_MIGRATIONS: tuple[tuple[str, ...], ...] = (
    (
        """
        CREATE TABLE model_calls (
            id INTEGER PRIMARY KEY,
            run_id TEXT,
            model TEXT NOT NULL,
            status TEXT NOT NULL,
            queue_wait_s REAL NOT NULL,
            duration_s REAL NOT NULL,
            prompt_tokens INTEGER,
            output_tokens INTEGER,
            error_type TEXT,
            finished_at TEXT NOT NULL
        ) STRICT
        """,
        """
        CREATE TABLE tool_calls (
            id INTEGER PRIMARY KEY,
            run_id TEXT,
            agent TEXT NOT NULL,
            tool TEXT NOT NULL,
            status TEXT NOT NULL,
            duration_s REAL NOT NULL,
            args TEXT NOT NULL,
            result_sha256 TEXT,
            error_type TEXT,
            finished_at TEXT NOT NULL
        ) STRICT
        """,
        """
        CREATE TABLE tasks (
            position INTEGER PRIMARY KEY,
            id TEXT NOT NULL UNIQUE,
            run_id TEXT NOT NULL,
            agent TEXT NOT NULL,
            goal TEXT NOT NULL,
            status TEXT NOT NULL,
            error_type TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT
        ) STRICT
        """,
        "CREATE INDEX model_calls_run ON model_calls (run_id)",
        "CREATE INDEX tool_calls_run ON tool_calls (run_id)",
        "CREATE INDEX tasks_run ON tasks (run_id)",
    ),
    (
        """
        CREATE TABLE briefings (
            day TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            content TEXT NOT NULL
        ) STRICT
        """,
    ),
    (
        """
        CREATE TABLE critic_flags (
            id INTEGER PRIMARY KEY,
            run_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            detail TEXT NOT NULL,
            email_id TEXT,
            created_at TEXT NOT NULL
        ) STRICT
        """,
        "CREATE INDEX critic_flags_run ON critic_flags (run_id)",
    ),
    (
        """
        CREATE TABLE chat_turns (
            position INTEGER PRIMARY KEY,
            id TEXT NOT NULL UNIQUE,
            session_id TEXT NOT NULL,
            run_id TEXT NOT NULL,
            asked_at TEXT NOT NULL,
            made_up INTEGER NOT NULL,
            question TEXT NOT NULL,
            email TEXT,
            news TEXT,
            chat TEXT,
            embed_model TEXT,
            vector BLOB
        ) STRICT
        """,
        "CREATE INDEX chat_turns_session ON chat_turns (session_id)",
    ),
    ("ALTER TABLE chat_turns ADD COLUMN slack TEXT",),
    ("CREATE TABLE settings (name TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT",),
    (
        """
        CREATE TABLE outside_sends (
            id INTEGER PRIMARY KEY,
            ai TEXT NOT NULL,
            title TEXT NOT NULL,
            characters INTEGER NOT NULL,
            status TEXT NOT NULL,
            sent_at TEXT NOT NULL
        ) STRICT
        """,
    ),
    (
        """
        CREATE TABLE feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            verdict TEXT NOT NULL,
            email_id TEXT NOT NULL,
            sender TEXT NOT NULL,
            subject TEXT NOT NULL,
            ai_text TEXT NOT NULL,
            user_text TEXT NOT NULL,
            model TEXT NOT NULL,
            created_at TEXT NOT NULL
        ) STRICT
        """,
    ),
    (
        """
        CREATE TABLE notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            kind TEXT NOT NULL,
            person TEXT NOT NULL,
            from_mail INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            until TEXT
        ) STRICT
        """,
    ),
    (
        """
        CREATE TABLE search_documents (
            source TEXT NOT NULL,
            id TEXT NOT NULL,
            happened_at TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            PRIMARY KEY (source, id)
        ) STRICT
        """,
        """
        CREATE TABLE search_passages (
            source TEXT NOT NULL,
            document_id TEXT NOT NULL,
            number INTEGER NOT NULL,
            vector BLOB NOT NULL,
            words BLOB NOT NULL,
            PRIMARY KEY (source, document_id, number)
        ) STRICT
        """,
    ),
    (
        """
        CREATE TABLE spans (
            id INTEGER PRIMARY KEY,
            run_id TEXT NOT NULL,
            span_id TEXT NOT NULL,
            parent_id TEXT,
            kind TEXT NOT NULL,
            name TEXT NOT NULL,
            agent TEXT,
            status TEXT NOT NULL,
            error_type TEXT,
            waited_s REAL,
            prompt_tokens INTEGER,
            output_tokens INTEGER,
            started_at TEXT NOT NULL,
            ended_at TEXT NOT NULL
        ) STRICT
        """,
        "CREATE INDEX spans_run ON spans (run_id)",
    ),
)


DEMO_FILE = "demo.db"
_MAX_WAIT_S = 30
"""For a turn to write. Only a transaction inside another one should ever take that long."""


def database_path(env: Mapping[str, str] | None = None, *, made_up: bool = False) -> Path:
    """`harness.db` in HARNESS_DATA_DIR. A relative folder starts at the project root. Runs on made-up data
    have a file of their own, `demo.db`, so that they can be shown to other people."""
    source = os.environ if env is None else env
    name = DEMO_FILE if made_up else "harness.db"
    return PROJECT_ROOT / (source.get("HARNESS_DATA_DIR") or "data") / name


class _WriteQueue:
    """Lets the threads of this process write in the order in which they asked.

    SQLite only tries again every now and then, so a thread that writes all the time can keep another one
    waiting until that gives up."""

    def __init__(self) -> None:
        self._mutex = threading.Lock()
        self._busy = False
        self._waiting: deque[threading.Event] = deque()

    @contextmanager
    def turn(self) -> Iterator[None]:
        with self._mutex:
            mine = threading.Event()
            if self._busy:
                self._waiting.append(mine)
            else:
                self._busy = True
                mine.set()
        try:
            if not mine.wait(_MAX_WAIT_S):
                raise sqlite3.OperationalError("other writers took too long")
            yield
        finally:
            self._leave(mine)

    def _leave(self, mine: threading.Event) -> None:
        with self._mutex:
            if mine in self._waiting:  # gave up before its turn
                self._waiting.remove(mine)
            elif self._waiting:
                self._waiting.popleft().set()
            else:
                self._busy = False


class Database:
    """Opens a connection per transaction, so any thread or event loop can use the same instance."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._writes = _WriteQueue()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Commit when the block ends, roll back if it raises. Waits for the other
        writers of this process, and then up to 5 s for those of another one. Not inside another one."""
        connect = partial(sqlite3.connect, self.path, timeout=5, isolation_level=None)
        with self._writes.turn(), closing(connect()) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.rollback()
                raise
            connection.commit()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """For reading only: a write in the block fails. All its queries see the same state. Keep it
        short, because writers cannot commit until it ends."""
        with closing(sqlite3.connect(self.path, timeout=5, isolation_level=None)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA query_only = ON")
            connection.execute("BEGIN")
            yield connection

    def compact(self) -> None:
        """Rebuild the file from its live rows. Else the text of deleted and changed rows stays readable
        in it, and SQLite's `secure_delete` misses some copies."""
        connect = partial(sqlite3.connect, self.path, timeout=5, isolation_level=None)
        with self._writes.turn(), closing(connect()) as connection:
            connection.execute("PRAGMA temp_store = MEMORY")  # no second copy in the temp folder
            connection.execute("VACUUM")

    def _migrate(self) -> None:
        with self.transaction() as connection:
            version: int = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > len(_MIGRATIONS):
                raise RuntimeError(
                    f"database schema is version {version}, but this harness only knows"
                    f" {len(_MIGRATIONS)}: update the harness"
                )
            for statements in _MIGRATIONS[version:]:
                for statement in statements:
                    connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {len(_MIGRATIONS)}")
