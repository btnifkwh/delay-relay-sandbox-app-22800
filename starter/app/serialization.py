"""Record serialization for the persisted ledger.

The wire shape is a plain JSON compatible mapping per record.
Keeping the codec apart from the store lets the store choose its
own container format while every reader agrees on field names,
defaults for older rows, and the checksum that guards a row.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.records import MessageRecord

RECORD_FIELDS = (
    "message_id",
    "topic",
    "payload",
    "seq",
    "state",
    "due_at",
    "delivery_count",
    "visibility_deadline",
    "dead_reason",
    "dead_at",
    "published_at",
    "last_change_at",
)


def record_to_dict(record: MessageRecord) -> dict[str, Any]:
    """Encode one record as a JSON compatible mapping."""
    return {
        "message_id": record.message_id,
        "topic": record.topic,
        "payload": record.payload,
        "seq": record.seq,
        "state": record.state,
        "due_at": record.due_at,
        "delivery_count": record.delivery_count,
        "visibility_deadline": record.visibility_deadline,
        "dead_reason": record.dead_reason,
        "dead_at": record.dead_at,
        "published_at": record.published_at,
        "last_change_at": record.last_change_at,
    }


def record_from_dict(data: dict[str, Any]) -> MessageRecord:
    """Decode one record mapping, filling defaults for old rows."""
    return MessageRecord(
        message_id=str(data["message_id"]),
        topic=str(data["topic"]),
        payload=str(data.get("payload", "")),
        seq=int(data.get("seq", 0)),
        state=str(data.get("state", "pending")),
        due_at=float(data.get("due_at", 0.0)),
        delivery_count=int(data.get("delivery_count", 0)),
        visibility_deadline=float(data.get("visibility_deadline", 0.0)),
        dead_reason=str(data.get("dead_reason", "")),
        dead_at=float(data.get("dead_at", 0.0)),
        published_at=float(data.get("published_at", 0.0)),
        last_change_at=float(data.get("last_change_at", 0.0)),
    )


def encode_record(record: MessageRecord) -> str:
    """Canonical JSON text for one record row."""
    return json.dumps(record_to_dict(record), sort_keys=True)


def decode_record(text: str) -> MessageRecord:
    """Parse canonical JSON text back into a record."""
    return record_from_dict(json.loads(text))


def record_checksum(record: MessageRecord) -> str:
    """Short digest identifying the exact encoded row."""
    digest = hashlib.sha256(encode_record(record).encode("utf-8"))
    return digest.hexdigest()[:16]


def encode_meta(seq: int, counter: int) -> str:
    """Canonical JSON text for channel sequence metadata."""
    return json.dumps({"seq": int(seq), "counter": int(counter)})


def decode_meta(text: str) -> tuple[int, int]:
    """Parse channel sequence metadata into its two counters."""
    data = json.loads(text)
    return int(data.get("seq", 0)), int(data.get("counter", 0))
