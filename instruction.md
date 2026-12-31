# Delay relay: delayed delivery, retry backoff, dead letters, fair quotas

Package version 3.0.0.

You are extending a single-node message channel. Today `starter/app/`
only supports immediate delivery: a published message is visible at
once, a nack requeues it at once, one busy topic can fill every poll
round, nothing survives a restart, and poison messages loop forever.

Implement the capabilities below by editing only files under
`starter/app/`. Keep every public signature exactly as shipped.
Inside `starter/app/` use only the Python standard library; the
rubric rejects other imports there. Time is a virtual clock: it
moves only when `advance(seconds)` is called, and it never moves
backward.

The wider package also ships a service layer under
`service/relay_service/` that wraps the channel, mirrors every
operation into a Postgres event ledger through the pinned pg8000
driver, and caches channel statistics in Redis through the pinned
redis driver. The compose stack runs Postgres 16.4, Redis 7.2, an
API service exposing GET /health and GET /stats plus JSON POST
endpoints for publish, poll, ack, nack, cancel, and advance, a
solve service running the deterministic live workload, and a
verify service judging the current workspace tree against the
live stores. The service layer is fixed infrastructure: do not
edit it, and do not import its drivers from `starter/app/`.

## Public interface (unchanged)

```python
DelayChannel(store_path=None, now=0.0, visibility_timeout=30.0,
             max_deliveries=3, quota_per_topic=5,
             backoff_base=2.0, backoff_cap=60.0)
channel.publish(topic, payload, deliver_after=0.0, message_id=None) -> str
channel.poll(max_messages=10, topics=None) -> list[Delivery]
channel.ack(message_id) -> bool
channel.nack(message_id) -> bool
channel.cancel(message_id) -> bool
channel.dead_letters(topic=None) -> list[DeadLetter]
channel.message_state(message_id) -> str | None
channel.stats() -> dict[str, int]
channel.advance(seconds) -> float
channel.now -> float
backoff_delay(message_id, attempt, base, cap) -> float  # app.scheduler
```

`Delivery` carries `message_id`, `topic`, `payload`, `delivery_count`,
`due_at`, and `visibility_deadline`. `DeadLetter` carries
`message_id`, `topic`, `payload`, `reason_code`, `delivery_count`,
and `dead_at`. Message states are `pending`, `inflight`, `acked`,
`cancelled`, and `dead`.

## Required behavior

1. Delayed delivery. `publish(..., deliver_after=d)` makes the
   message due at `now + d`. It must never be returned by `poll`
   before its due time, and it must be deliverable at the exact due
   time. A negative delay or an empty topic raises `ValueError`.
   Publishing a `message_id` that already exists in any state,
   including acked or cancelled, raises `ValueError`.

2. Visibility timeout. `poll` moves a message to `inflight` with
   deadline `now + visibility_timeout` and increments its
   `delivery_count`. If the deadline passes without an ack, the
   message becomes deliverable again. It must not be redelivered
   before the deadline. `ack` succeeds only for an inflight message
   and is final: an acked message is never delivered again.

3. Exponential backoff with deterministic jitter. `nack` on an
   inflight message schedules the next attempt after
   `backoff_delay(message_id, delivery_count, backoff_base,
   backoff_cap)`. The helper must satisfy, for attempt starting at 1:
   the exponential part is `min(cap, base * 2 ** (attempt - 1))`, the
   jitter is between 0 and `0.5 * base` inclusive, the total is the
   exponential part plus the jitter, and the same inputs always give
   the same output. A nacked message is invisible until its new due
   time.

4. Dead-letter routing. When a message has already been delivered
   `max_deliveries` times and then fails again, it moves to `dead`
   instead of being scheduled again. Failure by nack uses reason
   code `delivery_limit_exceeded`. Failure by an expired visibility
   deadline uses reason code `visibility_timeout_exhausted`.
   `dead_letters(topic)` returns dead letters for that original
   topic only; `dead_letters()` returns all of them. Every dead
   letter carries a non-empty reason code from that set.

5. Per-topic quota with round-robin fairness. One `poll` call is one
   round. A round returns at most `quota_per_topic` messages from
   any single topic and at most `max_messages` in total. Within a
   round, topics take turns one message at a time, so a flood topic
   cannot starve a quiet topic. Within one topic, due messages are
   delivered in due-time order, ties broken by publish order.
   `poll(topics=[...])` restricts the round to those topics.

6. Persistence and restart recovery. When `store_path` is given,
   every state change is written to that path using only the
   standard library inside `starter/app/`. Constructing a new `DelayChannel` with the same
   `store_path` recovers delayed, pending, inflight, and dead
   messages with their due times, delivery counts, and reason codes.
   Acked and cancelled messages never come back after a restart.
   An inflight message whose visibility deadline has passed by the
   new channel clock is redelivered or dead-lettered by the same
   rules as in a live channel.

7. Cancellation. `cancel` succeeds for a pending or inflight
   message and is final: the message is never delivered again, in
   this process or after a restart. Cancelling an acked, dead,
   already cancelled, or unknown message returns `False`. `ack` and
   `nack` on an unknown or non-inflight message return `False`.

## Scenario fixture

`environment/seed_messages.json` holds 2400 synthetic messages over
3 topics with delays spread across a 2 hour virtual span.
`environment/clock_plan.json` fixes the clock step and two planned
restarts. `environment/channel_sim.py` replays the fixture against
any implementation of the interface and reports how many messages
were acked, dead-lettered, and cancelled, plus any early delivery.

## Scope rules

Edit only `starter/app/`. Do not modify `environment/`, `tests/`,
`grader/`, `service/`, `rubric.yaml`, or `blocking_criteria.yaml`. Grading reads
behavior through the public interface plus the rubric checks; any
internal design that satisfies the contract passes.
