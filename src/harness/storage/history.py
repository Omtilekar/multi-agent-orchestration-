"""Reads past runs for the dashboard. Never writes."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ValidationError

from harness.schemas import (
    AgentActivity,
    Briefing,
    CallEntry,
    CriticFlag,
    DayCount,
    EmailSource,
    FlagEntry,
    HistoryPage,
    HistoryTotals,
    RunSummary,
    SpanRecord,
    Task,
)
from harness.storage.database import Database
from harness.storage.tasks import to_task

PAGE_SIZE = 50
# Longer than one model call may take, so a slow run does not look like a crashed one.
UNFINISHED_AFTER = timedelta(hours=1)

_RUNS = """
    WITH activity (run_id, started, ended, found) AS (
        SELECT run_id, julianday(created_at),
            julianday(coalesce(finished_at, started_at, created_at)),
            has_words(run_id, agent, goal, status, error_type)
        FROM tasks
        UNION ALL
        SELECT run_id, julianday(finished_at) - duration_s / 86400, julianday(finished_at),
            has_words(run_id, agent, tool, readable(args), status, error_type)
        FROM tool_calls
        UNION ALL
        SELECT run_id, julianday(finished_at) - duration_s / 86400, julianday(finished_at),
            has_words(run_id, model, status, error_type)
        FROM model_calls
        UNION ALL
        SELECT run_id, julianday(created_at), julianday(created_at),
            has_words(run_id, kind, detail, email_id)
        FROM critic_flags
    ),
    runs AS (
        SELECT run_id, min(started) AS started, max(ended) AS ended, max(found) AS found
        FROM activity WHERE run_id IS NOT NULL GROUP BY run_id
    ),
    task_counts AS (
        SELECT run_id, sum(status IN ('queued', 'running')) AS open, sum(status = 'failed') AS failed,
            sum(status = 'cancelled') AS cancelled, sum(status = 'partial') AS partial
        FROM tasks GROUP BY run_id
    ),
    tool_counts AS (
        SELECT run_id, count(*) AS calls, sum(status = 'error') AS failed,
            sum(status = 'cancelled') AS cancelled
        FROM tool_calls GROUP BY run_id
    ),
    summaries AS (
        SELECT runs.run_id, started, ended, found,
            coalesce(tool_counts.calls, 0) AS tool_calls,
            CASE
                WHEN task_counts.open > 0 AND ended < julianday(:unfinished_before) THEN 'unfinished'
                WHEN task_counts.open > 0 THEN 'running'
                -- A failed tool call matters only if there is no task that says how it ended.
                WHEN coalesce(task_counts.failed, tool_counts.failed) > 0 THEN 'failed'
                WHEN coalesce(task_counts.cancelled, tool_counts.cancelled) > 0 THEN 'cancelled'
                WHEN task_counts.partial > 0 THEN 'partial'
                ELSE 'done'
            END AS status
        FROM runs LEFT JOIN task_counts USING (run_id) LEFT JOIN tool_counts USING (run_id)
    )
    SELECT run_id, status, tool_calls,
        strftime('%Y-%m-%dT%H:%M:%fZ', started) AS started_at,
        strftime('%Y-%m-%dT%H:%M:%fZ', ended) AS ended_at,
        (SELECT goal FROM tasks WHERE run_id = summaries.run_id ORDER BY position LIMIT 1) AS goal,
        (SELECT json_group_array(agent) FROM (
            SELECT agent FROM tasks WHERE run_id = summaries.run_id
            GROUP BY agent ORDER BY min(position))) AS agents,
        (SELECT count(*) FROM model_calls WHERE run_id = summaries.run_id) AS model_calls,
        (SELECT count(*) FROM critic_flags WHERE run_id = summaries.run_id) AS flags
    FROM summaries
"""
_CALLS = """
    SELECT * FROM (
        SELECT 'tool' AS kind, id, run_id, agent, tool AS name, status, duration_s,
            NULL AS queue_wait_s, NULL AS prompt_tokens, NULL AS output_tokens,
            readable(args) AS args, result_sha256, error_type, finished_at
        FROM tool_calls
        UNION ALL
        SELECT 'model', id, run_id, NULL, model, status, duration_s,
            queue_wait_s, prompt_tokens, output_tokens, NULL, NULL, error_type, finished_at
        FROM model_calls
    )
"""


@dataclass(frozen=True)
class Search:
    """Which entries to show. A search finds an entry if one of its records holds all the words."""

    words: str = ""
    since: datetime | None = None
    status: str | None = None


class HistoryRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def runs(self, search: Search, page: int = 1) -> HistoryPage[RunSummary]:
        """Newest first. A run counts as in the period if anything happened in it since then."""
        where = """
            WHERE found AND (:since IS NULL OR ended >= julianday(:since))
                AND (:status IS NULL OR status = :status)
        """
        with self._read(search.words) as connection:
            rows, total, number = _page(
                connection, _RUNS + where, "ORDER BY started_at DESC, run_id", _values(search), page
            )
        return _as_page([_to_run(row) for row in rows], total, number)

    def totals(self, since: datetime) -> HistoryTotals:
        """What happened since then. A run counts on the day it started, in the PC's time zone."""
        by_day = f"""
            SELECT date(started_at, 'localtime') AS day, count(*) AS runs,
                sum(status IN ('failed', 'unfinished')) AS failed
            FROM ({_RUNS}) WHERE julianday(started_at) >= julianday(:since)
            GROUP BY day ORDER BY day
        """  # noqa: S608  (our own text only)
        counts = """
            SELECT
                (SELECT count(*) FROM tool_calls
                    WHERE julianday(finished_at) >= julianday(:since)) AS tool_calls,
                (SELECT count(*) FROM model_calls
                    WHERE julianday(finished_at) >= julianday(:since)) AS model_calls,
                (SELECT count(DISTINCT email_id) FROM critic_flags WHERE kind = 'withheld'
                    AND julianday(created_at) >= julianday(:since)) AS withheld
        """
        values = _values(Search(since=since))
        with self._read() as connection:
            days = [
                DayCount.model_validate(dict(row)) for row in connection.execute(by_day, values)
            ]
            row = connection.execute(counts, values).fetchone()
        return HistoryTotals(runs=sum(day.runs for day in days), days=days, **dict(row))

    def agents(self, since: datetime) -> list[AgentActivity]:
        """What each agent did since then. Those at work come first, then the one that worked last."""
        query = """
            WITH recent AS (
                SELECT agent, run_id, goal, position,
                    julianday(finished_at) - julianday(coalesce(started_at, created_at)) AS days,
                    coalesce(finished_at, started_at, created_at) AS active_at,
                    CASE WHEN status IN ('queued', 'running') AND
                        julianday(coalesce(started_at, created_at)) < julianday(:unfinished_before)
                        THEN 'unfinished' ELSE status END AS status
                FROM tasks
                WHERE julianday(coalesce(finished_at, started_at, created_at)) >= julianday(:since)
            ),
            ranked AS (
                SELECT *, row_number() OVER (
                    PARTITION BY agent ORDER BY status = 'running' DESC, position DESC) AS place
                FROM recent
            )
            SELECT agent, last.status, last.run_id, last.goal, last.active_at,
                count(*) AS tasks, sum(recent.status IN ('failed', 'unfinished')) AS failed,
                max(0, avg(CASE WHEN recent.status IN ('done', 'partial') THEN days END) * 86400)
                    AS average_s
            FROM recent JOIN (SELECT agent, status, run_id, goal, active_at FROM ranked WHERE place = 1)
                AS last USING (agent)
            GROUP BY agent
            ORDER BY last.status = 'running' DESC, julianday(last.active_at) DESC, agent
        """
        with self._read() as connection:
            rows = connection.execute(query, _values(Search(since=since))).fetchall()
        return [AgentActivity.model_validate(dict(row)) for row in rows]

    def run(self, run_id: str) -> RunSummary | None:
        with self._read() as connection:
            row = connection.execute(
                f"{_RUNS} WHERE run_id = :run_id", {**_values(Search()), "run_id": run_id}
            ).fetchone()
        return _to_run(row) if row else None

    def tasks(self, search: Search, page: int = 1) -> HistoryPage[Task]:
        """Newest first. The status can also be `unfinished`, as for runs."""
        query = """
            SELECT * FROM tasks
            WHERE has_words(run_id, agent, goal, status, error_type)
                AND (:since IS NULL OR julianday(coalesce(finished_at, created_at)) >= julianday(:since))
                AND (:status IS NULL OR :status = CASE
                    WHEN status IN ('queued', 'running') AND julianday(coalesce(started_at, created_at))
                        < julianday(:unfinished_before) THEN 'unfinished'
                    ELSE status END)
        """
        with self._read(search.words) as connection:
            rows, total, number = _page(
                connection, query, "ORDER BY position DESC", _values(search), page
            )
        return _as_page([to_task(row) for row in rows], total, number)

    def calls(self, search: Search, page: int = 1) -> HistoryPage[CallEntry]:
        """Tool and model calls together, newest first."""
        where = """
            WHERE has_words(run_id, kind, agent, name, status, args, error_type)
                AND (:since IS NULL OR julianday(finished_at) >= julianday(:since))
                AND (:status IS NULL OR status = :status)
        """
        order = "ORDER BY julianday(finished_at) DESC, kind, id DESC"
        with self._read(search.words) as connection:
            rows, total, number = _page(connection, _CALLS + where, order, _values(search), page)
        return _as_page([_to_call(row) for row in rows], total, number)

    def run_calls(self, run_id: str) -> list[CallEntry]:
        """In the order they finished."""
        with self._read() as connection:
            rows = connection.execute(
                f"{_CALLS} WHERE run_id = ? ORDER BY julianday(finished_at), kind, id", (run_id,)
            ).fetchall()
        return [_to_call(row) for row in rows]

    def run_tasks(self, run_id: str) -> list[Task]:
        with self._read() as connection:
            rows = connection.execute(
                "SELECT * FROM tasks WHERE run_id = ? ORDER BY position", (run_id,)
            ).fetchall()
        return [to_task(row) for row in rows]

    def run_spans(self, run_id: str) -> list[SpanRecord]:
        """The finished steps of a run, in the order in which they started."""
        with self._read() as connection:
            rows = connection.execute(
                """
                SELECT run_id, span_id, parent_id, kind, name, agent, status, error_type,
                    waited_s, prompt_tokens, output_tokens, started_at, ended_at
                FROM spans WHERE run_id = ? ORDER BY julianday(started_at), id
                """,
                (run_id,),
            ).fetchall()
        return [SpanRecord.model_validate(dict(row)) for row in rows]

    def flags(self, search: Search, page: int = 1) -> HistoryPage[FlagEntry]:
        """Newest first. `search.status` is the kind of flag."""
        query = """
            SELECT run_id, kind, detail, email_id, created_at FROM critic_flags
            WHERE (:since IS NULL OR julianday(created_at) >= julianday(:since))
                AND (:status IS NULL OR kind = :status)
            ORDER BY julianday(created_at) DESC, id DESC
        """
        with self._read() as connection:
            rows = connection.execute(query, _values(search)).fetchall()
            emails = _briefing_emails(connection)
        words = search.words.casefold().split()
        # Searched here and not in SQL, because the sender and subject come out of the briefings.
        found = [entry for entry in _to_flags(rows, emails) if _holds(words, _flag_texts(entry))]
        number = _existing_page(page, len(found))
        start = (number - 1) * PAGE_SIZE
        return _as_page(found[start : start + PAGE_SIZE], len(found), number)

    def stopped(self, since: datetime) -> list[FlagEntry]:
        """What was kept from the AI, doubted or blocked since then, newest first. The mail is sorted again and again,
        so each finding about the same email or in the same words counts once."""
        with self._read() as connection:
            rows = connection.execute(
                """
                SELECT run_id, kind, detail, email_id, max(julianday(created_at)), created_at
                FROM critic_flags
                WHERE kind IN ('withheld', 'doubtful', 'blocked')
                    AND julianday(created_at) >= julianday(?)
                GROUP BY kind, coalesce(email_id, run_id || detail)
                ORDER BY julianday(created_at) DESC, id DESC
                """,
                (since.isoformat(),),
            ).fetchall()
            flags = [{key: row[key] for key in _FLAG_COLUMNS} for row in rows]
            return _to_flags(flags, _briefing_emails(connection))

    def run_flags(self, run_id: str) -> list[FlagEntry]:
        with self._read() as connection:
            rows = connection.execute(
                "SELECT run_id, kind, detail, email_id, created_at FROM critic_flags"
                " WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
            return _to_flags(rows, _briefing_emails(connection))

    @contextmanager
    def _read(self, search: str = "") -> Iterator[sqlite3.Connection]:
        words = search.casefold().split()
        with self._database.read() as connection:
            # In Python, because SQLite ignores case only for the letters A to Z.
            connection.create_function("has_words", -1, lambda *texts: _holds(words, texts))
            connection.create_function("readable", 1, readable_args, deterministic=True)
            yield connection


def readable_args(args: str) -> str:
    """The log keeps other letters than A to Z as codes such as \\u00e9. Turn them back, also if the JSON
    was cut and does not parse."""

    def letters(codes: re.Match[str]) -> str:
        return str(json.loads(f'"{codes[0]}"'))

    text = re.sub(r"(?:\\u[0-9a-fA-F]{4})+", letters, args)
    return text.encode(errors="replace").decode()  # half of a pair, if it was cut in the middle


def _holds(words: Sequence[str], texts: Sequence[str | None]) -> bool:
    if not words:
        return True
    text = "\n".join(text for text in texts if text).casefold()
    return all(word in text for word in words)


def _values(search: Search) -> dict[str, Any]:
    return {
        "since": search.since.isoformat() if search.since else None,
        "status": search.status,
        "unfinished_before": (datetime.now(UTC) - UNFINISHED_AFTER).isoformat(),
    }


def _page(
    connection: sqlite3.Connection, query: str, order: str, values: dict[str, Any], page: int
) -> tuple[list[sqlite3.Row], int, int]:
    """The rows of that page, how many there are in all, and the page: the last one if it is too high."""
    # The only text put into the query is our own, never a value.
    total: int = connection.execute(f"SELECT count(*) FROM ({query})", values).fetchone()[0]  # noqa: S608
    number = _existing_page(page, total)
    limits = {"limit": PAGE_SIZE, "offset": (number - 1) * PAGE_SIZE}
    rows = connection.execute(f"{query} {order} LIMIT :limit OFFSET :offset", {**values, **limits})
    return rows.fetchall(), total, number


def _pages(total: int) -> int:
    return max(1, -(-total // PAGE_SIZE))


def _existing_page(page: int, total: int) -> int:
    return min(max(page, 1), _pages(total))


def _as_page[Entry: BaseModel](entries: list[Entry], total: int, number: int) -> HistoryPage[Entry]:
    return HistoryPage(entries=entries, total=total, number=number, pages=_pages(total))


def _to_run(row: sqlite3.Row) -> RunSummary:
    return RunSummary.model_validate({**dict(row), "agents": json.loads(row["agents"])})


def _to_call(row: sqlite3.Row) -> CallEntry:
    values = dict(row)
    del values["id"]
    return CallEntry.model_validate(values)


_FLAG_COLUMNS = ("run_id", "kind", "detail", "email_id", "created_at")


def _to_flags(
    rows: Sequence[sqlite3.Row | dict[str, Any]], emails: dict[tuple[str, str], EmailSource]
) -> list[FlagEntry]:
    flags = [CriticFlag.model_validate(dict(row)) for row in rows]
    return [
        FlagEntry(flag=flag, email=emails.get((flag.run_id, flag.email_id or ""))) for flag in flags
    ]


def _briefing_emails(connection: sqlite3.Connection) -> dict[tuple[str, str], EmailSource]:
    """The emails in the saved briefings, by run and email ID."""
    emails = {}
    for row in connection.execute("SELECT content FROM briefings"):
        try:
            briefing = Briefing.model_validate_json(row["content"])
        except ValidationError:  # saved by an older version: the flag is shown without the subject
            continue
        for source in briefing.email.sources:
            emails[briefing.run_id, source.email_id] = source
    return emails


def _flag_texts(entry: FlagEntry) -> list[str | None]:
    flag, email = entry.flag, entry.email
    texts = [flag.run_id, flag.kind, flag.detail, flag.email_id]
    return [*texts, email.sender, email.subject] if email else texts
