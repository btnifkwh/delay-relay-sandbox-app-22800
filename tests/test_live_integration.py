"""Live integration against real Postgres, Redis, and the API.

Skipped unless REQUIRE_LIVE_INFRA=1, which the compose verify
service sets. Each test talks over TCP to the real stores: the
event ledger table, the statistics cache, and the HTTP health
endpoint. Nothing here is mocked.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "starter"))
sys.path.insert(0, str(ROOT / "service"))

LIVE = os.environ.get("REQUIRE_LIVE_INFRA") == "1"


@unittest.skipUnless(LIVE, "live infrastructure not required")
class LiveIntegrationTest(unittest.TestCase):
    def test_postgres_event_ledger_round_trip(self) -> None:
        from relay_service.config import ServiceConfig
        from relay_service.pg_store import PgEventStore

        store = PgEventStore(ServiceConfig.from_env())
        try:
            self.assertTrue(store.ping())
            marker = "live-" + uuid.uuid4().hex[:12]
            before = store.count_events("published")
            store.record_event("published", marker, "orders", "probe")
            self.assertEqual(store.count_events("published"), before + 1)
            recent = store.recent_events(5)
            self.assertTrue(
                any(row["message_id"] == marker for row in recent)
            )
        finally:
            store.close()

    def test_redis_stats_cache_round_trip(self) -> None:
        from relay_service.cache_store import CacheStore
        from relay_service.config import ServiceConfig

        cache = CacheStore(ServiceConfig.from_env())
        try:
            self.assertTrue(cache.ping())
            marker = uuid.uuid4().hex[:12]
            cache.put_stats({"marker": marker, "states": {"total": 1}})
            loaded = cache.get_stats()
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["marker"], marker)
        finally:
            cache.close()

    def test_api_health_probes_both_stores(self) -> None:
        base = os.environ.get("API_BASE_URL", "http://api:8080")
        with urllib.request.urlopen(base + "/health", timeout=5) as reply:
            payload = json.loads(reply.read().decode("utf-8"))
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["database"])
        self.assertTrue(payload["cache"])

    def test_service_publish_poll_ack_mirrors_events(self) -> None:
        from relay_service.config import ServiceConfig
        from relay_service.core import RelayService

        service = RelayService(ServiceConfig.from_env())
        prefix = "svc-" + uuid.uuid4().hex[:8] + "-"
        try:
            service.publish("orders", "now", message_id=prefix + "a")
            service.publish(
                "orders", "later", deliver_after=60.0,
                message_id=prefix + "b",
            )
            batch = service.poll(max_messages=10)
            got = [row["message_id"] for row in batch]
            self.assertIn(prefix + "a", got)
            self.assertNotIn(prefix + "b", got)
            self.assertTrue(service.ack(prefix + "a"))
            health = service.health()
            self.assertTrue(health["database"])
            self.assertTrue(health["cache"])
            self.assertGreater(health["events"], 0)
            self.assertTrue(health["cached_stats_present"])
        finally:
            service.close()


if __name__ == "__main__":
    unittest.main()
