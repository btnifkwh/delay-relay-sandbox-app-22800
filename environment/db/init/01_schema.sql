CREATE TABLE IF NOT EXISTS relay_events (
    id BIGSERIAL PRIMARY KEY,
    kind TEXT NOT NULL,
    message_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS relay_events_message_idx
    ON relay_events (message_id);
CREATE INDEX IF NOT EXISTS relay_events_kind_idx
    ON relay_events (kind);
