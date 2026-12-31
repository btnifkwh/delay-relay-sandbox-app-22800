"""Lifecycle state table for message records.

Every state change in the channel passes through this table.
Terminal states have no outgoing edges, which is what makes an
acknowledged or cancelled message impossible to resurrect: no
later operation can move the record out of a terminal state.
"""

from __future__ import annotations

from app.errors import InvalidTransitionError
from app.records import ACKED, CANCELLED, DEAD, INFLIGHT, PENDING

ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    PENDING: (INFLIGHT, CANCELLED),
    INFLIGHT: (ACKED, PENDING, DEAD),
    ACKED: (),
    CANCELLED: (),
    DEAD: (),
}


class LifecycleTracker:
    """Validates transitions and counts how often each one fired."""

    def __init__(self) -> None:
        self._counts: dict[str, int] = {}
        self._rejected = 0

    def can_move(self, source: str, target: str) -> bool:
        """True when the state table allows source to target."""
        return target in ALLOWED_TRANSITIONS.get(source, ())

    def check(self, source: str, target: str) -> None:
        """Raise when the state table forbids the transition."""
        if not self.can_move(source, target):
            self._rejected += 1
            raise InvalidTransitionError(source, target)

    def note(self, source: str, target: str) -> None:
        """Record one applied transition for reporting."""
        key = source + "->" + target
        self._counts[key] = self._counts.get(key, 0) + 1

    def move(self, record: object, target: str) -> str:
        """Validate and apply a transition on a record object."""
        source = str(getattr(record, "state"))
        self.check(source, target)
        setattr(record, "state", target)
        self.note(source, target)
        return source

    def counts(self) -> dict[str, int]:
        """Transition totals keyed by source and target pair."""
        return dict(self._counts)

    def rejected(self) -> int:
        """How many forbidden transitions were attempted."""
        return self._rejected

    def terminal_states(self) -> tuple[str, ...]:
        """States with no outgoing transition."""
        return tuple(
            state for state, targets in ALLOWED_TRANSITIONS.items()
            if not targets
        )
