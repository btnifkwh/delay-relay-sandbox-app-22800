"""Operational counters for the channel.

Counters are process local diagnostics. They never influence
delivery decisions; they exist so the service layer can publish
a truthful picture of publishes, deliveries, retries, and
terminal outcomes without scanning the whole ledger each time.
"""

from __future__ import annotations


class Metrics:
    """Named counters with a small set of derived ratios."""

    def __init__(self) -> None:
        self._counters: dict[str, int] = {
            "published": 0,
            "delivered": 0,
            "redelivered": 0,
            "acked": 0,
            "nacked": 0,
            "cancelled": 0,
            "dead_lettered": 0,
            "poll_rounds": 0,
            "empty_polls": 0,
            "rejected_publishes": 0,
            "visibility_expiries": 0,
            "restarts_recovered": 0,
        }

    def increment(self, name: str, amount: int = 1) -> int:
        """Add to one counter and return its new value."""
        self._counters[name] = self._counters.get(name, 0) + amount
        return self._counters[name]

    def value(self, name: str) -> int:
        """Current value of one counter, zero when unknown."""
        return self._counters.get(name, 0)

    def note_delivery(self, delivery_count: int) -> None:
        """Count a delivery, flagging attempts after the first."""
        self.increment("delivered")
        if delivery_count > 1:
            self.increment("redelivered")

    def note_poll(self, returned: int) -> None:
        """Count one poll round and whether it came back empty."""
        self.increment("poll_rounds")
        if returned == 0:
            self.increment("empty_polls")

    def snapshot(self) -> dict[str, int]:
        """Copy of every counter for reporting."""
        return dict(self._counters)

    def ack_ratio(self) -> float:
        """Share of deliveries that ended in an acknowledgement."""
        delivered = self.value("delivered")
        if delivered == 0:
            return 0.0
        return self.value("acked") / delivered

    def dead_ratio(self) -> float:
        """Share of publishes that ended in the dead-letter queue."""
        published = self.value("published")
        if published == 0:
            return 0.0
        return self.value("dead_lettered") / published
