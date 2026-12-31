"""Deterministic live workload for the solve service.

Publishes thirty messages across three topics with staggered
delays, cancels one, then steps the clock while polling,
acking, and nacking once. Every step mirrors into Postgres
and refreshes the Redis stats snapshot, so a finished run
leaves durable evidence in both stores. The printed JSON is
the final channel report plus ledger totals.
"""

from __future__ import annotations

import json

from relay_service.config import ServiceConfig
from relay_service.core import RelayService


def run_workload(config: ServiceConfig | None = None) -> dict[str, object]:
    """Replay the workload against live Postgres and Redis."""
    service = RelayService(config)
    topics = ("orders", "digest", "alerts")
    try:
        for index in range(30):
            service.publish(
                topics[index % len(topics)],
                "live-%02d" % index,
                deliver_after=float((index % 5) * 10),
                message_id="live-%02d" % index,
            )
        service.cancel("live-03")
        delivered = 0
        for step in range(10):
            batch = service.poll(max_messages=10)
            for position, row in enumerate(batch):
                delivered += 1
                if position == 0 and step == 0:
                    service.nack(str(row["message_id"]))
                else:
                    service.ack(str(row["message_id"]))
            service.advance(15.0)
        report = service.stats()
        report["delivered_in_workload"] = delivered
        report["health"] = {
            "database": service.health()["database"],
            "cache": service.health()["cache"],
        }
        return report
    finally:
        service.close()


def main() -> int:
    """Entry point printing the workload report as JSON."""
    print(json.dumps(run_workload(), indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
