"""The search index: vectors and marks of words, by the IDs of mails, Slack days and notes. It holds no text."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from harness.schemas.search import IndexedDocument, IndexedPassage, PassageKey, SearchSource
from harness.storage.database import Database


class SearchRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def fingerprints(self, source: SearchSource) -> dict[str, str]:
        """By the ID of the document."""
        with self._database.read() as connection:
            rows = connection.execute(
                "SELECT id, fingerprint FROM search_documents WHERE source = ?", (source,)
            ).fetchall()
        return {row["id"]: row["fingerprint"] for row in rows}

    def save(self, documents: Sequence[IndexedDocument]) -> None:
        """Each one replaces what there was of it."""
        with self._database.transaction() as connection:
            for document in documents:
                own = (document.source, document.id)
                _delete(connection, [own])
                connection.execute(
                    "INSERT INTO search_documents (source, id, happened_at, fingerprint) VALUES (?, ?, ?, ?)",
                    (*own, _utc(document.happened_at), document.fingerprint),
                )
                connection.executemany(
                    "INSERT INTO search_passages (source, document_id, number, vector, words)"
                    " VALUES (?, ?, ?, ?, ?)",
                    [
                        (*own, number, passage.vector, passage.words)
                        for number, passage in enumerate(document.passages)
                    ],
                )

    def passages(
        self, sources: Iterable[SearchSource], prefix: str
    ) -> list[tuple[PassageKey, IndexedPassage]]:
        """Of the documents whose fingerprint starts with `prefix`."""
        wanted = [source.value for source in sources]
        marks = ", ".join("?" * len(wanted))
        query = (
            "SELECT p.source, p.document_id, p.number, p.vector, p.words FROM search_passages p"  # noqa: S608
            " JOIN search_documents d ON d.source = p.source AND d.id = p.document_id"
            f" WHERE p.source IN ({marks}) AND substr(d.fingerprint, 1, ?) = ?"
        )
        with self._database.read() as connection:
            rows = connection.execute(query, (*wanted, len(prefix), prefix)).fetchall()
        return [
            (
                PassageKey.model_construct(
                    source=SearchSource(row["source"]),
                    document_id=row["document_id"],
                    number=row["number"],
                ),
                IndexedPassage.model_construct(vector=row["vector"], words=row["words"]),
            )
            for row in rows
        ]

    def counts(self) -> dict[SearchSource, int]:
        """Documents that can be found."""
        with self._database.read() as connection:
            rows = connection.execute(
                "SELECT source, COUNT(DISTINCT document_id) AS count FROM search_passages GROUP BY source"
            ).fetchall()
        return {SearchSource(row["source"]): row["count"] for row in rows}

    def delete(self, source: SearchSource, document_ids: Iterable[str]) -> None:
        with self._database.transaction() as connection:
            _delete(connection, [(source, document_id) for document_id in document_ids])

    def delete_source(self, source: SearchSource) -> None:
        with self._database.transaction() as connection:
            connection.execute("DELETE FROM search_passages WHERE source = ?", (source,))
            connection.execute("DELETE FROM search_documents WHERE source = ?", (source,))

    def delete_before(self, cutoff: datetime) -> int:
        """Mail and Slack from before `cutoff`. A note is found for as long as it is there."""
        with self._database.transaction() as connection:
            old = connection.execute(
                "SELECT source, id FROM search_documents WHERE source != ? AND happened_at < ?",
                (SearchSource.NOTE, _utc(cutoff)),
            ).fetchall()
            _delete(connection, [(row["source"], row["id"]) for row in old])
        return len(old)

    def delete_all(self) -> int:
        with self._database.transaction() as connection:
            connection.execute("DELETE FROM search_passages")
            return connection.execute("DELETE FROM search_documents").rowcount


def _delete(connection: sqlite3.Connection, keys: Sequence[tuple[str, str]]) -> None:
    connection.executemany("DELETE FROM search_passages WHERE source = ? AND document_id = ?", keys)
    connection.executemany("DELETE FROM search_documents WHERE source = ? AND id = ?", keys)


def _utc(at: datetime) -> str:
    """Always in the same form, so that the texts can be compared."""
    return at.astimezone(UTC).isoformat(timespec="seconds")
