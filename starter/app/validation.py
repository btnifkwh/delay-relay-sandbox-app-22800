"""Input validation for publish and poll operations.

Validation lives apart from the channel so the HTTP service layer
and the simulator can reject malformed work with the same rules
and the same error codes before anything reaches the scheduler.
"""

from __future__ import annotations

from app.errors import InvalidDelayError, InvalidTopicError

MAX_TOPIC_LENGTH = 128
MAX_PAYLOAD_LENGTH = 65536
MAX_MESSAGE_ID_LENGTH = 256


def validate_topic(topic: str) -> str:
    """Return the topic unchanged or raise for an unusable name."""
    if not isinstance(topic, str) or not topic.strip():
        raise InvalidTopicError("topic must not be empty")
    if len(topic) > MAX_TOPIC_LENGTH:
        raise InvalidTopicError("topic exceeds the length limit")
    if any(ord(char) < 32 for char in topic):
        raise InvalidTopicError("topic contains control characters")
    return topic


def validate_payload(payload: str) -> str:
    """Return the payload unchanged or raise when it is unusable."""
    if not isinstance(payload, str):
        raise ValueError("payload must be text")
    if len(payload) > MAX_PAYLOAD_LENGTH:
        raise ValueError("payload exceeds the length limit")
    return payload


def validate_delay(deliver_after: float) -> float:
    """Return the delay as a float or raise when it is negative."""
    delay = float(deliver_after)
    if delay < 0:
        raise InvalidDelayError("deliver_after must not be negative")
    return delay


def validate_message_id(message_id: str | None) -> str | None:
    """Return an optional caller supplied identifier after checks."""
    if message_id is None:
        return None
    if not isinstance(message_id, str) or not message_id:
        raise ValueError("message_id must not be empty")
    if len(message_id) > MAX_MESSAGE_ID_LENGTH:
        raise ValueError("message_id exceeds the length limit")
    return message_id


def validate_poll_request(max_messages: int, topics: list[str] | None) -> int:
    """Check a poll round request and return its effective limit."""
    limit = int(max_messages)
    if limit < 0:
        raise ValueError("max_messages must not be negative")
    if topics is not None:
        for topic in topics:
            validate_topic(topic)
    return limit


def validate_publish(
    topic: str,
    payload: str,
    deliver_after: float,
    message_id: str | None,
) -> tuple[str, str, float, str | None]:
    """Validate one publish call and return normalized fields."""
    return (
        validate_topic(topic),
        validate_payload(payload),
        validate_delay(deliver_after),
        validate_message_id(message_id),
    )
