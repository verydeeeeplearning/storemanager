-- PLAN_11 durable evaluation / promotion control plane.
-- Existing Phase 2 tables remain the metadata, run, version-registry, and
-- decision-audit records.  This migration adds only the missing immutable
-- proposal envelope and structured evidence needed to make the pure rules
-- executable without storing eval payloads.

ALTER TABLE eval_datasets
  ADD COLUMN tombstoned_at timestamptz NULL,
  ADD COLUMN tombstone_reason text NULL;
ALTER TABLE eval_datasets
  ADD CONSTRAINT eval_datasets_tombstone_shape
  CHECK (
    (tombstoned_at IS NULL AND tombstone_reason IS NULL)
    OR (tombstoned_at IS NOT NULL AND tombstone_reason IS NOT NULL)
  );

ALTER TABLE eval_runs
  ADD COLUMN evaluator_version text NOT NULL DEFAULT 'unspecified',
  ADD COLUMN promotion_metrics jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE eval_runs
  ADD CONSTRAINT eval_runs_promotion_metrics_object
  CHECK (jsonb_typeof(promotion_metrics) = 'object');
ALTER TABLE eval_runs
  ADD CONSTRAINT eval_runs_candidate_version_fk
  FOREIGN KEY (tenant_id, capability, candidate_version)
  REFERENCES model_versions(tenant_id, capability, version);

ALTER TABLE model_versions
  ADD COLUMN version_bundle jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE model_versions
  ADD CONSTRAINT model_versions_version_bundle_object
  CHECK (jsonb_typeof(version_bundle) = 'object');

ALTER TABLE promotion_decisions
  ADD COLUMN evidence jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE promotion_decisions
  ADD CONSTRAINT promotion_decisions_evidence_object
  CHECK (jsonb_typeof(evidence) = 'object');

CREATE TABLE promotion_proposals (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  capability text NOT NULL,
  eval_run_id uuid NOT NULL,
  proposal_key text NOT NULL,
  from_level text NOT NULL CHECK (from_level IN ('L0','L1','L2','L3','L4')),
  to_level text NOT NULL CHECK (to_level IN ('L0','L1','L2','L3','L4')),
  mutability_tier text NOT NULL CHECK (mutability_tier IN ('T0','T1','T2','T3')),
  candidate_version text NOT NULL,
  known_good_version text NOT NULL,
  candidate_bundle jsonb NOT NULL CHECK (jsonb_typeof(candidate_bundle) = 'object'),
  known_good_bundle jsonb NOT NULL CHECK (jsonb_typeof(known_good_bundle) = 'object'),
  runtime_identity jsonb NOT NULL CHECK (jsonb_typeof(runtime_identity) = 'object'),
  policy_snapshot jsonb NOT NULL CHECK (jsonb_typeof(policy_snapshot) = 'object'),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  proposed_by text NOT NULL,
  decided_by text NULL,
  audit_ref text NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz NULL,
  FOREIGN KEY (tenant_id, eval_run_id) REFERENCES eval_runs(tenant_id, id),
  FOREIGN KEY (tenant_id, capability, candidate_version)
    REFERENCES model_versions(tenant_id, capability, version),
  FOREIGN KEY (tenant_id, capability, known_good_version)
    REFERENCES model_versions(tenant_id, capability, version),
  UNIQUE (tenant_id, proposal_key),
  CHECK (candidate_version <> known_good_version),
  CHECK (
    (status = 'pending' AND decided_by IS NULL AND audit_ref IS NULL AND decided_at IS NULL)
    OR (status IN ('approved','rejected') AND decided_by IS NOT NULL
        AND audit_ref IS NOT NULL AND decided_at IS NOT NULL)
  )
);

CREATE UNIQUE INDEX model_versions_one_canary_per_capability
  ON model_versions (tenant_id, capability)
  WHERE status = 'canary';
CREATE INDEX eval_datasets_active_idx
  ON eval_datasets (tenant_id, capability, created_at DESC)
  WHERE tombstoned_at IS NULL;
CREATE INDEX promotion_proposals_pending_idx
  ON promotion_proposals (tenant_id, created_at, id)
  WHERE status = 'pending';

ALTER TABLE promotion_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE promotion_proposals FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON promotion_proposals
  FOR ALL
  TO app
  USING      (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
GRANT SELECT, INSERT, UPDATE, DELETE ON promotion_proposals TO app;
