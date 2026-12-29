"""Persistence ledger for the delay relay channel.

Starter state: state lives only in process memory. A restart loses
delayed and in-flight messages, which is one of the gaps the feature
work has to close. The finished store must survive process restarts
using only the Python standard library.
"""

from __future__ import annotations

from typing import Any


class MemoryStore:
    """In-process ledger with the save and load shape of a real store."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path
        self._state: dict[str, Any] | None = None

    def load(self) -> dict[str, Any] | None:
        return self._state

    def save(self, state: dict[str, Any]) -> None:
        self._state = state
