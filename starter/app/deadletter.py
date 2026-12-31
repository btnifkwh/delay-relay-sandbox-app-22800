"""Dead-letter book keeping routed poison messages.

When a message exhausts its delivery attempts the channel
routes it here with a reason code. The book keeps dead letters
in routing order and answers per topic queries. Records also
stay in the main ledger, so a restart rebuilds the book from
the recovered rows without a second store.
"""

from __future__ import annotations

from app.records import DEAD, DeadLetter, MessageRecord

REASON_DELIVERY_LIMIT = "delivery_limit_exceeded"
REASON_VISIBILITY_LIMIT = "visibility_timeout_exhausted"
KNOWN_REASONS = (REASON_DELIVERY_LIMIT, REASON_VISIBILITY_LIMIT)


class DeadLetterBook:
    """Ordered collection of routed dead letters."""

    def __init__(self) -> None:
        self._letters: list[DeadLetter] = []
        self._seen: set[str] = set()

    def route(self, record: MessageRecord, reason_code: str, at: float) -> bool:
        """Route one exhausted record, False when already routed."""
        if record.message_id in self._seen:
            return False
        record.dead_reason = reason_code
        record.dead_at = float(at)
        self._seen.add(record.message_id)
        self._letters.append(record.to_dead_letter())
        return True

    def rebuild(self, records: list[MessageRecord]) -> int:
        """Rebuild the book from recovered ledger rows."""
        self._letters = []
        self._seen = set()
        dead = [record for record in records if record.state == DEAD]
        for record in sorted(dead, key=lambda item: (item.dead_at, item.seq)):
            self._seen.add(record.message_id)
            self._letters.append(record.to_dead_letter())
        return len(self._letters)

    def letters(self, topic: str | None = None) -> list[DeadLetter]:
        """Dead letters overall or for one original topic."""
        if topic is None:
            return list(self._letters)
        return [letter for letter in self._letters if letter.topic == topic]

    def counts_by_reason(self) -> dict[str, int]:
        """Routed totals grouped by reason code."""
        counts: dict[str, int] = {}
        for letter in self._letters:
            counts[letter.reason_code] = counts.get(letter.reason_code, 0) + 1
        return counts

    def counts_by_topic(self) -> dict[str, int]:
        """Routed totals grouped by original topic."""
        counts: dict[str, int] = {}
        for letter in self._letters:
            counts[letter.topic] = counts.get(letter.topic, 0) + 1
        return counts

    def __len__(self) -> int:
        return len(self._letters)
