"""Message identifier allocation.

Caller supplied identifiers are kept verbatim. When a publish
omits the identifier the allocator mints a stable sequential
name. The counter is part of the persisted metadata so a restart
never reissues a name that a recovered message still carries.
"""

from __future__ import annotations


class IdAllocator:
    """Sequential identifier source with a restorable counter."""

    def __init__(self, prefix: str = "msg", counter: int = 0) -> None:
        self._prefix = prefix
        self._counter = int(counter)
        self._minted = 0

    @property
    def counter(self) -> int:
        """Current counter value, persisted with channel metadata."""
        return self._counter

    @property
    def minted(self) -> int:
        """Identifiers minted by this process since construction."""
        return self._minted

    def restore(self, counter: int) -> None:
        """Adopt a counter recovered from the persisted metadata."""
        self._counter = max(self._counter, int(counter))

    def observe(self, message_id: str) -> None:
        """Advance past a recovered identifier in allocator format."""
        head, sep, tail = message_id.rpartition("-")
        if sep and head == self._prefix and tail.isdigit():
            self.restore(int(tail))

    def mint(self, taken: set[str]) -> str:
        """Mint the next identifier that is not already taken."""
        while True:
            self._counter += 1
            candidate = "%s-%06d" % (self._prefix, self._counter)
            if candidate not in taken:
                self._minted += 1
                return candidate

    def describe(self) -> dict[str, int]:
        """Allocator counters for health reporting."""
        return {"counter": self._counter, "minted": self._minted}
