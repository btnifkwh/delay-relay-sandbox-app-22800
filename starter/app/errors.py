"""Typed errors raised by the delay relay channel.

Every public validation failure is a ``ValueError`` subclass so
callers that already guard against ``ValueError`` keep working,
while operators can still tell a duplicate identifier apart from
a malformed topic or a backwards clock step in logs and metrics.
"""

from __future__ import annotations


class ChannelError(ValueError):
    """Base class for channel contract violations."""

    code = "channel_error"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class DuplicateMessageError(ChannelError):
    """A publish reused an identifier that already exists."""

    code = "duplicate_message_id"

    def __init__(self, message_id: str) -> None:
        super().__init__("duplicate message_id: " + message_id)
        self.message_id = message_id


class InvalidTopicError(ChannelError):
    """A publish named an empty or overlong topic."""

    code = "invalid_topic"


class InvalidDelayError(ChannelError):
    """A publish asked for a negative delivery delay."""

    code = "invalid_delay"


class ClockRegressionError(ChannelError):
    """The virtual clock was asked to move backwards."""

    code = "clock_regression"


class UnknownMessageError(ChannelError):
    """An operation named a message the channel has never seen."""

    code = "unknown_message"

    def __init__(self, message_id: str) -> None:
        super().__init__("unknown message_id: " + message_id)
        self.message_id = message_id


class InvalidTransitionError(ChannelError):
    """A lifecycle transition the state table does not allow."""

    code = "invalid_transition"

    def __init__(self, source: str, target: str) -> None:
        super().__init__("transition %s to %s is not allowed" % (source, target))
        self.source = source
        self.target = target


def error_code(exc: BaseException) -> str:
    """Return the stable machine readable code for an exception."""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        return code
    return exc.__class__.__name__.lower()


def is_contract_error(exc: BaseException) -> bool:
    """True when the exception is part of the public contract."""
    return isinstance(exc, ChannelError)
