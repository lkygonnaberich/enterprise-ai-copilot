CREATE TABLE review_flows (
    owner_id TEXT NOT NULL REFERENCES users(id),
    version INTEGER NOT NULL CHECK(version >= 0),
    flow_json TEXT NOT NULL CHECK(json_valid(flow_json)),
    saved_at TEXT,
    PRIMARY KEY(owner_id, version),
    CHECK((version = 0) = (saved_at IS NULL))
) STRICT;

CREATE TABLE review_runs (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    ticket_id TEXT NOT NULL,
    sequence INTEGER NOT NULL CHECK(sequence > 0),
    workflow_version INTEGER NOT NULL,
    snapshot_hash TEXT NOT NULL CHECK(length(snapshot_hash) = 64),
    preview_ref TEXT NOT NULL UNIQUE,
    report_json TEXT NOT NULL CHECK(json_valid(report_json)),
    created_at TEXT NOT NULL,
    FOREIGN KEY(ticket_id, owner_id) REFERENCES tickets(id, owner_id),
    FOREIGN KEY(owner_id, workflow_version) REFERENCES review_flows(owner_id, version),
    UNIQUE(id, ticket_id, owner_id),
    UNIQUE(ticket_id, sequence)
) STRICT;

CREATE TABLE tenant_identity (
    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
    tenant TEXT NOT NULL CHECK(tenant IN ('demo','branch'))
) STRICT;
