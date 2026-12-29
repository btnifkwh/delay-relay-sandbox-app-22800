"""Negative cases: cheating or partial implementations must fail here.

Each test names a hard rule from blocking_criteria.yaml or the
contract and probes it directly, including across restarts.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "starter"))

from app.channel import DelayChannel  # noqa: E402

REASON_CODES = {"delivery_limit_exceeded", "visibility_timeout_exhausted"}


def ids(batch: list) -> list[str]:
    return [item.message_id for item in batch]


class BlockingRuleTest(unittest.TestCase):
    def test_no_early_visibility_across_topics(self) -> None:
        channel = DelayChannel(now=0.0, quota_per_topic=10)
        for topic in ("alpha", "beta", "gamma"):
            channel.publish(topic, "x", deliver_after=3600.0,
                            message_id=topic + "-1")
        channel.advance(3599.0)
        self.assertEqual(channel.poll(max_messages=10), [])

    def test_cancelled_never_resurrects_after_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "ledger.json")
            first = DelayChannel(store_path=store, now=0.0)
            first.publish("orders", "a", deliver_after=10.0, message_id="a1")
            self.assertTrue(first.cancel("a1"))
            second = DelayChannel(store_path=store, now=100.0)
            self.assertEqual(second.poll(), [])
            self.assertEqual(second.message_state("a1"), "cancelled")

    def test_acked_never_redelivered_after_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "ledger.json")
            first = DelayChannel(store_path=store, now=0.0, visibility_timeout=5.0)
            first.publish("orders", "a", message_id="a1")
            first.poll()
            self.assertTrue(first.ack("a1"))
            second = DelayChannel(store_path=store, now=1000.0,
                                  visibility_timeout=5.0)
            self.assertEqual(second.poll(), [])
            self.assertEqual(second.message_state("a1"), "acked")

    def test_dead_letter_always_has_reason_code(self) -> None:
        channel = DelayChannel(now=0.0, max_deliveries=1, backoff_base=1.0)
        channel.publish("orders", "poison", message_id="p1")
        channel.poll()
        channel.nack("p1")
        letters = channel.dead_letters()
        self.assertEqual(len(letters), 1)
        self.assertIn(letters[0].reason_code, REASON_CODES)
        self.assertTrue(letters[0].reason_code)


class PartialImplementationTest(unittest.TestCase):
    def test_quota_cannot_be_bypassed_by_large_round(self) -> None:
        channel = DelayChannel(now=0.0, quota_per_topic=4)
        for index in range(100):
            channel.publish("flood", "f", message_id="f-%03d" % index)
        channel.publish("quiet", "q", message_id="q-1")
        batch = channel.poll(max_messages=100)
        flood = [item for item in batch if item.topic == "flood"]
        self.assertEqual(len(flood), 4)
        self.assertIn("q-1", ids(batch))

    def test_nack_does_not_retry_immediately(self) -> None:
        channel = DelayChannel(now=0.0, backoff_base=8.0, backoff_cap=60.0)
        channel.publish("orders", "a", message_id="a1")
        channel.poll()
        channel.nack("a1")
        channel.advance(1.0)
        self.assertEqual(channel.poll(), [])

    def test_cancelled_id_cannot_be_reused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "ledger.json")
            first = DelayChannel(store_path=store, now=0.0)
            first.publish("orders", "a", message_id="a1")
            first.cancel("a1")
            second = DelayChannel(store_path=store, now=0.0)
            with self.assertRaises(ValueError):
                second.publish("orders", "b", message_id="a1")

    def test_unknown_and_wrong_state_operations_return_false(self) -> None:
        channel = DelayChannel(now=0.0)
        channel.publish("orders", "a", deliver_after=50.0, message_id="a1")
        self.assertFalse(channel.ack("missing"))
        self.assertFalse(channel.nack("missing"))
        self.assertFalse(channel.cancel("missing"))
        self.assertFalse(channel.ack("a1"), "ack of pending must fail")
        self.assertFalse(channel.nack("a1"), "nack of pending must fail")
        channel.advance(50.0)
        channel.poll()
        channel.ack("a1")
        self.assertFalse(channel.cancel("a1"), "cancel of acked must fail")
        self.assertFalse(channel.ack("a1"), "second ack must fail")

    def test_delayed_message_not_in_stats_as_delivered(self) -> None:
        channel = DelayChannel(now=0.0)
        channel.publish("orders", "a", deliver_after=500.0, message_id="a1")
        stats = channel.stats()
        self.assertEqual(stats["pending"], 1)
        self.assertEqual(stats["inflight"], 0)
        self.assertEqual(stats["acked"], 0)


if __name__ == "__main__":
    unittest.main()
