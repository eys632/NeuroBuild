-- Existing immutable IFC/revision tables and migration 001 are unchanged.
CREATE TABLE target_reviews (
    workflow_id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES projects(project_id),
    base_revision_id uuid NOT NULL,
    state jsonb NOT NULL CHECK (jsonb_typeof(state) = 'object'),
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (project_id, base_revision_id) REFERENCES revisions(project_id, revision_id),
    UNIQUE(project_id, workflow_id),
    CHECK (state->>'workflow_id' = workflow_id::text),
    CHECK (state->'requirement'->>'project_id' = project_id::text),
    CHECK (state->'requirement'->>'base_revision_id' = base_revision_id::text)
);
CREATE UNIQUE INDEX review_proposal_identity ON target_reviews ((state->'proposal'->>'proposal_id'));
CREATE TABLE jobs (
    job_id uuid PRIMARY KEY,
    project_id uuid NOT NULL REFERENCES projects(project_id),
    base_revision_id uuid,
    workflow_id uuid,
    request_key uuid NOT NULL,
    request_fingerprint text NOT NULL CHECK (request_fingerprint ~ '^[0-9a-f]{64}$'),
    kind text NOT NULL CHECK (kind IN ('IMPORT_IFC','ANALYZE','CREATE_PROPOSAL','APPLY','BUILD_VIEWER')),
    status text NOT NULL DEFAULT 'queued' CHECK (status IN
        ('queued','running','succeeded','failed','cancelled','timed_out','interrupted')),
    payload jsonb NOT NULL,
    execution_id uuid NOT NULL UNIQUE,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 2),
    timeout_seconds integer NOT NULL CHECK (timeout_seconds BETWEEN 1 AND 300),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    started_at timestamptz,
    deadline_at timestamptz,
    finished_at timestamptz,
    error_code text,
    recovery_required boolean NOT NULL DEFAULT false,
    result_revision_id uuid,
    result_workflow_id uuid,
    UNIQUE(project_id, request_key),
    FOREIGN KEY (project_id, base_revision_id) REFERENCES revisions(project_id, revision_id),
    FOREIGN KEY (project_id, workflow_id) REFERENCES target_reviews(project_id, workflow_id),
    FOREIGN KEY (project_id, result_revision_id) REFERENCES revisions(project_id, revision_id),
    FOREIGN KEY (project_id, result_workflow_id) REFERENCES target_reviews(project_id, workflow_id)
);
CREATE INDEX jobs_claim ON jobs(created_at, job_id) WHERE status = 'queued';
CREATE UNIQUE INDEX one_workflow_action ON jobs(workflow_id, kind)
    WHERE workflow_id IS NOT NULL AND kind IN ('CREATE_PROPOSAL','APPLY');
CREATE UNIQUE INDEX one_revision_viewer ON jobs(base_revision_id, kind) WHERE kind = 'BUILD_VIEWER';
CREATE TABLE review_responses (
    workflow_id uuid NOT NULL REFERENCES target_reviews(workflow_id),
    action text NOT NULL CHECK (action IN ('TARGET','PROPOSAL')),
    request_key uuid NOT NULL,
    response_fingerprint text NOT NULL,
    job_id uuid REFERENCES jobs(job_id),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(workflow_id, action)
);
CREATE TRIGGER immutable_responses BEFORE UPDATE OR DELETE ON review_responses
    FOR EACH ROW EXECUTE FUNCTION reject_immutable_change();
CREATE TABLE viewer_artifacts (
    revision_id uuid PRIMARY KEY REFERENCES revisions(revision_id),
    source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    artifact jsonb NOT NULL,
    objects jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER immutable_viewers BEFORE UPDATE OR DELETE ON viewer_artifacts
    FOR EACH ROW EXECUTE FUNCTION reject_immutable_change();
