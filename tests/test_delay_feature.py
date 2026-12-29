"""Behavior tests for the delay relay feature contract."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "starter"))
sys.path.insert(0, str(ROOT / "environment"))

from app.channel import DelayChannel  # noqa: E402
from app.scheduler import backoff_delay  # noqa: E402


def ids(batch: list) -> list[str]:
    return [item.message_id for item in batch]


class DelayedDeliveryTest(unittest.TestCase):
    def test_immediate_message_is_visible(self) -> None:
        channel = DelayChannel(now=10.0)
        channel.publish("orders", "a", message_id="a1")
        self.assertEqual(ids(channel.poll()), ["a1"])

    def test_delayed_message_invisible_before_due(self) -> None:
        channel = DelayChannel(now=0.0)
        channel.publish("orders", "a", deliver_after=60.0, message_id="a1")
        self.assertEqual(channel.poll(), [])
        channel.advance(30.0)
        self.assertEqual(channel.poll(), [])

    def test_due_boundary_one_second_before_and_at_due(self) -> None:
        channel = DelayChannel(now=100.0)
        channel.publish("orders", "a", deliver_after=60.0, message_id="a1")
        channel.advance(59.0)
        self.assertEqual(channel.poll(), [], "visible one second before due")
        channel.advance(1.0)
        self.assertEqual(ids(channel.poll()), ["a1"], "not visible at due")

    def test_delayed_visible_after_due(self) -> None:
        channel = DelayChannel(now=0.0)
        channel.publish("orders", "a", deliver_after=5.0, message_id="a1")
        channel.advance(6.0)
        self.assertEqual(ids(channel.poll()), ["a1"])

    def test_fifo_within_topic_by_due_then_publish_order(self) -> None:
        channel = DelayChannel(now=0.0, quota_per_topic=10)
        channel.publish("orders", "late", deliver_after=20.0, message_id="m3")
        channel.publish("orders", "early", deliver_after=5.0, message_id="m1")
        channel.publish("orders", "same", deliver_after=5.0, message_id="m2")
        channel.advance(20.0)
        self.assertEqual(ids(channel.poll(max_messages=10)), ["m1", "m2", "m3"])

    def test_poll_respects_max_messages(self) -> None:
        channel = DelayChannel(now=0.0, quota_per_topic=10)
        for index in range(6):
            channel.publish("orders", "x", message_id="m%d" % index)
        self.assertEqual(len(channel.poll(max_messages=4)), 4)

    def test_poll_topics_filter(self) -> None:
        channel = DelayChannel(now=0.0)
        channel.publish("orders", "a", message_id="a1")
        channel.publish("digest", "b", message_id="b1")
        self.assertEqual(ids(channel.poll(topics=["digest"])), ["b1"])


class QuotaFairnessTest(unittest.TestCase):
    def test_quota_caps_flood_topic_per_round(self) -> None:
        channel = DelayChannel(now=0.0, quota_per_topic=3)
        for index in range(30):
            channel.publish("flood", "f", message_id="f-%02d" % index)
        batch = channel.poll(max_messages=30)
        self.assertEqual(len(batch), 3)

    def test_quiet_topic_not_starved_by_flood(self) -> None:
        channel = DelayChannel(now=0.0, quota_per_topic=2)
        for index in range(50):
            channel.publish("flood", "f", message_id="f-%02d" % index)
        channel.publish("quiet", "q", message_id="q-1")
        batch = channel.poll(max_messages=10)
        self.assertIn("q-1", ids(batch))
        flood = [item for item in batch if item.topic == "flood"]
        self.assertLessEqual(len(flood), 2)

    def test_round_robin_interleaves_topics(self) -> None:
        channel = DelayChannel(now=0.0, quota_per_topic=5)
        for index in range(3):
            channel.publish("alpha", "a", message_id="a%d" % index)
            channel.publish("beta", "b", message_id="b%d" % index)
        topics = [item.topic for item in channel.poll(max_messages=6)]
        self.assertEqual(
            topics, ["alpha", "beta", "alpha", "beta", "alpha", "beta"]
        )


class VisibilityAndAckTest(unittest.TestCase):
    def test_ack_is_final(self) -> None:
        channel = DelayChannel(now=0.0, visibility_timeout=10.0)
        channel.publish("orders", "a", message_id="a1")
        channel.poll()
        self.assertTrue(channel.ack("a1"))
        channel.advance(1000.0)
        self.assertEqual(channel.poll(), [])
        self.assertEqual(channel.message_state("a1"), "acked")

    def test_visibility_timeout_redelivers_unacked(self) -> None:
        channel = DelayChannel(now=0.0, visibility_timeout=10.0)
        channel.publish("orders", "a", message_id="a1")
        first = channel.poll()
        self.assertEqual(first[0].delivery_count, 1)
        channel.advance(11.0)
        second = channel.poll()
        self.assertEqual(ids(second), ["a1"])
        self.assertEqual(second[0].delivery_count, 2)

    def test_no_redelivery_before_visibility_deadline(self) -> None:
        channel = DelayChannel(now=0.0, visibility_timeout=10.0)
        channel.publish("orders", "a", message_id="a1")
        channel.poll()
        channel.advance(9.0)
        self.assertEqual(channel.poll(), [])


class BackoffAndDeadLetterTest(unittest.TestCase):
    def test_backoff_formula_bounds_and_determinism(self) -> None:
        for attempt in (1, 2, 3, 4, 5, 9):
            value = backoff_delay("msg-x", attempt, 2.0, 30.0)
            exponential = min(30.0, 2.0 * 2 ** (attempt - 1))
            self.assertGreaterEqual(value, exponential)
            self.assertLessEqual(value, exponential + 1.0)
            self.assertEqual(value, backoff_delay("msg-x", attempt, 2.0, 30.0))

    def test_backoff_grows_with_attempt(self) -> None:
        first = backoff_delay("msg-x", 1, 2.0, 1000.0)
        third = backoff_delay("msg-x", 3, 2.0, 1000.0)
        self.assertGreater(third, first + 4.0)

    def test_nack_waits_for_backoff(self) -> None:
        channel = DelayChannel(now=0.0, backoff_base=4.0, backoff_cap=60.0)
        channel.publish("orders", "a", message_id="a1")
        channel.poll()
        self.assertTrue(channel.nack("a1"))
        self.assertEqual(channel.poll(), [], "nacked message retried at once")
        wait = backoff_delay("a1", 1, 4.0, 60.0)
        channel.advance(wait - 0.5)
        self.assertEqual(channel.poll(), [])
        channel.advance(0.5)
        self.assertEqual(ids(channel.poll()), ["a1"])

    def test_delivery_limit_routes_to_dead_letter_with_reason(self) -> None:
        channel = DelayChannel(
            now=0.0, max_deliveries=3, backoff_base=1.0, backoff_cap=4.0
        )
        channel.publish("orders", "poison", message_id="p1")
        for _ in range(3):
            self.assertEqual(ids(channel.poll()), ["p1"])
            channel.nack("p1")
            channel.advance(10.0)
        self.assertEqual(channel.poll(), [])
        letters = channel.dead_letters("orders")
        self.assertEqual(len(letters), 1)
        self.assertEqual(letters[0].reason_code, "delivery_limit_exceeded")
        self.assertEqual(letters[0].delivery_count, 3)
        self.assertEqual(channel.dead_letters("digest"), [])
        self.assertEqual(len(channel.dead_letters()), 1)

    def test_visibility_exhaustion_dead_letters_with_reason(self) -> None:
        channel = DelayChannel(now=0.0, visibility_timeout=5.0, max_deliveries=2)
        channel.publish("orders", "a", message_id="a1")
        channel.poll()
        channel.advance(6.0)
        channel.poll()
        channel.advance(6.0)
        self.assertEqual(channel.poll(), [])
        letters = channel.dead_letters("orders")
        self.assertEqual(len(letters), 1)
        self.assertEqual(letters[0].reason_code, "visibility_timeout_exhausted")


class CancelAndValidationTest(unittest.TestCase):
    def test_cancel_delayed_message(self) -> None:
        channel = DelayChannel(now=0.0)
        channel.publish("orders", "a", deliver_after=30.0, message_id="a1")
        self.assertTrue(channel.cancel("a1"))
        channel.advance(60.0)
        self.assertEqual(channel.poll(), [])
        self.assertEqual(channel.message_state("a1"), "cancelled")

    def test_cancel_inflight_prevents_redelivery(self) -> None:
        channel = DelayChannel(now=0.0, visibility_timeout=5.0)
        channel.publish("orders", "a", message_id="a1")
        channel.poll()
        self.assertTrue(channel.cancel("a1"))
        channel.advance(60.0)
        self.assertEqual(channel.poll(), [])

    def test_duplicate_message_id_rejected(self) -> None:
        channel = DelayChannel(now=0.0)
        channel.publish("orders", "a", message_id="a1")
        with self.assertRaises(ValueError):
            channel.publish("orders", "b", message_id="a1")

    def test_invalid_inputs_raise(self) -> None:
        channel = DelayChannel(now=0.0)
        with self.assertRaises(ValueError):
            channel.publish("", "a")
        with self.assertRaises(ValueError):
            channel.publish("orders", "a", deliver_after=-1.0)
        with self.assertRaises(ValueError):
            channel.advance(-1.0)

    def test_stats_counts_states(self) -> None:
        channel = DelayChannel(now=0.0)
        channel.publish("orders", "a", message_id="a1")
        channel.publish("orders", "b", deliver_after=99.0, message_id="b1")
        channel.publish("orders", "c", message_id="c1")
        channel.cancel("c1")
        channel.poll()
        channel.ack("a1")
        stats = channel.stats()
        self.assertEqual(stats["acked"], 1)
        self.assertEqual(stats["pending"], 1)
        self.assertEqual(stats["cancelled"], 1)
        self.assertEqual(stats["total"], 3)


class PersistenceTest(unittest.TestCase):
    def test_delayed_survives_restart_still_invisible(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "ledger.json")
            first = DelayChannel(store_path=store, now=0.0)
            first.publish("orders", "a", deliver_after=100.0, message_id="a1")
            second = DelayChannel(store_path=store, now=50.0)
            self.assertEqual(second.poll(), [])
            second.advance(50.0)
            self.assertEqual(ids(second.poll()), ["a1"])

    def test_inflight_survives_restart_and_redelivers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "ledger.json")
            first = DelayChannel(store_path=store, now=0.0, visibility_timeout=10.0)
            first.publish("orders", "a", message_id="a1")
            first.poll()
            second = DelayChannel(store_path=store, now=5.0, visibility_timeout=10.0)
            self.assertEqual(second.poll(), [])
            second.advance(6.0)
            batch = second.poll()
            self.assertEqual(ids(batch), ["a1"])
            self.assertEqual(batch[0].delivery_count, 2)

    def test_dead_letter_survives_restart_with_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "ledger.json")
            first = DelayChannel(
                store_path=store, now=0.0, max_deliveries=1, backoff_base=1.0
            )
            first.publish("orders", "poison", message_id="p1")
            first.poll()
            first.nack("p1")
            second = DelayChannel(store_path=store, now=10.0, max_deliveries=1)
            letters = second.dead_letters("orders")
            self.assertEqual(len(letters), 1)
            self.assertEqual(letters[0].reason_code, "delivery_limit_exceeded")


class ScenarioFixtureTest(unittest.TestCase):
    def test_full_scenario_accounting(self) -> None:
        import channel_sim

        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "ledger.json")
            result = channel_sim.run_scenario(str(ROOT / "starter" / "app"), store)
        self.assertEqual(result["published"], 2400)
        self.assertEqual(result["topics"], 3)
        self.assertEqual(result["restarts"], 2)
        self.assertEqual(result["early_deliveries"], 0)
        self.assertEqual(result["pending"], 0)
        self.assertEqual(result["inflight"], 0)
        accounted = result["acked"] + result["dead"] + result["cancelled"]
        self.assertEqual(accounted, 2400)
        self.assertGreater(result["dead"], 0)
        self.assertGreater(result["redeliveries"], 0)


if __name__ == "__main__":
    unittest.main()
