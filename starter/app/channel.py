"""Single-node message channel with immediate delivery only.

This is the starting point for the feature task. The supporting
subsystems are real: validation, the virtual clock, topic
registry, metrics, audit trail, reporting, and health probes all
run on every operation. What is missing is the feature itself.
Publishing makes a message visible at once, a nack requeues it
at once, one busy topic can fill every poll round, nothing is
written to disk, inflight work never returns, and poison
messages loop forever. The public interface below is the
contract: the finished feature keeps every signature and
changes the behavior to the semantics in instruction.md.
"""

from __future__ import annotations

from typing import Any

from app.audit_trail import AuditTrail
from app.clock import VirtualClock
from app.config import ChannelConfig
from app.deadletter import DeadLetterBook
from app.errors import DuplicateMessageError
from app.fairness import RoundRobinPlanner
from app.health import HealthProbe
from app.ids import IdAllocator
from app.lifecycle import LifecycleTracker
from app.metrics import Metrics
from app.query import MessageQuery
from app.records import (
    ACKED,
    CANCELLED,
    INFLIGHT,
    PENDING,
    DeadLetter,
    Delivery,
    MessageRecord,
)
from app.reporting import ReportBuilder
from app.retention import RetentionPolicy
from app.scheduler import PendingList
from app.serialization import record_from_dict
from app.store import SnapshotStore
from app.topics import TopicRegistry
from app.validation import validate_poll_request, validate_publish

__all__ = ["DeadLetter", "DelayChannel", "Delivery"]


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
        self._config = ChannelConfig.from_parameters(
            visibility_timeout,
            max_deliveries,
            quota_per_topic,
            backoff_base,
            backoff_cap,
        )
        self._clock = VirtualClock(now)
        self._store = SnapshotStore(store_path)
        self._store_path = store_path
        self._records: dict[str, MessageRecord] = {}
        self._pending = PendingList()
        self._topics = TopicRegistry()
        self._planner = RoundRobinPlanner()
        self._book = DeadLetterBook()
        self._metrics = Metrics()
        self._trail = AuditTrail()
        self._lifecycle = LifecycleTracker()
        self._allocator = IdAllocator()
        self._retention = RetentionPolicy()
        self._reporter = ReportBuilder(self._retention)
        self._health = HealthProbe()
        self._seq = 0
        self._recover()

    def _recover(self) -> None:
        rows = self._store.load_rows()
        seq, counter = self._store.load_meta()
        self._seq = seq
        self._allocator.restore(counter)
        for row in rows:
            record = record_from_dict(row)
            self._records[record.message_id] = record
            self._topics.register(record.topic)
            self._allocator.observe(record.message_id)
            if record.seq > self._seq:
                self._seq = record.seq
            if record.state == PENDING:
                self._pending.add(record.message_id, record.due_at)
        self._book.rebuild(list(self._records.values()))
        if rows:
            self._metrics.increment("restarts_recovered")

    @property
    def now(self) -> float:
        """Current virtual time in seconds."""
        return self._clock.now

    def advance(self, seconds: float) -> float:
        """Move the virtual clock forward and return the new time."""
        return self._clock.advance(seconds)

    def publish(
        self,
        topic: str,
        payload: str,
        deliver_after: float = 0.0,
        message_id: str | None = None,
    ) -> str:
        """Publish one message and return its identifier."""
        try:
            topic, payload, delay, message_id = validate_publish(
                topic, payload, deliver_after, message_id
            )
        except ValueError:
            self._metrics.increment("rejected_publishes")
            raise
        if message_id is not None and message_id in self._records:
            self._metrics.increment("rejected_publishes")
            raise DuplicateMessageError(message_id)
        self._seq += 1
        if message_id is None:
            message_id = self._allocator.mint(set(self._records))
        record = MessageRecord(
            message_id=message_id,
            topic=topic,
            payload=payload,
            seq=self._seq,
            due_at=self._clock.now,
            published_at=self._clock.now,
            last_change_at=self._clock.now,
        )
        record.extra["requested_delay"] = delay
        self._records[message_id] = record
        self._pending.add(message_id, record.due_at)
        self._topics.note_publish(topic)
        self._metrics.increment("published")
        self._trail.record(self.now, "published", message_id, topic)
        self._persist(record)
        self._store.save_meta(self._seq, self._allocator.counter)
        return message_id

    def poll(
        self,
        max_messages: int = 10,
        topics: list[str] | None = None,
    ) -> list[Delivery]:
        """Run one poll round and return the deliveries chosen."""
        limit = validate_poll_request(max_messages, topics)
        allowed = self._topics.allowed(topics)
        candidates: list[MessageRecord] = []
        for message_id in self._pending.due_ids(self.now):
            record = self._records[message_id]
            if record.state != PENDING:
                continue
            if topics is not None and record.topic not in allowed:
                continue
            candidates.append(record)
        chosen = self._planner.plan(
            candidates, self._config.quota_per_topic, limit, allowed
        )
        deliveries = [self._dispatch(record) for record in chosen]
        self._metrics.note_poll(len(deliveries))
        return deliveries

    def _dispatch(self, record: MessageRecord) -> Delivery:
        self._pending.remove(record.message_id)
        self._lifecycle.move(record, INFLIGHT)
        record.delivery_count += 1
        record.visibility_deadline = self._config.visibility_deadline(self.now)
        record.last_change_at = self.now
        self._topics.note_delivery(record.topic)
        self._metrics.note_delivery(record.delivery_count)
        self._trail.record(self.now, "delivered", record.message_id,
                           record.topic)
        self._persist(record)
        return record.to_delivery()

    def ack(self, message_id: str) -> bool:
        """Acknowledge an inflight message. Final when it succeeds."""
        record = self._records.get(message_id)
        if record is None or record.state != INFLIGHT:
            return False
        self._lifecycle.move(record, ACKED)
        record.last_change_at = self.now
        self._metrics.increment("acked")
        self._trail.record(self.now, "acked", message_id, record.topic)
        self._persist(record)
        return True

    def nack(self, message_id: str) -> bool:
        """Fail an inflight message so it can be delivered again."""
        record = self._records.get(message_id)
        if record is None or record.state != INFLIGHT:
            return False
        self._lifecycle.move(record, PENDING)
        record.due_at = self.now
        record.last_change_at = self.now
        self._pending.add(message_id, record.due_at)
        self._metrics.increment("nacked")
        self._trail.record(self.now, "nacked", message_id, record.topic)
        self._persist(record)
        return True

    def cancel(self, message_id: str) -> bool:
        """Cancel a waiting message so it is never delivered."""
        record = self._records.get(message_id)
        if record is None or record.state != PENDING:
            return False
        self._lifecycle.move(record, CANCELLED)
        record.last_change_at = self.now
        self._pending.remove(message_id)
        self._metrics.increment("cancelled")
        self._trail.record(self.now, "cancelled", message_id, record.topic)
        self._persist(record)
        return True

    def dead_letters(self, topic: str | None = None) -> list[DeadLetter]:
        """Dead letters overall or for one original topic."""
        return self._book.letters(topic)

    def message_state(self, message_id: str) -> str | None:
        """Lifecycle state of one message, or None when unknown."""
        record = self._records.get(message_id)
        if record is None:
            return None
        return record.state

    def stats(self) -> dict[str, int]:
        """Record totals for every lifecycle state."""
        return MessageQuery(list(self._records.values())).state_counts()

    def report(self) -> dict[str, Any]:
        """Operator report merging every subsystem snapshot."""
        return self._reporter.build(
            list(self._records.values()),
            self._topics,
            self._book,
            self._metrics,
            self.now,
        )

    def health(self) -> dict[str, Any]:
        """Health snapshot for the service layer endpoint."""
        snapshot = self._health.snapshot(
            self._clock,
            self._config,
            self._pending,
            self._allocator,
            self._lifecycle,
            self._trail,
            self._store_path,
        )
        snapshot["store"] = self._store.describe()
        snapshot["states"] = self.stats()
        return snapshot

    def _persist(self, record: MessageRecord) -> None:
        self._store.upsert(record)

    def close(self) -> None:
        """Release store resources held by this channel."""
        self._store.close()
