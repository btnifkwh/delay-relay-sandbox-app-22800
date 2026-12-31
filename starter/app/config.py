"""Channel configuration with validated, normalized values.

The public constructor keeps its historical parameter list. This
module folds those parameters into one immutable record so every
subsystem reads the same visibility timeout, delivery limit,
quota, and backoff bounds instead of re-deriving them locally.
"""

from __future__ import annotations


class ChannelConfig:
    """Normalized tuning values for one channel instance."""

    def __init__(
        self,
        visibility_timeout: float = 30.0,
        max_deliveries: int = 3,
        quota_per_topic: int = 5,
        backoff_base: float = 2.0,
        backoff_cap: float = 60.0,
    ) -> None:
        self.visibility_timeout = float(visibility_timeout)
        self.max_deliveries = int(max_deliveries)
        self.quota_per_topic = int(quota_per_topic)
        self.backoff_base = float(backoff_base)
        self.backoff_cap = float(backoff_cap)
        self._validate()

    def _validate(self) -> None:
        if self.visibility_timeout <= 0:
            raise ValueError("visibility_timeout must be positive")
        if self.max_deliveries < 1:
            raise ValueError("max_deliveries must be at least 1")
        if self.quota_per_topic < 1:
            raise ValueError("quota_per_topic must be at least 1")
        if self.backoff_base < 0:
            raise ValueError("backoff_base must not be negative")
        if self.backoff_cap < self.backoff_base:
            raise ValueError("backoff_cap must cover backoff_base")

    @classmethod
    def from_parameters(
        cls,
        visibility_timeout: float,
        max_deliveries: int,
        quota_per_topic: int,
        backoff_base: float,
        backoff_cap: float,
    ) -> "ChannelConfig":
        """Build a config from raw constructor parameters."""
        return cls(
            visibility_timeout=float(visibility_timeout),
            max_deliveries=int(max_deliveries),
            quota_per_topic=int(quota_per_topic),
            backoff_base=float(backoff_base),
            backoff_cap=float(backoff_cap),
        )

    def visibility_deadline(self, dispatched_at: float) -> float:
        """Deadline for a delivery handed out at ``dispatched_at``."""
        return float(dispatched_at) + self.visibility_timeout

    def deliveries_exhausted(self, delivery_count: int) -> bool:
        """True when no further delivery attempt is allowed."""
        return int(delivery_count) >= self.max_deliveries

    def round_limit(self, requested: int) -> int:
        """Effective poll round size for a requested maximum."""
        return max(0, int(requested))

    def as_dict(self) -> dict[str, float]:
        """Plain mapping of the tuning values for reporting."""
        return {
            "visibility_timeout": self.visibility_timeout,
            "max_deliveries": float(self.max_deliveries),
            "quota_per_topic": float(self.quota_per_topic),
            "backoff_base": self.backoff_base,
            "backoff_cap": self.backoff_cap,
        }
