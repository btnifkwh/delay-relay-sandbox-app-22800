"""Health snapshot for the channel and its subsystems.

The HTTP service layer answers its health endpoint from this
snapshot plus its own database and cache probes. Keeping the
channel side in one place means the endpoint never reaches
into private channel fields.
"""

from __future__ import annotations

from typing import Any

from app.audit_trail import AuditTrail
from app.clock import VirtualClock
from app.config import ChannelConfig
from app.ids import IdAllocator
from app.lifecycle import LifecycleTracker
from app.scheduler import PendingList


class HealthProbe:
    """Collects subsystem counters into one health mapping."""

    def __init__(self) -> None:
        self._probes = 0

    def snapshot(
        self,
        clock: VirtualClock,
        config: ChannelConfig,
        pending: PendingList,
        allocator: IdAllocator,
        lifecycle: LifecycleTracker,
        trail: AuditTrail,
        store_path: str | None,
    ) -> dict[str, Any]:
        """Health mapping for the current channel state."""
        self._probes += 1
        return {
            "status": "ok",
            "clock": clock.describe(),
            "config": config.as_dict(),
            "waiting": len(pending),
            "next_due_at": pending.next_due_at(),
            "ids": allocator.describe(),
            "transitions": lifecycle.counts(),
            "rejected_transitions": lifecycle.rejected(),
            "audit": trail.describe(),
            "persistent": store_path is not None,
        }

    def probe_count(self) -> int:
        """Snapshots taken by this probe."""
        return self._probes
