"""Read side queries over the message ledger.

Stats, state lookups, and operator reports all scan the same
record set. Centralizing the filters keeps every answer
consistent: a message counted as pending in stats is the same
message a pending query returns, in the same order.
"""

from __future__ import annotations

from app.records import ALL_STATES, MessageRecord


class MessageQuery:
    """Filter helpers over a snapshot list of records."""

    def __init__(self, records: list[MessageRecord]) -> None:
        self._records = list(records)

    def by_state(self, state: str) -> list[MessageRecord]:
        """Records in one state, in publish order."""
        chosen = [record for record in self._records if record.state == state]
        return sorted(chosen, key=lambda record: record.seq)

    def by_topic(self, topic: str) -> list[MessageRecord]:
        """Records published to one topic, in publish order."""
        chosen = [record for record in self._records if record.topic == topic]
        return sorted(chosen, key=lambda record: record.seq)

    def due(self, now: float, topics: list[str] | None) -> list[MessageRecord]:
        """Pending records due at ``now``, in delivery order."""
        chosen = [record for record in self._records if record.is_due(now)]
        if topics is not None:
            allowed = set(topics)
            chosen = [record for record in chosen if record.topic in allowed]
        return sorted(chosen, key=lambda record: record.sort_key())

    def expired_inflight(self, now: float) -> list[MessageRecord]:
        """Inflight records past their visibility deadline."""
        chosen = [
            record for record in self._records
            if record.visibility_expired(now)
        ]
        return sorted(chosen, key=lambda record: record.visibility_deadline)

    def state_counts(self) -> dict[str, int]:
        """Record totals for every known state plus the grand total."""
        counts = {state: 0 for state in ALL_STATES}
        for record in self._records:
            counts[record.state] = counts.get(record.state, 0) + 1
        counts["total"] = len(self._records)
        return counts

    def next_due_at(self, now: float) -> float | None:
        """Earliest future due time among pending records."""
        future = [
            record.due_at for record in self._records
            if record.state == "pending" and record.due_at > now
        ]
        return min(future) if future else None
