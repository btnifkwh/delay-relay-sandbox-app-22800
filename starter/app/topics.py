"""Topic registry tracking first seen order and volume.

Poll rounds need a stable topic order so fairness rotation does
not depend on dictionary accidents. The registry remembers the
order topics first appeared in, counts publishes per topic, and
answers which topics a filtered poll round may draw from.
"""

from __future__ import annotations


class TopicRegistry:
    """Ordered set of topics with per topic publish counts."""

    def __init__(self) -> None:
        self._order: list[str] = []
        self._published: dict[str, int] = {}
        self._delivered: dict[str, int] = {}

    def register(self, topic: str) -> bool:
        """Note a topic, returning True when it is newly seen."""
        if topic in self._published:
            return False
        self._order.append(topic)
        self._published[topic] = 0
        self._delivered[topic] = 0
        return True

    def note_publish(self, topic: str) -> None:
        """Count one publish against its topic."""
        self.register(topic)
        self._published[topic] += 1

    def note_delivery(self, topic: str) -> None:
        """Count one delivery against its topic."""
        self.register(topic)
        self._delivered[topic] += 1

    def known_topics(self) -> list[str]:
        """Topics in first seen order."""
        return list(self._order)

    def allowed(self, topics: list[str] | None) -> list[str]:
        """Topics a poll round may draw from, in registry order."""
        if topics is None:
            return list(self._order)
        wanted = set(topics)
        ordered = [topic for topic in self._order if topic in wanted]
        for topic in topics:
            if topic not in ordered:
                ordered.append(topic)
        return ordered

    def publish_counts(self) -> dict[str, int]:
        """Publish totals keyed by topic."""
        return dict(self._published)

    def delivery_counts(self) -> dict[str, int]:
        """Delivery totals keyed by topic."""
        return dict(self._delivered)

    def busiest_topic(self) -> str | None:
        """Topic with the most publishes, or None when empty."""
        if not self._order:
            return None
        return max(self._order, key=lambda topic: self._published[topic])

    def __len__(self) -> int:
        return len(self._order)

    def __contains__(self, topic: str) -> bool:
        return topic in self._published
