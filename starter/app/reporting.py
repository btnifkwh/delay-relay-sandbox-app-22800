"""Operator report assembly for one channel instance.

The report merges ledger counts, topic volume, dead-letter
reasons, metrics, and clock state into one JSON friendly
mapping. The service layer publishes it; the channel itself
only depends on it for the ``report`` convenience method.
"""

from __future__ import annotations

from typing import Any

from app.deadletter import DeadLetterBook
from app.metrics import Metrics
from app.query import MessageQuery
from app.records import MessageRecord
from app.retention import RetentionPolicy
from app.topics import TopicRegistry


class ReportBuilder:
    """Builds the operator report from channel subsystems."""

    def __init__(self, retention: RetentionPolicy | None = None) -> None:
        self._retention = retention or RetentionPolicy()
        self._built = 0

    def build(
        self,
        records: list[MessageRecord],
        topics: TopicRegistry,
        book: DeadLetterBook,
        metrics: Metrics,
        now: float,
    ) -> dict[str, Any]:
        """Assemble one report snapshot at virtual time ``now``."""
        self._built += 1
        query = MessageQuery(records)
        return {
            "now": now,
            "states": query.state_counts(),
            "topics": topics.known_topics(),
            "published_by_topic": topics.publish_counts(),
            "delivered_by_topic": topics.delivery_counts(),
            "dead_by_reason": book.counts_by_reason(),
            "dead_by_topic": book.counts_by_topic(),
            "metrics": metrics.snapshot(),
            "ack_ratio": round(metrics.ack_ratio(), 6),
            "dead_ratio": round(metrics.dead_ratio(), 6),
            "retention": self._retention.describe(records),
            "next_due_at": query.next_due_at(now),
        }

    def summary_line(self, report: dict[str, Any]) -> str:
        """One line human summary of a built report."""
        states = report["states"]
        return (
            "total=%d pending=%d inflight=%d acked=%d dead=%d"
            % (
                states["total"],
                states["pending"],
                states["inflight"],
                states["acked"],
                states["dead"],
            )
        )

    def built_count(self) -> int:
        """Reports assembled by this builder."""
        return self._built
