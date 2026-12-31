"""Retention policy for terminal message records.

Acknowledged, cancelled, and dead records must stay addressable
so duplicate identifiers keep being rejected and dead letters
stay queryable. The policy therefore reports how much terminal
history the ledger holds instead of deleting it, and flags when
an operator should archive a store that has grown very large.
"""

from __future__ import annotations

from app.records import MessageRecord

ARCHIVE_HINT_THRESHOLD = 100000


class RetentionPolicy:
    """Advisory accounting over terminal ledger history."""

    def __init__(self, archive_threshold: int = ARCHIVE_HINT_THRESHOLD) -> None:
        self._archive_threshold = int(archive_threshold)

    def terminal_records(
        self, records: list[MessageRecord]
    ) -> list[MessageRecord]:
        """Records in a terminal state, in publish order."""
        chosen = [record for record in records if record.is_terminal()]
        return sorted(chosen, key=lambda record: record.seq)

    def live_records(self, records: list[MessageRecord]) -> list[MessageRecord]:
        """Records that can still change state, in publish order."""
        chosen = [record for record in records if not record.is_terminal()]
        return sorted(chosen, key=lambda record: record.seq)

    def oldest_terminal_at(self, records: list[MessageRecord]) -> float | None:
        """Earliest last change time among terminal records."""
        terminal = self.terminal_records(records)
        if not terminal:
            return None
        return min(record.last_change_at for record in terminal)

    def archive_recommended(self, records: list[MessageRecord]) -> bool:
        """True when terminal history passes the archive threshold."""
        return len(self.terminal_records(records)) >= self._archive_threshold

    def describe(self, records: list[MessageRecord]) -> dict[str, int]:
        """Live and terminal totals for health reporting."""
        terminal = len(self.terminal_records(records))
        return {
            "live": len(records) - terminal,
            "terminal": terminal,
            "archive_threshold": self._archive_threshold,
        }
