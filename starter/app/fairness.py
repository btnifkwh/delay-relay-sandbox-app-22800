"""Poll round planning across topics.

A poll round draws from the due candidates the channel hands
over, already sorted by due time and publish order. The planner
decides which of those candidates fill the round.

Starter state: the planner takes candidates in the order given
until the round is full. One busy topic can therefore fill
every round and a quiet topic waits behind the flood. Per topic
quotas and turn taking are part of the finished feature.
"""

from __future__ import annotations

from app.records import MessageRecord


class RoundRobinPlanner:
    """Chooses the records that fill one poll round."""

    def __init__(self) -> None:
        self._rounds = 0
        self._planned = 0
        self._last_topics: list[str] = []

    def plan(
        self,
        candidates: list[MessageRecord],
        quota_per_topic: int,
        limit: int,
        topic_order: list[str],
    ) -> list[MessageRecord]:
        """Pick up to ``limit`` records for one poll round."""
        self._rounds += 1
        chosen = list(candidates[: max(0, limit)])
        self._planned += len(chosen)
        self._last_topics = [record.topic for record in chosen]
        return chosen

    def topic_counts(self, chosen: list[MessageRecord]) -> dict[str, int]:
        """How many chosen records each topic contributed."""
        counts: dict[str, int] = {}
        for record in chosen:
            counts[record.topic] = counts.get(record.topic, 0) + 1
        return counts

    def describe(self) -> dict[str, int]:
        """Planner counters for health reporting."""
        return {"rounds": self._rounds, "planned": self._planned}

    def last_topics(self) -> list[str]:
        """Topic sequence of the most recent planned round."""
        return list(self._last_topics)
