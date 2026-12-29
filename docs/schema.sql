-- P2 完整结构，针对 SQLite 3.37+ 空库。只供内存校验。现有数据库由 Alembic 升级。
PRAGMA foreign_keys = ON;

CREATE TABLE users (
    id TEXT PRIMARY KEY,
    alias TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('employee', 'knowledge_admin')),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1))
) STRICT;

CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
    state_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(state_json)),
    updated_at TEXT NOT NULL,
    UNIQUE (id, owner_id)
) STRICT;
CREATE INDEX sessions_recent ON sessions(owner_id, updated_at DESC, id);

CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    client_request_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('demo', 'llm')),
    status TEXT NOT NULL CHECK (status IN (
        'running', 'completed', 'needs_info', 'no_evidence', 'conflict',
        'manual_review', 'out_of_scope', 'failed', 'cancelled', 'interrupted'
    )),
    summary_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(summary_json)),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    CHECK ((status = 'running') = (ended_at IS NULL)),
    UNIQUE (session_id, client_request_id)
) STRICT;
CREATE UNIQUE INDEX runs_single_active ON runs(session_id) WHERE status = 'running';
CREATE INDEX runs_history ON runs(session_id, started_at, id);

CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (run_id, role)
) STRICT;

CREATE TABLE run_events (
    run_id TEXT NOT NULL REFERENCES runs(id),
    seq INTEGER NOT NULL CHECK (seq >= 1),
    event TEXT NOT NULL CHECK (event IN (
        'run_started', 'tool_started', 'tool_finished', 'citation', 'answer_delta',
        'needs_input', 'draft_ready', 'error', 'done'
    )),
    data_json TEXT NOT NULL CHECK (json_valid(data_json)),
    PRIMARY KEY (run_id, seq)
) STRICT;
CREATE UNIQUE INDEX run_one_done ON run_events(run_id) WHERE event = 'done';

CREATE TABLE tool_calls (
    run_id TEXT NOT NULL REFERENCES runs(id),
    step INTEGER NOT NULL CHECK (step >= 1),
    tool TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'failed', 'cancelled')),
    duration_ms INTEGER NOT NULL CHECK (duration_ms >= 0),
    summary_json TEXT NOT NULL CHECK (json_valid(summary_json)),
    PRIMARY KEY (run_id, step)
) STRICT;

CREATE TABLE documents (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    version TEXT NOT NULL,
    title TEXT NOT NULL,
    trust TEXT NOT NULL CHECK (trust IN ('policy', 'reference')),
    visibility TEXT NOT NULL CHECK (visibility IN ('employees', 'admin')),
    status TEXT NOT NULL CHECK (status IN ('processing', 'active', 'inactive', 'failed')),
    source_path TEXT NOT NULL,
    content_hash TEXT NOT NULL CHECK (length(content_hash) = 64),
    last_error TEXT,
    UNIQUE (document_id, version),
    UNIQUE (content_hash)
) STRICT;
CREATE INDEX documents_visible ON documents(status, visibility, trust);

CREATE TABLE clauses (
    clause_id TEXT PRIMARY KEY,
    document_row_id TEXT NOT NULL REFERENCES documents(id),
    category TEXT NOT NULL,
    scope TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    rule_json TEXT NOT NULL CHECK (json_valid(rule_json)),
    CHECK (effective_to IS NULL OR effective_from <= effective_to)
) STRICT;
CREATE INDEX clauses_match ON clauses(category, scope, effective_from, effective_to);
CREATE INDEX clauses_document ON clauses(document_row_id);

CREATE TABLE chunks (
    chunk_id TEXT PRIMARY KEY,
    clause_id TEXT NOT NULL REFERENCES clauses(clause_id),
    ordinal INTEGER NOT NULL CHECK (ordinal >= 1),
    body TEXT NOT NULL,
    content_hash TEXT NOT NULL CHECK (length(content_hash) = 64),
    UNIQUE (clause_id, ordinal)
) STRICT;

CREATE TABLE citations (
    run_id TEXT NOT NULL REFERENCES runs(id),
    chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id),
    as_of TEXT NOT NULL,
    rank INTEGER NOT NULL CHECK (rank >= 1),
    snapshot_json TEXT NOT NULL CHECK (json_valid(snapshot_json)),
    PRIMARY KEY (run_id, chunk_id, as_of)
) STRICT;
CREATE INDEX citations_source ON citations(chunk_id);

CREATE TABLE drafts (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('expense_review', 'trip_application')),
    status TEXT NOT NULL CHECK (status IN ('active', 'submitted', 'cancelled')),
    needs_recheck INTEGER NOT NULL DEFAULT 0 CHECK (needs_recheck IN (0, 1)),
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id, owner_id) REFERENCES sessions(id, owner_id),
    UNIQUE (id, owner_id),
    UNIQUE (session_id, task_id)
) STRICT;
CREATE UNIQUE INDEX drafts_single_active ON drafts(session_id) WHERE status = 'active';
CREATE INDEX drafts_by_owner ON drafts(owner_id, updated_at DESC, id);

CREATE TABLE draft_versions (
    draft_id TEXT NOT NULL REFERENCES drafts(id),
    version INTEGER NOT NULL CHECK (version >= 1),
    preview_ref TEXT NOT NULL UNIQUE,
    route TEXT NOT NULL CHECK (route IN ('blocked', 'standard', 'exception')),
    fields_json TEXT NOT NULL CHECK (json_valid(fields_json)),
    report_json TEXT NOT NULL CHECK (json_valid(report_json)),
    policy_hash TEXT NOT NULL CHECK (length(policy_hash) = 64),
    known_fen INTEGER CHECK (known_fen >= 0),
    within_fen INTEGER CHECK (within_fen >= 0),
    excess_fen INTEGER CHECK (excess_fen >= 0),
    pending_fen INTEGER CHECK (pending_fen >= 0),
    created_at TEXT NOT NULL,
    CHECK (
        (known_fen IS NULL AND within_fen IS NULL AND excess_fen IS NULL AND pending_fen IS NULL)
        OR (known_fen IS NOT NULL AND within_fen IS NOT NULL
            AND excess_fen IS NOT NULL AND pending_fen IS NOT NULL
            AND known_fen = within_fen + excess_fen + pending_fen)
    ),
    PRIMARY KEY (draft_id, version)
) STRICT;

CREATE TABLE tickets (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    draft_id TEXT NOT NULL,
    draft_version INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending_review', 'pending_manual_review')),
    snapshot_json TEXT NOT NULL CHECK (json_valid(snapshot_json)),
    created_at TEXT NOT NULL,
    FOREIGN KEY (draft_id, owner_id) REFERENCES drafts(id, owner_id),
    FOREIGN KEY (draft_id, draft_version) REFERENCES draft_versions(draft_id, version),
    UNIQUE (draft_id, draft_version),
    UNIQUE (id, owner_id)
) STRICT;
CREATE INDEX tickets_recent ON tickets(owner_id, created_at DESC, id);

CREATE TABLE confirmation_keys (
    owner_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_hash TEXT NOT NULL CHECK (length(request_hash) = 64),
    ticket_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (ticket_id, owner_id) REFERENCES tickets(id, owner_id),
    PRIMARY KEY (owner_id, idempotency_key)
) STRICT;
CREATE INDEX confirmation_ticket ON confirmation_keys(ticket_id);

CREATE TABLE feedback (
    run_id TEXT PRIMARY KEY REFERENCES runs(id),
    helpful INTEGER NOT NULL CHECK (helpful IN (0, 1)),
    issue_type TEXT,
    comment TEXT,
    source TEXT NOT NULL CHECK (source IN ('demo', 'test', 'user')),
    updated_at TEXT NOT NULL
) STRICT;

-- P1 由 0002 迁移。与业务消息分开管理。
CREATE TABLE index_builds (
    document_row_id TEXT NOT NULL REFERENCES documents(id),
    index_version TEXT NOT NULL,
    backend TEXT NOT NULL,
    model TEXT,
    dimension INTEGER CHECK (dimension > 0),
    status TEXT NOT NULL CHECK (status IN ('building', 'ready', 'failed', 'retired')),
    last_error TEXT,
    PRIMARY KEY (document_row_id, backend, index_version)
) STRICT;
CREATE UNIQUE INDEX index_single_ready ON index_builds(document_row_id, backend)
    WHERE status = 'ready';

CREATE TABLE evaluations (
    id TEXT PRIMARY KEY,
    dataset_version TEXT NOT NULL,
    variant TEXT NOT NULL CHECK (variant IN ('B0', 'V0', 'V1', 'V2', 'V3', 'workflow')),
    sample_count INTEGER NOT NULL CHECK (sample_count >= 0),
    status TEXT NOT NULL CHECK (status IN ('completed', 'failed', 'not_run')),
    report_json TEXT NOT NULL CHECK (json_valid(report_json)),
    created_at TEXT NOT NULL
) STRICT;
CREATE INDEX evaluations_history ON evaluations(dataset_version, created_at DESC);

CREATE TABLE uploads (
    document_row_id TEXT PRIMARY KEY REFERENCES documents(id),
    replaces_id TEXT REFERENCES documents(id),
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    created_at TEXT NOT NULL,
    CHECK(effective_to IS NULL OR effective_to >= effective_from)
) STRICT;

-- P2 企业标记、复核与本地沙箱。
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
