"""Postgres event ledger for the relay service layer.

Every publish, delivery, acknowledgement, nack, and cancel
that passes through the service is mirrored into the
``relay_events`` table with the pinned pg8000 driver. The
channel ledger stays the delivery source of truth; this table
is the durable operational record operators query afterwards.
"""

from __future__ import annotations

import pg8000.native

from relay_service.config import ServiceConfig

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS relay_events ("
    "id BIGSERIAL PRIMARY KEY, kind TEXT NOT NULL, "
    "message_id TEXT NOT NULL, topic TEXT NOT NULL, "
    "detail TEXT NOT NULL DEFAULT '', "
    "created_at TIMESTAMPTZ NOT NULL DEFAULT now())"
)


class PgEventStore:
    """Thin wrapper over one pg8000 connection."""

    def __init__(self, config: ServiceConfig) -> None:
        self._config = config
        self._conn = pg8000.native.Connection(
            host=config.pg_host,
            port=config.pg_port,
            database=config.pg_database,
            user=config.pg_user,
        )
        self._conn.run(SCHEMA)

    def ping(self) -> bool:
        """True when a trivial query round trips to Postgres."""
        rows = self._conn.run("SELECT 1")
        return bool(rows) and rows[0][0] == 1

    def record_event(
        self, kind: str, message_id: str, topic: str, detail: str = ""
    ) -> None:
        """Append one operational event to the ledger table."""
        self._conn.run(
            "INSERT INTO relay_events (kind, message_id, topic, detail) "
            "VALUES (:kind, :message_id, :topic, :detail)",
            kind=kind,
            message_id=message_id,
            topic=topic,
            detail=detail,
        )

    def count_events(self, kind: str | None = None) -> int:
        """Ledger rows overall or for one event kind."""
        if kind is None:
            rows = self._conn.run("SELECT count(*) FROM relay_events")
        else:
            rows = self._conn.run(
                "SELECT count(*) FROM relay_events WHERE kind = :kind",
                kind=kind,
            )
        return int(rows[0][0])

    def recent_events(self, limit: int = 20) -> list[dict[str, object]]:
        """Most recent ledger rows, newest first."""
        rows = self._conn.run(
            "SELECT kind, message_id, topic, detail FROM relay_events "
            "ORDER BY id DESC LIMIT :limit",
            limit=int(limit),
        )
        return [
            {"kind": row[0], "message_id": row[1],
             "topic": row[2], "detail": row[3]}
            for row in rows
        ]

    def close(self) -> None:
        """Close the underlying connection."""
        self._conn.close()
