"""Persistence ledger for the delay relay channel.

The channel writes every record change through this store and
reads the ledger back when a new channel opens the same path.
Rows are encoded with the codec in ``app.serialization`` so the
container format can change without touching record fields.

Starter state: rows live only in process memory. The store
accepts a path and keeps the save and load shape of a real
ledger, but nothing reaches disk, so a restart loses delayed,
inflight, and dead messages. Durable restart recovery with
only the Python standard library is part of the feature work.
"""

from __future__ import annotations

from typing import Any

from app.records import MessageRecord
from app.serialization import decode_meta, encode_meta, record_to_dict


class SnapshotStore:
    """In-process ledger with the shape of a durable store."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path
        self._rows: dict[str, dict[str, Any]] = {}
        self._meta_text = encode_meta(0, 0)
        self._writes = 0
        self._loads = 0

    def upsert(self, record: MessageRecord) -> None:
        """Store the current state of one record row."""
        self._rows[record.message_id] = record_to_dict(record)
        self._writes += 1

    def upsert_many(self, records: list[MessageRecord]) -> int:
        """Store a batch of record rows, returning the count."""
        for record in records:
            self.upsert(record)
        return len(records)

    def load_rows(self) -> list[dict[str, Any]]:
        """Rows available to a newly constructed channel."""
        self._loads += 1
        return []

    def save_meta(self, seq: int, counter: int) -> None:
        """Store channel sequence metadata alongside the rows."""
        self._meta_text = encode_meta(seq, counter)
        self._writes += 1

    def load_meta(self) -> tuple[int, int]:
        """Sequence metadata available to a new channel."""
        return decode_meta(encode_meta(0, 0))

    def describe(self) -> dict[str, Any]:
        """Store counters for health reporting."""
        return {
            "path": self.path,
            "rows_held": len(self._rows),
            "writes": self._writes,
            "loads": self._loads,
            "durable": False,
        }

    def close(self) -> None:
        """Release store resources. The starter holds none."""
        return None
