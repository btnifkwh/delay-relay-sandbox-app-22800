"""Scheduling helpers for the delay relay channel.

Starter state: the channel only knows immediate delivery, so the
backoff helper returns zero and the pending list is a plain scan.
The feature work replaces this with a real delayed scheduler while
keeping the public helper signature stable.
"""

from __future__ import annotations


def backoff_delay(message_id: str, attempt: int, base: float, cap: float) -> float:
    """Return the retry delay in seconds for a failed delivery.

    Contract for the finished feature: the delay grows exponentially
    with ``attempt`` (starting at 1), is capped at ``cap``, and adds a
    deterministic jitter derived from ``message_id`` and ``attempt``
    so the same inputs always produce the same delay. The starter
    returns zero because retries are immediate today.
    """
    return 0.0


class PendingList:
    """Insertion ordered list of message ids waiting for delivery."""

    def __init__(self) -> None:
        self._ids: list[str] = []

    def add(self, message_id: str, due_at: float) -> None:
        if message_id not in self._ids:
            self._ids.append(message_id)

    def remove(self, message_id: str) -> None:
        if message_id in self._ids:
            self._ids.remove(message_id)

    def due_ids(self, now: float) -> list[str]:
        return list(self._ids)

    def __len__(self) -> int:
        return len(self._ids)
