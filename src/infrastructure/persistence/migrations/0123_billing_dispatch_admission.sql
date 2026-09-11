-- BIL-03/04: durable final lifecycle admission, adjustment review and fair retries.
-- No refund, credit or monetary policy is invented by this migration.
ALTER TABLE billing_charges
  ADD COLUMN dispatch_lifecycle_version bigint NULL
    CHECK (dispatch_lifecycle_version IS NULL OR dispatch_lifecycle_version >= 0),
  ADD COLUMN adjustment_required boolean NOT NULL DEFAULT false,
  ADD COLUMN adjustment_reason text NULL,
  ADD COLUMN adjustment_detected_at timestamptz NULL;

CREATE INDEX billing_charges_adjustment_review_idx
  ON billing_charges (tenant_id, adjustment_detected_at)
  WHERE adjustment_required;

COMMENT ON COLUMN billing_charges.dispatch_lifecycle_version IS
  'Count of immutable tenant lifecycle events at final dispatch admission, before HTTP.';
COMMENT ON COLUMN billing_charges.adjustment_required IS
  'Durable unresolved commercial review; never evidence that a refund or credit occurred.';

CREATE TABLE billing_collection_dispatch_attempts (
  tenant_id uuid NOT NULL,
  billing_period text NOT NULL,
  billing_revision bigint NOT NULL,
  attempt_count bigint NOT NULL DEFAULT 1 CHECK (attempt_count > 0),
  last_error_kind text NOT NULL CHECK (length(last_error_kind) BETWEEN 1 AND 100),
  last_attempt_at timestamptz NOT NULL DEFAULT now(),
  retry_not_before timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, billing_period, billing_revision),
  FOREIGN KEY (tenant_id, billing_period, billing_revision)
    REFERENCES billing_collection_authorizations(tenant_id, billing_period, billing_revision)
);
ALTER TABLE billing_collection_dispatch_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_collection_dispatch_attempts FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON billing_collection_dispatch_attempts FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
GRANT SELECT ON billing_collection_dispatch_attempts TO app;

COMMENT ON TABLE billing_collection_dispatch_attempts IS
  'Service-only retry scheduling for failed collection admission; immutable financial authorization remains separate.';
