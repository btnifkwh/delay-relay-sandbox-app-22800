"""Scheduling helpers for the delay relay channel.

Two pieces live here. ``backoff_delay`` is the public retry
delay helper: callers and tests import it directly, so its
signature is part of the contract. ``PendingList`` tracks which
message identifiers are waiting and when each one becomes due.

Starter state: retries are immediate, so the backoff helper
returns zero, and the pending list is a plain insertion ordered
scan that hands back every waiting identifier regardless of the
clock. The channel therefore delivers at once today.
"""

from __future__ import annotations


def backoff_delay(message_id: str, attempt: int, base: float, cap: float) -> float:
    """Return the retry delay in seconds for a failed delivery.

    Contract for the finished feature: the delay grows
    exponentially with ``attempt`` starting at 1, the exponential
    part is capped at ``cap``, and a deterministic jitter derived
    from ``message_id`` and ``attempt`` is added so the same
    inputs always produce the same delay while different
    messages spread their retries apart. The starter returns
    zero because a nack requeues at once today.
    """
    return 0.0


class PendingList:
    """Insertion ordered list of message ids waiting for delivery."""

    def __init__(self) -> None:
        self._entries: list[tuple[str, float]] = []
        self._due: dict[str, float] = {}

    def add(self, message_id: str, due_at: float) -> None:
        """Track one waiting message and its due time."""
        if message_id in self._due:
            self.remove(message_id)
        self._entries.append((message_id, float(due_at)))
        self._due[message_id] = float(due_at)

    def remove(self, message_id: str) -> None:
        """Stop tracking one message, if it was waiting."""
        if message_id not in self._due:
            return
        del self._due[message_id]
        self._entries = [
            entry for entry in self._entries if entry[0] != message_id
        ]

    def due_ids(self, now: float) -> list[str]:
        """Identifiers the channel may consider at time ``now``."""
        return [message_id for message_id, _due in self._entries]

    def due_at(self, message_id: str) -> float | None:
        """Recorded due time for one waiting message."""
        return self._due.get(message_id)

    def next_due_at(self) -> float | None:
        """Earliest due time among waiting messages."""
        if not self._entries:
            return None
        return min(due for _message_id, due in self._entries)

    def waiting_count(self, now: float) -> int:
        """How many waiting messages are not yet due at ``now``."""
        return sum(1 for _mid, due in self._entries if due > now)

    def clear(self) -> None:
        """Forget every waiting message."""
        self._entries = []
        self._due = {}

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, message_id: str) -> bool:
        return message_id in self._due
