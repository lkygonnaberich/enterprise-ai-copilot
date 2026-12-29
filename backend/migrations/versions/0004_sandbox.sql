CREATE TABLE deliveries (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES users(id),
    ticket_id TEXT NOT NULL UNIQUE,
    review_id TEXT NOT NULL UNIQUE,
    amount_fen INTEGER NOT NULL CHECK (amount_fen > 0),
    status TEXT NOT NULL CHECK(status IN ('sending','received','withdrawing','withdrawn')),
    created_at TEXT NOT NULL,
    FOREIGN KEY(review_id, ticket_id, owner_id) REFERENCES review_runs(id, ticket_id, owner_id),
    UNIQUE(id, owner_id)
) STRICT;

CREATE TABLE delivery_keys (
    owner_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    delivery_id TEXT NOT NULL,
    request_hash TEXT NOT NULL CHECK(length(request_hash) = 64),
    FOREIGN KEY(delivery_id, owner_id) REFERENCES deliveries(id, owner_id),
    PRIMARY KEY(owner_id, idempotency_key)
) STRICT;

CREATE TABLE delivery_events (
    id TEXT PRIMARY KEY,
    delivery_id TEXT NOT NULL REFERENCES deliveries(id),
    ordinal INTEGER NOT NULL CHECK(ordinal BETWEEN 1 AND 4),
    action TEXT NOT NULL CHECK(action IN ('submit','withdraw')),
    channel TEXT NOT NULL CHECK(channel IN ('finance','inbox')),
    state TEXT NOT NULL CHECK(state IN ('queued','received','retry')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
    receipt_id TEXT UNIQUE,
    updated_at TEXT NOT NULL,
    CHECK((state='received') = (receipt_id IS NOT NULL)),
    CHECK((ordinal IN (1,2)) = (action='submit')),
    CHECK((ordinal IN (1,3)) = (channel='finance')),
    UNIQUE(delivery_id, ordinal),
    UNIQUE(id, delivery_id)
) STRICT;

CREATE TABLE sandbox_receipts (
    id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE REFERENCES delivery_events(id),
    payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64),
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE delivery_audit (
    delivery_id TEXT NOT NULL,
    sequence INTEGER NOT NULL CHECK(sequence >= 1),
    event_id TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('queued','received','retry')),
    created_at TEXT NOT NULL,
    FOREIGN KEY(event_id, delivery_id) REFERENCES delivery_events(id, delivery_id),
    PRIMARY KEY(delivery_id, sequence)
) STRICT;

CREATE TABLE inbox_messages (
    id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    owner_id TEXT NOT NULL,
    delivery_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    read_at TEXT,
    FOREIGN KEY(event_id, delivery_id) REFERENCES delivery_events(id, delivery_id),
    FOREIGN KEY(delivery_id, owner_id) REFERENCES deliveries(id, owner_id)
) STRICT;
CREATE INDEX inbox_by_owner ON inbox_messages(owner_id, created_at DESC, id);
