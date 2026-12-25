"""Chat turns, and the vector of each one for finding it again."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from datetime import datetime

from harness.schemas import ChatTurn
from harness.storage.database import Database

_TURN = "id, session_id, run_id, asked_at, made_up, question, email, slack, news, chat"


class ChatRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, turn: ChatTurn) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO chat_turns (id, session_id, run_id, asked_at, made_up, question,
                    email, slack, news, chat)
                VALUES (:id, :session_id, :run_id, :asked_at, :made_up, :question,
                    :email, :slack, :news, :chat)
                """,
                turn.model_dump(mode="json"),
            )

    def of_session(self, session_id: str, limit: int) -> list[ChatTurn]:
        """The last `limit` turns, oldest first."""
        return self._last("session_id = ?", (session_id,), limit)

    def before_session(self, session_id: str, *, made_up: bool, limit: int) -> list[ChatTurn]:
        """The last `limit` turns of other chats, oldest first."""
        return self._last("session_id != ? AND made_up = ?", (session_id, made_up), limit)

    def without_vector(self, model: str, *, made_up: bool, limit: int) -> list[ChatTurn]:
        """The last `limit` turns that have no vector from this model, oldest first."""
        return self._last("embed_model IS NOT ? AND made_up = ?", (model, made_up), limit)

    def save_vectors(self, model: str, vectors: Mapping[str, bytes]) -> None:
        """`vectors` by the ID of the turn."""
        with self._database.transaction() as connection:
            connection.executemany(
                "UPDATE chat_turns SET embed_model = ?, vector = ? WHERE id = ?",
                [(model, vector, turn_id) for turn_id, vector in vectors.items()],
            )

    def vectors(self, model: str, *, made_up: bool) -> dict[str, bytes]:
        with self._database.read() as connection:
            rows = connection.execute(
                "SELECT id, vector FROM chat_turns WHERE embed_model = ? AND made_up = ?",
                (model, made_up),
            ).fetchall()
        return {row["id"]: row["vector"] for row in rows}

    def get(self, turn_ids: Sequence[str]) -> list[ChatTurn]:
        """In the order of `turn_ids`. Unknown ones are left out."""
        with self._database.read() as connection:
            rows = [
                connection.execute(
                    f"SELECT {_TURN} FROM chat_turns WHERE id = ?",  # noqa: S608
                    (turn_id,),
                ).fetchone()
                for turn_id in turn_ids
            ]
        return [_to_turn(row) for row in rows if row]

    def delete_all(self, *, made_up: bool) -> int:
        with self._database.transaction() as connection:
            return connection.execute(
                "DELETE FROM chat_turns WHERE made_up = ?", (made_up,)
            ).rowcount

    def delete_before(self, cutoff: datetime) -> int:
        """Delete the turns from before `cutoff`, with their vectors. Returns how many."""
        with self._database.transaction() as connection:
            return connection.execute(
                "DELETE FROM chat_turns WHERE datetime(asked_at) < datetime(?)",
                (cutoff.isoformat(),),
            ).rowcount

    def _last(self, where: str, values: tuple[object, ...], limit: int) -> list[ChatTurn]:
        query = f"SELECT {_TURN} FROM chat_turns WHERE {where} ORDER BY position DESC LIMIT ?"  # noqa: S608
        with self._database.read() as connection:
            rows = connection.execute(query, (*values, limit)).fetchall()
        return [_to_turn(row) for row in reversed(rows)]


def _to_turn(row: sqlite3.Row) -> ChatTurn:
    return ChatTurn.model_validate(dict(row))
