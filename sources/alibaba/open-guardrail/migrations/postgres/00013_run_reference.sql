-- +goose Up
CREATE TABLE run_reference (
    run_id BIGINT NOT NULL REFERENCES guardrail_run(id),
    run_key TEXT NOT NULL,
    workspace_id BIGINT NOT NULL,
    project_id BIGINT NOT NULL,
    run_created_at TIMESTAMPTZ NOT NULL,
    ref_kind TEXT NOT NULL,
    ref_id TEXT NOT NULL,
    PRIMARY KEY (run_id, ref_kind, ref_id)
);
CREATE INDEX run_reference_lookup ON run_reference (workspace_id, project_id, ref_kind, ref_id, run_created_at DESC, run_key DESC);
CREATE INDEX run_reference_run_key ON run_reference (workspace_id, project_id, run_key, ref_kind, ref_id);

-- +goose Down
DROP TABLE run_reference;
