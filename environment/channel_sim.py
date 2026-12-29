"""Deterministic scenario replay for the delay relay channel.

The fixture is synthetic: 3 topics, 800 messages each, delays spread
over a 2 hour virtual span, two planned restarts. The replay drives
any implementation of the public channel interface with a fixed
consumer policy and reports final accounting plus any delivery that
happened before its due time. Standard library only.
"""

from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

SEED = 22800
TOPICS = ["order-timeout", "retry-notice", "digest"]
MESSAGES_PER_TOPIC = 800
VIRTUAL_SPAN_SECONDS = 7200
CLOCK_STEP_SECONDS = 60
RESTART_AT_SECONDS = [1800, 5400]


def generate_messages() -> list[dict[str, Any]]:
    """Build the synthetic fixture from the fixed seed."""
    rng = random.Random(SEED)
    messages: list[dict[str, Any]] = []
    for topic in TOPICS:
        for index in range(MESSAGES_PER_TOPIC):
            delay = rng.randrange(0, VIRTUAL_SPAN_SECONDS)
            messages.append(
                {
                    "message_id": "%s-%04d" % (topic, index),
                    "topic": topic,
                    "payload": "synthetic-%s-%04d" % (topic, index),
                    "deliver_after": delay,
                }
            )
    messages.sort(key=lambda item: (item["deliver_after"], item["message_id"]))
    return messages


def fixture_bytes() -> bytes:
    """Canonical fixture encoding used for the reproducibility hash."""
    text = json.dumps(generate_messages(), sort_keys=True, separators=(",", ":"))
    return text.encode("utf-8")


def load_channel_class(app_dir: str) -> Any:
    """Import DelayChannel from a starter/app directory by path."""
    app_path = Path(app_dir)
    starter_dir = str(app_path.parent)
    if starter_dir not in sys.path:
        sys.path.insert(0, starter_dir)
    for name in list(sys.modules):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        "app", app_path / "__init__.py", submodule_search_locations=[str(app_path)]
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load app package from " + app_dir)
    module: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules["app"] = module
    spec.loader.exec_module(module)
    return module.DelayChannel


def _policy(index: int) -> str:
    if index % 101 == 0:
        return "always-nack"
    if index % 53 == 0:
        return "cancel"
    if index % 29 == 0:
        return "leave-first"
    if index % 17 == 0:
        return "nack-first"
    return "ack"


def run_scenario(app_dir: str, store_path: str) -> dict[str, Any]:
    """Replay the fixture and return measured accounting."""
    channel_class = load_channel_class(app_dir)
    messages = generate_messages()
    index_of = {item["message_id"]: i for i, item in enumerate(messages)}
    channel = channel_class(
        store_path=store_path,
        now=0.0,
        visibility_timeout=45.0,
        max_deliveries=3,
        quota_per_topic=25,
        backoff_base=5.0,
        backoff_cap=120.0,
    )
    cancelled = 0
    for item in messages:
        channel.publish(
            item["topic"],
            item["payload"],
            deliver_after=float(item["deliver_after"]),
            message_id=item["message_id"],
        )
        if _policy(index_of[item["message_id"]]) == "cancel":
            if channel.cancel(item["message_id"]):
                cancelled += 1
    metrics = {"early_deliveries": 0, "deliveries": 0, "redeliveries": 0}
    restarts_done = 0
    now = 0.0
    horizon = VIRTUAL_SPAN_SECONDS + 3600
    while now <= horizon:
        _drain(channel, index_of, metrics)
        stats = channel.stats()
        if stats["pending"] == 0 and stats["inflight"] == 0:
            break
        channel.advance(CLOCK_STEP_SECONDS)
        now += CLOCK_STEP_SECONDS
        if restarts_done < len(RESTART_AT_SECONDS):
            if now >= RESTART_AT_SECONDS[restarts_done]:
                channel = channel_class(
                    store_path=store_path,
                    now=now,
                    visibility_timeout=45.0,
                    max_deliveries=3,
                    quota_per_topic=25,
                    backoff_base=5.0,
                    backoff_cap=120.0,
                )
                restarts_done += 1
    final = channel.stats()
    return {
        "published": len(messages),
        "topics": len(TOPICS),
        "virtual_span_seconds": VIRTUAL_SPAN_SECONDS,
        "restarts": restarts_done,
        "cancelled": cancelled,
        "acked": final["acked"],
        "dead": final["dead"],
        "pending": final["pending"],
        "inflight": final["inflight"],
        "deliveries": metrics["deliveries"],
        "redeliveries": metrics["redeliveries"],
        "early_deliveries": metrics["early_deliveries"],
        "dead_by_topic": {
            topic: len(channel.dead_letters(topic)) for topic in TOPICS
        },
    }


def _drain(channel: Any, index_of: dict[str, int], metrics: dict[str, int]) -> None:
    for _round in range(200):
        batch = channel.poll(max_messages=75)
        if not batch:
            return
        for delivery in batch:
            metrics["deliveries"] += 1
            if delivery.delivery_count > 1:
                metrics["redeliveries"] += 1
            if delivery.due_at > channel.now:
                metrics["early_deliveries"] += 1
            _act(channel, delivery, index_of[delivery.message_id])


def _act(channel: Any, delivery: Any, index: int) -> None:
    policy = _policy(index)
    if policy == "always-nack":
        channel.nack(delivery.message_id)
    elif policy == "nack-first" and delivery.delivery_count == 1:
        channel.nack(delivery.message_id)
    elif policy == "leave-first" and delivery.delivery_count == 1:
        return
    else:
        channel.ack(delivery.message_id)


if __name__ == "__main__":
    result = run_scenario(sys.argv[1], sys.argv[2])
    print(json.dumps(result, indent=2, sort_keys=True))
