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
