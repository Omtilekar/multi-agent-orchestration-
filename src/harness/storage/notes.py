"""What the user wants the AI to remember."""

from __future__ import annotations

from datetime import datetime

from harness.schemas import Note
from harness.storage.database import Database


class NoteRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, note: Note) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                "INSERT INTO notes (text, kind, person, from_mail, created_at, until)"
                " VALUES (:text, :kind, :person, :from_mail, :created_at, :until)",
                note.model_dump(mode="json"),
            )

    def change(self, note: Note) -> bool:
        """False if it is no longer there. When and how it was made stays."""
        with self._database.transaction() as connection:
            changed = connection.execute(
                "UPDATE notes SET text = :text, kind = :kind, person = :person, until = :until WHERE id = :id",
                note.model_dump(mode="json"),
            ).rowcount
        return changed > 0

    def all(self) -> list[Note]:
        """Oldest first, also those whose time is over."""
        with self._database.read() as connection:
            rows = connection.execute(
                "SELECT id, text, kind, person, from_mail, created_at, until FROM notes ORDER BY id"
            ).fetchall()
        return [
            Note.model_validate({**dict(row), "from_mail": bool(row["from_mail"])}) for row in rows
        ]

    def delete(self, note_id: int) -> None:
        with self._database.transaction() as connection:
            connection.execute("DELETE FROM notes WHERE id = ?", (note_id,))

    def delete_all(self) -> int:
        with self._database.transaction() as connection:
            return connection.execute("DELETE FROM notes").rowcount

    def delete_expired(self, now: datetime) -> int:
        with self._database.transaction() as connection:
            return connection.execute(
                "DELETE FROM notes WHERE datetime(until) <= datetime(?)", (now.isoformat(),)
            ).rowcount
