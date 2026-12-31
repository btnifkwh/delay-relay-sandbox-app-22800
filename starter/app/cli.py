"""Command line workload for the delay relay channel.

Running the package as a module replays a small deterministic
workload: three topics, delayed and immediate messages, one
nack, one cancel, and a clock step. It prints the operator
report as JSON. The container solve service runs this workload
against the live database and cache through the service layer;
this module is the channel only path used for a quick smoke
check that needs no infrastructure at all.
"""

from __future__ import annotations

import json
import sys

from app.channel import DelayChannel
from app.config import ChannelConfig
from app.reporting import ReportBuilder


def build_workload_channel(store_path: str | None = None) -> DelayChannel:
    """Channel tuned for the deterministic smoke workload."""
    config = ChannelConfig(
        visibility_timeout=30.0,
        max_deliveries=3,
        quota_per_topic=5,
        backoff_base=2.0,
        backoff_cap=60.0,
    )
    return DelayChannel(
        store_path=store_path,
        now=0.0,
        visibility_timeout=config.visibility_timeout,
        max_deliveries=config.max_deliveries,
        quota_per_topic=config.quota_per_topic,
        backoff_base=config.backoff_base,
        backoff_cap=config.backoff_cap,
    )


def run_workload(store_path: str | None = None) -> dict[str, object]:
    """Replay the smoke workload and return its report mapping."""
    channel = build_workload_channel(store_path)
    topics = ("orders", "digest", "alerts")
    for index in range(30):
        channel.publish(
            topics[index % len(topics)],
            "workload-%02d" % index,
            deliver_after=float((index % 5) * 10),
            message_id="work-%02d" % index,
        )
    channel.cancel("work-03")
    delivered = 0
    for step in range(8):
        batch = channel.poll(max_messages=10)
        for position, delivery in enumerate(batch):
            delivered += 1
            if position == 0 and step == 0:
                channel.nack(delivery.message_id)
            else:
                channel.ack(delivery.message_id)
        channel.advance(15.0)
    report = channel.report()
    builder = ReportBuilder()
    report["summary"] = builder.summary_line(report)
    report["delivered_in_workload"] = delivered
    report["health_status"] = channel.health()["status"]
    channel.close()
    return report


def main(argv: list[str] | None = None) -> int:
    """Entry point: optional store path, JSON report on stdout."""
    args = list(sys.argv[1:] if argv is None else argv)
    store_path = args[0] if args else None
    print(json.dumps(run_workload(store_path), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
