"""The record of what went to the AI of another company."""

from __future__ import annotations

from datetime import datetime

from harness.schemas import OutsideSend, SendStatus
from harness.storage.database import Database


class OutsideRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, send: OutsideSend) -> int:
        """Returns the number of the row."""
        with self._database.transaction() as connection:
            row = connection.execute(
                """
                INSERT INTO outside_sends (ai, title, characters, status, sent_at)
                VALUES (:ai, :title, :characters, :status, :sent_at) RETURNING id
                """,
                send.model_dump(mode="json"),
            ).fetchone()
        return int(row["id"])

    def finish(self, row: int, status: SendStatus) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                "UPDATE outside_sends SET status = ? WHERE id = ?", (status.value, row)
            )

    def latest(self, limit: int) -> list[OutsideSend]:
        """The newest first."""
        with self._database.read() as connection:
            rows = connection.execute(
                "SELECT ai, title, characters, status, sent_at FROM outside_sends"
                " ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [OutsideSend.model_validate(dict(row)) for row in rows]

    def delete_before(self, cutoff: datetime) -> int:
        with self._database.transaction() as connection:
            return connection.execute(
                "DELETE FROM outside_sends WHERE datetime(sent_at) < datetime(?)",
                (cutoff.isoformat(),),
            ).rowcount
