"""Redis cache for channel statistics snapshots.

After every service operation the latest channel report is
written to Redis with the pinned redis driver, so dashboards
and the health endpoint can read a fresh snapshot without
touching the channel process. The cache is advisory only;
delivery decisions never read it back.
"""

from __future__ import annotations

import json
from typing import Any

import redis

from relay_service.config import ServiceConfig

STATS_KEY = "delay-relay:stats"
HEALTH_KEY = "delay-relay:health"


class CacheStore:
    """Small wrapper over one Redis client."""

    def __init__(self, config: ServiceConfig) -> None:
        self._client = redis.Redis(
            host=config.redis_host,
            port=config.redis_port,
            decode_responses=True,
            socket_connect_timeout=5,
        )

    def ping(self) -> bool:
        """True when Redis answers PING."""
        return bool(self._client.ping())

    def put_stats(self, report: dict[str, Any]) -> None:
        """Cache one channel report snapshot as JSON."""
        self._client.set(STATS_KEY, json.dumps(report, sort_keys=True))

    def get_stats(self) -> dict[str, Any] | None:
        """Cached report snapshot, or None when never written."""
        raw = self._client.get(STATS_KEY)
        if raw is None:
            return None
        return json.loads(raw)

    def put_health(self, payload: dict[str, Any]) -> None:
        """Cache one health snapshot as JSON."""
        self._client.set(HEALTH_KEY, json.dumps(payload, sort_keys=True))

    def close(self) -> None:
        """Close the Redis connection pool."""
        self._client.close()
