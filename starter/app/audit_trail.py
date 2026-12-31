"""Bounded in-process audit trail of channel events.

The trail keeps the most recent events in a ring so an operator
can answer what happened to a message without turning on debug
logging. It is diagnostics only: delivery decisions never read
it back, and the persisted ledger remains the source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AuditEvent:
    """One recorded channel event at a virtual time."""

    at: float
    kind: str
    message_id: str
    topic: str
    detail: str


class AuditTrail:
    """Fixed capacity ring of recent channel events."""

    def __init__(self, capacity: int = 512) -> None:
        self._capacity = max(16, int(capacity))
        self._events: list[AuditEvent] = []
        self._dropped = 0
        self._total = 0

    def record(
        self,
        at: float,
        kind: str,
        message_id: str,
        topic: str,
        detail: str = "",
    ) -> AuditEvent:
        """Append one event, evicting the oldest when full."""
        event = AuditEvent(float(at), kind, message_id, topic, detail)
        self._events.append(event)
        self._total += 1
        while len(self._events) > self._capacity:
            self._events.pop(0)
            self._dropped += 1
        return event

    def recent(self, limit: int = 50) -> list[AuditEvent]:
        """Most recent events, oldest first within the window."""
        if limit <= 0:
            return []
        return list(self._events[-limit:])

    def for_message(self, message_id: str) -> list[AuditEvent]:
        """Retained events that mention one message."""
        return [event for event in self._events
                if event.message_id == message_id]

    def counts_by_kind(self) -> dict[str, int]:
        """Retained event totals grouped by kind."""
        counts: dict[str, int] = {}
        for event in self._events:
            counts[event.kind] = counts.get(event.kind, 0) + 1
        return counts

    def describe(self) -> dict[str, int]:
        """Trail size counters for health reporting."""
        return {
            "retained": len(self._events),
            "dropped": self._dropped,
            "total": self._total,
            "capacity": self._capacity,
        }
