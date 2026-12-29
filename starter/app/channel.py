"""Single-node message channel with immediate delivery only.

This is the starting point for the feature task. Publishing makes a
message visible at once, a nack requeues it at once, one busy topic
can fill every poll round, nothing is written to disk, and there is
no dead-letter routing. The public interface below is the contract:
the finished feature keeps every signature and changes the behavior
to the semantics described in instruction.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.scheduler import PendingList
from app.store import MemoryStore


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
    """A message routed to the dead-letter queue with a reason code."""

    message_id: str
    topic: str
    payload: str
    reason_code: str
    delivery_count: int
    dead_at: float


@dataclass
class _Record:
    message_id: str
    topic: str
    payload: str
    seq: int
    state: str = "pending"
    due_at: float = 0.0
    delivery_count: int = 0
    visibility_deadline: float = 0.0
    dead_reason: str = ""
    dead_at: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)


class DelayChannel:
    """Immediate-only channel. See instruction.md for the target."""

    def __init__(
        self,
        store_path: str | None = None,
        now: float = 0.0,
        visibility_timeout: float = 30.0,
        max_deliveries: int = 3,
        quota_per_topic: int = 5,
        backoff_base: float = 2.0,
        backoff_cap: float = 60.0,
    ) -> None:
        self._store = MemoryStore(store_path)
        self._now = float(now)
        self._visibility_timeout = float(visibility_timeout)
        self._max_deliveries = int(max_deliveries)
        self._quota_per_topic = int(quota_per_topic)
        self._backoff_base = float(backoff_base)
        self._backoff_cap = float(backoff_cap)
        self._records: dict[str, _Record] = {}
        self._pending = PendingList()
        self._seq = 0
        self._id_counter = 0

    @property
    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        if seconds < 0:
            raise ValueError("virtual clock only moves forward")
        self._now += float(seconds)
        return self._now

    def publish(
        self,
        topic: str,
        payload: str,
        deliver_after: float = 0.0,
        message_id: str | None = None,
    ) -> str:
        if not topic:
            raise ValueError("topic must not be empty")
        if deliver_after < 0:
            raise ValueError("deliver_after must not be negative")
        if message_id is not None and message_id in self._records:
            raise ValueError("duplicate message_id: " + message_id)
        self._seq += 1
        if message_id is None:
            self._id_counter += 1
            message_id = "msg-%06d" % self._id_counter
        record = _Record(
            message_id=message_id,
            topic=topic,
            payload=payload,
            seq=self._seq,
            due_at=self._now,
        )
        self._records[message_id] = record
        self._pending.add(message_id, record.due_at)
        return message_id

    def poll(
        self,
        max_messages: int = 10,
        topics: list[str] | None = None,
    ) -> list[Delivery]:
        deliveries: list[Delivery] = []
        for message_id in self._pending.due_ids(self._now):
            if len(deliveries) >= max_messages:
                break
            record = self._records[message_id]
            if topics is not None and record.topic not in topics:
                continue
            deliveries.append(self._dispatch(record))
        return deliveries

    def _dispatch(self, record: _Record) -> Delivery:
        self._pending.remove(record.message_id)
        record.state = "inflight"
        record.delivery_count += 1
        record.visibility_deadline = self._now + self._visibility_timeout
        return Delivery(
            message_id=record.message_id,
            topic=record.topic,
            payload=record.payload,
            delivery_count=record.delivery_count,
            due_at=record.due_at,
            visibility_deadline=record.visibility_deadline,
        )

    def ack(self, message_id: str) -> bool:
        record = self._records.get(message_id)
        if record is None or record.state != "inflight":
            return False
        record.state = "acked"
        return True

    def nack(self, message_id: str) -> bool:
        record = self._records.get(message_id)
        if record is None or record.state != "inflight":
            return False
        record.state = "pending"
        record.due_at = self._now
        self._pending.add(message_id, record.due_at)
        return True

    def cancel(self, message_id: str) -> bool:
        record = self._records.get(message_id)
        if record is None or record.state != "pending":
            return False
        record.state = "cancelled"
        self._pending.remove(message_id)
        return True

    def dead_letters(self, topic: str | None = None) -> list[DeadLetter]:
        return []

    def message_state(self, message_id: str) -> str | None:
        record = self._records.get(message_id)
        if record is None:
            return None
        return record.state

    def stats(self) -> dict[str, int]:
        counts = {"pending": 0, "inflight": 0, "acked": 0}
        counts.update({"cancelled": 0, "dead": 0, "total": len(self._records)})
        for record in self._records.values():
            counts[record.state] = counts.get(record.state, 0) + 1
        return counts

    def close(self) -> None:
        return None
