-- M2 eval trust boundary: reviewed dataset attestations and immutable runtime feedback.
-- Client-computed gate booleans are intentionally absent from this schema.

CREATE TABLE eval_candidate_attestations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  capability text NOT NULL CHECK (btrim(capability) <> ''),
  candidate_manifest jsonb NOT NULL CHECK (
    jsonb_typeof(candidate_manifest) = 'array' AND jsonb_array_length(candidate_manifest) > 0
  ),
  candidate_digest text NOT NULL CHECK (candidate_digest ~ '^[0-9a-f]{64}$'),
  snapshot_sha256 text NOT NULL CHECK (snapshot_sha256 ~ '^[0-9a-f]{64}$'),
  evidence_ref text NOT NULL CHECK (
    evidence_ref LIKE '%:%' AND evidence_ref !~ '[[:space:]]'
  ),
  evidence_digest text NOT NULL CHECK (evidence_digest ~ '^[0-9a-f]{64}$'),
  attestation_digest text NOT NULL CHECK (attestation_digest ~ '^[0-9a-f]{64}$'),
  reviewer_id text NOT NULL CHECK (btrim(reviewer_id) <> ''),
  reviewer_role text NOT NULL CHECK (reviewer_role IN ('owner','hq_admin')),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  reviewed_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key)
);

CREATE OR REPLACE FUNCTION app.prepare_eval_candidate_attestation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  authenticated_actor text;
  authenticated_role text;
BEGIN
  authenticated_actor := app.current_actor_id();
  authenticated_role := app.current_actor_role();
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR authenticated_actor IS NULL
    OR authenticated_role NOT IN ('owner','hq_admin')
  THEN
    RAISE EXCEPTION 'authenticated eval reviewer is required' USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM tenant_memberships
    WHERE tenant_id=NEW.tenant_id AND user_id=authenticated_actor
      AND role=authenticated_role AND status='active'
  ) THEN
    RAISE EXCEPTION 'active eval reviewer membership is required' USING ERRCODE='42501';
  END IF;
  NEW.reviewer_id := authenticated_actor;
  NEW.reviewer_role := authenticated_role;
  NEW.reviewed_at := clock_timestamp();
  RETURN NEW;
END
$$;

CREATE TRIGGER eval_candidate_attestation_identity
  BEFORE INSERT ON eval_candidate_attestations
  FOR EACH ROW EXECUTE FUNCTION app.prepare_eval_candidate_attestation();
CREATE TRIGGER eval_candidate_attestations_append_only
  BEFORE UPDATE OR DELETE ON eval_candidate_attestations
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

ALTER TABLE eval_datasets ADD COLUMN attestation_id uuid NULL;
ALTER TABLE eval_datasets ADD CONSTRAINT eval_datasets_attestation_fk
  FOREIGN KEY (tenant_id, attestation_id)
  REFERENCES eval_candidate_attestations(tenant_id, id);

CREATE OR REPLACE FUNCTION app.enforce_eval_dataset_attestation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  attested_capability text;
  attested_snapshot text;
BEGIN
  IF NEW.attestation_id IS NULL THEN
    -- Existing administrator-seeded fixtures remain readable, but every app/API insert
    -- after this migration must be backed by a reviewed attestation.
    IF current_user = 'app' OR app.current_actor_id() IS NOT NULL THEN
      RAISE EXCEPTION 'eval dataset attestation is required' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  SELECT capability,snapshot_sha256
    INTO attested_capability,attested_snapshot
    FROM eval_candidate_attestations
    WHERE tenant_id=NEW.tenant_id AND id=NEW.attestation_id;
  IF NOT FOUND OR attested_capability <> NEW.capability OR attested_snapshot <> NEW.sha256 THEN
    RAISE EXCEPTION 'eval dataset attestation does not match dataset'
      USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION app.restrict_eval_dataset_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'eval dataset is immutable; tombstone it instead' USING ERRCODE='42501';
  END IF;
  IF ROW(NEW.id,NEW.tenant_id,NEW.capability,NEW.version,NEW.sha256,NEW.as_of,
         NEW.redacted,NEW.created_at,NEW.attestation_id)
     IS DISTINCT FROM
     ROW(OLD.id,OLD.tenant_id,OLD.capability,OLD.version,OLD.sha256,OLD.as_of,
         OLD.redacted,OLD.created_at,OLD.attestation_id)
    OR OLD.tombstoned_at IS NOT NULL
    OR NEW.tombstoned_at IS NULL
    OR NULLIF(btrim(NEW.tombstone_reason), '') IS NULL
  THEN
    RAISE EXCEPTION 'eval dataset immutable fields cannot be changed' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER eval_dataset_attestation_insert
  BEFORE INSERT ON eval_datasets
  FOR EACH ROW EXECUTE FUNCTION app.enforce_eval_dataset_attestation();
CREATE TRIGGER eval_dataset_restrict_update
  BEFORE UPDATE ON eval_datasets
  FOR EACH ROW EXECUTE FUNCTION app.restrict_eval_dataset_mutation();
CREATE TRIGGER eval_dataset_reject_delete
  BEFORE DELETE ON eval_datasets
  FOR EACH ROW EXECUTE FUNCTION app.restrict_eval_dataset_mutation();

CREATE OR REPLACE FUNCTION app.restrict_server_eval_run_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.server_generated THEN
    RAISE EXCEPTION 'server-generated eval run evidence is immutable' USING ERRCODE='42501';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER eval_runs_reject_server_evidence_mutation
  BEFORE UPDATE OR DELETE ON eval_runs
  FOR EACH ROW EXECUTE FUNCTION app.restrict_server_eval_run_mutation();

CREATE TABLE runtime_feedback_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  source_run_id uuid NOT NULL,
  trace_id text NOT NULL CHECK (btrim(trace_id) <> ''),
  capability text NOT NULL CHECK (btrim(capability) <> ''),
  candidate_version text NULL,
  kind text NOT NULL CHECK (
    kind IN ('accepted','rejected','corrected','overridden','rule_blocked')
  ),
  feedback_source text NOT NULL CHECK (feedback_source IN ('explicit','indirect','rule')),
  feedback_key text NOT NULL CHECK (btrim(feedback_key) <> ''),
  evidence_ref text NOT NULL CHECK (evidence_ref LIKE '%:%' AND evidence_ref !~ '[[:space:]]'),
  actor_id text NOT NULL CHECK (btrim(actor_id) <> ''),
  actor_role text NOT NULL CHECK (
    actor_role IN ('owner','hq_admin','store_manager','staff','auditor')
  ),
  event_digest text NOT NULL CHECK (event_digest ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  occurred_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, source_run_id) REFERENCES graph_runs(tenant_id, run_id),
  FOREIGN KEY (tenant_id, capability, candidate_version)
    REFERENCES model_versions(tenant_id, capability, version),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key)
);

CREATE OR REPLACE FUNCTION app.prepare_runtime_feedback_event() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  authenticated_actor text;
  authenticated_role text;
  run_capability text;
  selected_candidate text;
BEGIN
  authenticated_actor := app.current_actor_id();
  authenticated_role := app.current_actor_role();
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR authenticated_actor IS NULL OR authenticated_role IS NULL
  THEN
    RAISE EXCEPTION 'authenticated feedback actor is required' USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM tenant_memberships
    WHERE tenant_id=NEW.tenant_id AND user_id=authenticated_actor
      AND role=authenticated_role AND status='active'
      AND (store_id=NEW.store_id OR (
        store_id IS NULL AND authenticated_role IN ('owner','hq_admin')
      ))
  ) THEN
    RAISE EXCEPTION 'active store membership is required' USING ERRCODE='42501';
  END IF;
  SELECT capability INTO run_capability
    FROM graph_runs
    WHERE tenant_id=NEW.tenant_id AND run_id=NEW.source_run_id
      AND store_id=NEW.store_id
      AND runtime_identity->>'trace_id'=NEW.trace_id
    FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'feedback run binding is invalid' USING ERRCODE='23514';
  END IF;
  SELECT CASE WHEN assignment='candidate' THEN selected_variant->>'variant_ref' END
    INTO selected_candidate
    FROM runtime_canary_assignments
    WHERE tenant_id=NEW.tenant_id AND run_id=NEW.source_run_id;
  NEW.actor_id := authenticated_actor;
  NEW.actor_role := authenticated_role;
  NEW.capability := run_capability;
  NEW.candidate_version := selected_candidate;
  NEW.occurred_at := clock_timestamp();
  RETURN NEW;
END
$$;

CREATE TRIGGER runtime_feedback_identity
  BEFORE INSERT ON runtime_feedback_events
  FOR EACH ROW EXECUTE FUNCTION app.prepare_runtime_feedback_event();
CREATE TRIGGER runtime_feedback_events_append_only
  BEFORE UPDATE OR DELETE ON runtime_feedback_events
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

ALTER TABLE eval_candidate_attestations ENABLE ROW LEVEL SECURITY;
ALTER TABLE eval_candidate_attestations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON eval_candidate_attestations FOR ALL TO app
  USING (tenant_id=app.current_tenant_id())
  WITH CHECK (tenant_id=app.current_tenant_id());

ALTER TABLE runtime_feedback_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE runtime_feedback_events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON runtime_feedback_events FOR ALL TO app
  USING (tenant_id=app.current_tenant_id())
  WITH CHECK (tenant_id=app.current_tenant_id());

CREATE INDEX eval_candidate_attestations_lookup
  ON eval_candidate_attestations(tenant_id,capability,reviewed_at DESC);
CREATE INDEX runtime_feedback_run_idx
  ON runtime_feedback_events(tenant_id,source_run_id,occurred_at DESC);
CREATE INDEX runtime_feedback_candidate_idx
  ON runtime_feedback_events(tenant_id,capability,candidate_version,occurred_at DESC)
  WHERE candidate_version IS NOT NULL;

GRANT SELECT,INSERT ON eval_candidate_attestations,runtime_feedback_events TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON eval_candidate_attestations,runtime_feedback_events FROM app;
REVOKE UPDATE,DELETE,TRUNCATE ON eval_datasets FROM app;
GRANT UPDATE(tombstoned_at,tombstone_reason) ON eval_datasets TO app;
GRANT EXECUTE ON FUNCTION app.prepare_eval_candidate_attestation(),
  app.enforce_eval_dataset_attestation(),app.restrict_eval_dataset_mutation(),
  app.prepare_runtime_feedback_event(),app.restrict_server_eval_run_mutation() TO app;
