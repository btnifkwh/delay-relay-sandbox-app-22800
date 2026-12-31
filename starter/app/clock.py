"""Virtual clock driving every timer in the channel.

Time never moves on its own. Delayed delivery, visibility
deadlines, and retry backoff all read this clock, and it only
advances when the caller explicitly steps it forward. Keeping a
single clock object makes restart recovery deterministic: a new
channel constructed with a later ``now`` sees exactly the timers
that expired while the process was down.
"""

from __future__ import annotations

from app.errors import ClockRegressionError


class VirtualClock:
    """Monotonic virtual time source measured in seconds."""

    def __init__(self, start: float = 0.0) -> None:
        self._now = float(start)
        self._steps = 0
        self._total_advanced = 0.0
        self._largest_step = 0.0

    @property
    def now(self) -> float:
        """Current virtual time in seconds."""
        return self._now

    @property
    def steps(self) -> int:
        """How many advance calls have been applied."""
        return self._steps

    def advance(self, seconds: float) -> float:
        """Move time forward by ``seconds`` and return the new time."""
        step = float(seconds)
        if step < 0:
            raise ClockRegressionError("virtual clock only moves forward")
        self._now += step
        self._steps += 1
        self._total_advanced += step
        if step > self._largest_step:
            self._largest_step = step
        return self._now

    def deadline(self, delay: float) -> float:
        """Absolute time ``delay`` seconds from the current time."""
        return self._now + float(delay)

    def reached(self, moment: float) -> bool:
        """True when ``moment`` is at or before the current time."""
        return float(moment) <= self._now

    def remaining(self, moment: float) -> float:
        """Seconds until ``moment``, clamped at zero."""
        return max(0.0, float(moment) - self._now)

    def describe(self) -> dict[str, float]:
        """Snapshot of clock counters for health reporting."""
        return {
            "now": self._now,
            "steps": float(self._steps),
            "total_advanced": self._total_advanced,
            "largest_step": self._largest_step,
        }
