"""Environment driven settings for the relay service layer."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ServiceConfig:
    """Connection settings read from the process environment."""

    pg_host: str = "db"
    pg_port: int = 5432
    pg_database: str = "relay"
    pg_user: str = "relay"
    redis_host: str = "cache"
    redis_port: int = 6379
    api_host: str = "0.0.0.0"
    api_port: int = 8080

    @classmethod
    def from_env(cls) -> "ServiceConfig":
        """Build settings from PGHOST style environment names."""
        return cls(
            pg_host=os.environ.get("PGHOST", "db"),
            pg_port=int(os.environ.get("PGPORT", "5432")),
            pg_database=os.environ.get("PGDATABASE", "relay"),
            pg_user=os.environ.get("PGUSER", "relay"),
            redis_host=os.environ.get("REDIS_HOST", "cache"),
            redis_port=int(os.environ.get("REDIS_PORT", "6379")),
            api_host=os.environ.get("API_HOST", "0.0.0.0"),
            api_port=int(os.environ.get("API_PORT", "8080")),
        )
