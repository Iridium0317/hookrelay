CREATE TABLE IF NOT EXISTS endpoints (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    url        TEXT NOT NULL,
    secret     TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    endpoint_id UUID NOT NULL REFERENCES endpoints(id),
    type        TEXT NOT NULL,
    payload     JSONB NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',   -- pending | delivered | dead
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per HTTP request made to a receiver.
CREATE TABLE IF NOT EXISTS attempts (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id    UUID NOT NULL REFERENCES events(id),
    status_code INT,                               -- NULL = timeout or connection error
    error       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Events that are saved but not yet on the queue. See app/relay.py.
CREATE TABLE IF NOT EXISTS outbox (
    id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id UUID NOT NULL REFERENCES events(id)
);

-- M2: an optional Idempotency-Key makes repeated requests create one event.
-- The unique index, not application code, is what stops two concurrent requests.
ALTER TABLE events ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
ALTER TABLE events ADD COLUMN IF NOT EXISTS request_hash TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS events_idempotency_key
    ON events (endpoint_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
