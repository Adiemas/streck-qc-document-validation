-- ============================================================
-- Streck QC Verifier — initial schema (V1)
--
-- Source of truth: docs/04_DATA_MODELS_AND_SCHEMAS.md §5
-- Mirrored in: app/models/db.py
--
-- Apply locally with:
--   psql $DATABASE_URL -f migrations/0001_initial.sql
-- ============================================================

-- ============================================================
-- verification_jobs — one row per upload pair
-- ============================================================
CREATE TABLE IF NOT EXISTS verification_jobs (
    job_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    status           VARCHAR(32) NOT NULL,
    submitted_by     VARCHAR(128) NOT NULL,
    submitted_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at     TIMESTAMPTZ,
    lot_number       VARCHAR(64),
    po_number        VARCHAR(64),
    po_blob_url      TEXT NOT NULL,
    coc_blob_url     TEXT NOT NULL,
    error_message    TEXT,
    retry_count      INT NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_jobs_status     ON verification_jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_lot        ON verification_jobs(lot_number);
CREATE INDEX IF NOT EXISTS idx_jobs_submitted  ON verification_jobs(submitted_at DESC);

-- ============================================================
-- extraction_runs — raw Claude responses for replay + audit
-- ============================================================
CREATE TABLE IF NOT EXISTS extraction_runs (
    run_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id              UUID NOT NULL REFERENCES verification_jobs(job_id) ON DELETE CASCADE,
    model               VARCHAR(64) NOT NULL,
    input_tokens        INT NOT NULL,
    output_tokens       INT NOT NULL,
    cache_read_tokens   INT NOT NULL DEFAULT 0,
    cache_write_tokens  INT NOT NULL DEFAULT 0,
    latency_ms          INT NOT NULL,
    raw_response        JSONB NOT NULL,
    parsed_response     JSONB NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_runs_job ON extraction_runs(job_id);

-- ============================================================
-- extracted_fields — flattened, one row per (job, document, field)
-- ============================================================
CREATE TABLE IF NOT EXISTS extracted_fields (
    field_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id          UUID NOT NULL REFERENCES verification_jobs(job_id) ON DELETE CASCADE,
    document_type   VARCHAR(32) NOT NULL,
    field_name      VARCHAR(64) NOT NULL,
    field_value     TEXT,
    raw_value_seen  TEXT,
    confidence      NUMERIC(4,3) NOT NULL,
    citation        JSONB,
    UNIQUE (job_id, document_type, field_name)
);

CREATE INDEX IF NOT EXISTS idx_fields_job_doc ON extracted_fields(job_id, document_type);
CREATE INDEX IF NOT EXISTS idx_fields_low_conf ON extracted_fields(job_id)
    WHERE confidence < 0.8;

-- ============================================================
-- field_results — per-field PASS/FAIL outcomes from validation
-- ============================================================
CREATE TABLE IF NOT EXISTS field_results (
    result_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id              UUID NOT NULL REFERENCES verification_jobs(job_id) ON DELETE CASCADE,
    field_name          VARCHAR(64) NOT NULL,
    status              VARCHAR(8)  NOT NULL,
    comparison_type     VARCHAR(32) NOT NULL,
    explanation         TEXT,
    low_confidence_flag BOOLEAN NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (job_id, field_name)
);

CREATE INDEX IF NOT EXISTS idx_results_job_status ON field_results(job_id, status);

-- ============================================================
-- discrepancies — failed field records with reviewer context
-- ============================================================
CREATE TABLE IF NOT EXISTS discrepancies (
    discrepancy_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id             UUID NOT NULL REFERENCES verification_jobs(job_id) ON DELETE CASCADE,
    field_name         VARCHAR(64) NOT NULL,
    po_value           TEXT,
    coc_value          TEXT,
    po_raw_value       TEXT,
    coc_raw_value      TEXT,
    comparison_type    VARCHAR(32) NOT NULL,
    explanation        TEXT NOT NULL,
    po_citation        JSONB,
    coc_citation       JSONB,
    low_confidence_flag BOOLEAN NOT NULL DEFAULT FALSE,
    status             VARCHAR(32) NOT NULL DEFAULT 'OPEN',
    resolution_action  VARCHAR(32),
    resolution_notes   TEXT,
    resolved_by        VARCHAR(128),
    resolved_at        TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_disc_job    ON discrepancies(job_id);
CREATE INDEX IF NOT EXISTS idx_disc_status ON discrepancies(status);

-- ============================================================
-- audit_log — append-only event stream
-- ============================================================
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id     BIGSERIAL PRIMARY KEY,
    job_id       UUID REFERENCES verification_jobs(job_id) ON DELETE SET NULL,
    actor        VARCHAR(128) NOT NULL,
    action       VARCHAR(64) NOT NULL,
    payload      JSONB,
    occurred_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_job  ON audit_log(job_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log(occurred_at DESC);

-- ============================================================
-- extraction_failures — quarantine for schema-violation cases
-- ============================================================
CREATE TABLE IF NOT EXISTS extraction_failures (
    failure_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id          UUID REFERENCES verification_jobs(job_id),
    raw_response    JSONB,
    schema_version  VARCHAR(64),
    error_message   TEXT,
    retry_count     INT NOT NULL DEFAULT 0,
    triaged_at      TIMESTAMPTZ,
    triaged_by      VARCHAR(128),
    triage_notes    TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
