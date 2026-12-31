"""Service core binding the channel to Postgres and Redis."""

from __future__ import annotations

import os
import tempfile
from typing import Any

from app.channel import DelayChannel
from relay_service.cache_store import CacheStore
from relay_service.config import ServiceConfig
from relay_service.pg_store import PgEventStore


class RelayService:
    """Channel operations mirrored to the event ledger and cache."""

    def __init__(self, config: ServiceConfig | None = None) -> None:
        self._config = config or ServiceConfig.from_env()
        self._pg = PgEventStore(self._config)
        self._cache = CacheStore(self._config)
        handle, path = tempfile.mkstemp(prefix="relay-ledger-")
        self._store_path = path
        os.close(handle)
        os.unlink(path)
        self._channel = DelayChannel(
            store_path=self._store_path,
            now=0.0,
            visibility_timeout=30.0,
            max_deliveries=3,
            quota_per_topic=5,
            backoff_base=2.0,
            backoff_cap=60.0,
        )

    @property
    def channel(self) -> DelayChannel:
        """The wrapped channel instance."""
        return self._channel

    def _sync(self, kind: str, message_id: str, topic: str) -> None:
        self._pg.record_event(kind, message_id, topic)
        self._cache.put_stats(self._channel.report())

    def publish(
        self, topic: str, payload: str, deliver_after: float = 0.0,
        message_id: str | None = None,
    ) -> str:
        """Publish through the channel and mirror the event."""
        chosen = self._channel.publish(
            topic, payload, deliver_after=deliver_after,
            message_id=message_id,
        )
        self._sync("published", chosen, topic)
        return chosen

    def poll(self, max_messages: int = 10) -> list[dict[str, Any]]:
        """Run one poll round and mirror each delivery."""
        batch = self._channel.poll(max_messages=max_messages)
        rows = []
        for delivery in batch:
            self._sync("delivered", delivery.message_id, delivery.topic)
            rows.append({
                "message_id": delivery.message_id,
                "topic": delivery.topic,
                "payload": delivery.payload,
                "delivery_count": delivery.delivery_count,
                "due_at": delivery.due_at,
            })
        return rows

    def ack(self, message_id: str) -> bool:
        """Acknowledge one delivery and mirror the outcome."""
        done = self._channel.ack(message_id)
        if done:
            self._sync("acked", message_id, "")
        return done

    def nack(self, message_id: str) -> bool:
        """Fail one delivery and mirror the outcome."""
        done = self._channel.nack(message_id)
        if done:
            self._sync("nacked", message_id, "")
        return done

    def cancel(self, message_id: str) -> bool:
        """Cancel one message and mirror the outcome."""
        done = self._channel.cancel(message_id)
        if done:
            self._sync("cancelled", message_id, "")
        return done

    def advance(self, seconds: float) -> float:
        """Step the virtual clock and refresh the cached report."""
        moment = self._channel.advance(seconds)
        self._cache.put_stats(self._channel.report())
        return moment

    def health(self) -> dict[str, Any]:
        """Health mapping probing Postgres, Redis, and the channel."""
        payload = {
            "status": "ok",
            "database": self._pg.ping(),
            "cache": self._cache.ping(),
            "events": self._pg.count_events(),
            "channel": self._channel.health(),
            "cached_stats_present": self._cache.get_stats() is not None,
        }
        self._cache.put_health(
            {"status": payload["status"], "events": payload["events"]}
        )
        return payload

    def stats(self) -> dict[str, Any]:
        """Channel report plus ledger event totals."""
        report = self._channel.report()
        report["ledger_events"] = self._pg.count_events()
        return report

    def close(self) -> None:
        """Release channel, database, and cache resources."""
        self._channel.close()
        self._pg.close()
        self._cache.close()
