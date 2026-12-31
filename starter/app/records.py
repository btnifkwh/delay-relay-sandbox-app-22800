"""Message records and the values handed to consumers.

``Delivery`` and ``DeadLetter`` are the frozen views a consumer
receives. ``MessageRecord`` is the mutable ledger row behind
them: one row per published message, carrying its topic, due
time, delivery count, visibility deadline, and terminal reason.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

PENDING = "pending"
INFLIGHT = "inflight"
ACKED = "acked"
CANCELLED = "cancelled"
DEAD = "dead"
ALL_STATES = (PENDING, INFLIGHT, ACKED, CANCELLED, DEAD)
TERMINAL_STATES = (ACKED, CANCELLED, DEAD)


@dataclass(frozen=True)
class Delivery:
    """One delivery attempt handed to a consumer."""

    message_id: str
    topic: str
    payload: str
    delivery_count: int
    due_at: float
    visibility_deadline: float


@dataclass(frozen=True)
class DeadLetter:
    """A message routed to the dead-letter queue with a reason."""

    message_id: str
    topic: str
    payload: str
    reason_code: str
    delivery_count: int
    dead_at: float


@dataclass
class MessageRecord:
    """Mutable ledger row for one published message."""

    message_id: str
    topic: str
    payload: str
    seq: int
    state: str = PENDING
    due_at: float = 0.0
    delivery_count: int = 0
    visibility_deadline: float = 0.0
    dead_reason: str = ""
    dead_at: float = 0.0
    published_at: float = 0.0
    last_change_at: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)

    def is_terminal(self) -> bool:
        """True when the message will never be delivered again."""
        return self.state in TERMINAL_STATES

    def is_due(self, now: float) -> bool:
        """True when a pending message may be delivered at ``now``."""
        return self.state == PENDING and self.due_at <= now

    def visibility_expired(self, now: float) -> bool:
        """True when an inflight delivery outlived its deadline."""
        return self.state == INFLIGHT and self.visibility_deadline <= now

    def to_delivery(self) -> Delivery:
        """Consumer view of the current delivery attempt."""
        return Delivery(
            message_id=self.message_id,
            topic=self.topic,
            payload=self.payload,
            delivery_count=self.delivery_count,
            due_at=self.due_at,
            visibility_deadline=self.visibility_deadline,
        )

    def to_dead_letter(self) -> DeadLetter:
        """Consumer view of the routed dead letter."""
        return DeadLetter(
            message_id=self.message_id,
            topic=self.topic,
            payload=self.payload,
            reason_code=self.dead_reason,
            delivery_count=self.delivery_count,
            dead_at=self.dead_at,
        )

    def sort_key(self) -> tuple[float, int]:
        """Delivery order key: due time first, publish order next."""
        return (self.due_at, self.seq)
