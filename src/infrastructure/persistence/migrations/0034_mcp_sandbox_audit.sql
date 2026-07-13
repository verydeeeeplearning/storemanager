-- PLAN_39 M6: tenant-RLS lifecycle evidence for remote ephemeral sandboxes.
-- Raw output, source bytes, workspace paths, and credentials have no column.

CREATE TABLE sandbox_executions (
  execution_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  run_id uuid NOT NULL,
  request_id text NOT NULL,
  policy_snapshot_hash text NOT NULL,
  tool_registry_version text NOT NULL,
  image_ref text NOT NULL,
  authorization_digest text NOT NULL,
  network_allowlist jsonb NOT NULL DEFAULT '[]'::jsonb,
  credential_ref_hashes jsonb NOT NULL DEFAULT '[]'::jsonb,
  limits jsonb NOT NULL,
  status text NOT NULL DEFAULT 'running'
    CHECK (status IN ('running','succeeded','failed','timed_out')),
  workspace_digest text NULL,
  output_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
  error_code text NULL,
  teardown_attempted boolean NOT NULL DEFAULT false,
  teardown_succeeded boolean NOT NULL DEFAULT false,
  remote_teardown_ref text NULL,
  evidence_ref text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz NULL,
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id) ON DELETE CASCADE,
  UNIQUE (tenant_id, run_id, request_id),
  UNIQUE (tenant_id, evidence_ref),
  CHECK (btrim(request_id) <> ''),
  CHECK (policy_snapshot_hash LIKE 'sha256:%'),
  CHECK (image_ref ~ '@sha256:[0-9a-f]{64}$'),
  CHECK (authorization_digest ~ '^sha256:[0-9a-f]{64}$'),
  CHECK (jsonb_typeof(network_allowlist) = 'array'),
  CHECK (jsonb_typeof(credential_ref_hashes) = 'array'),
  CHECK (jsonb_typeof(limits) = 'object'),
  CHECK (jsonb_typeof(output_refs) = 'array'),
  CHECK (evidence_ref LIKE 'audit:sandbox:%'),
  CHECK (
    (status = 'running' AND completed_at IS NULL)
    OR (status <> 'running' AND completed_at IS NOT NULL)
  ),
  CHECK (teardown_succeeded = false OR teardown_attempted = true)
);

CREATE FUNCTION enforce_sandbox_execution_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'running' THEN
    RAISE EXCEPTION 'sandbox terminal evidence is immutable' USING ERRCODE = '42501';
  END IF;
  IF NEW.execution_id <> OLD.execution_id
    OR NEW.tenant_id <> OLD.tenant_id
    OR NEW.run_id <> OLD.run_id
    OR NEW.request_id <> OLD.request_id
    OR NEW.policy_snapshot_hash <> OLD.policy_snapshot_hash
    OR NEW.tool_registry_version <> OLD.tool_registry_version
    OR NEW.image_ref <> OLD.image_ref
    OR NEW.authorization_digest <> OLD.authorization_digest
    OR NEW.network_allowlist <> OLD.network_allowlist
    OR NEW.credential_ref_hashes <> OLD.credential_ref_hashes
    OR NEW.limits <> OLD.limits
    OR NEW.evidence_ref <> OLD.evidence_ref
    OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'sandbox immutable authority fields changed' USING ERRCODE = '42501';
  END IF;
  IF NEW.status = 'running' THEN
    RAISE EXCEPTION 'sandbox execution may only transition to terminal' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER sandbox_execution_transition
  BEFORE UPDATE ON sandbox_executions
  FOR EACH ROW EXECUTE FUNCTION enforce_sandbox_execution_transition();

CREATE FUNCTION reject_sandbox_execution_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'sandbox evidence is append-only' USING ERRCODE = '42501';
END
$$;

CREATE TRIGGER sandbox_execution_no_delete
  BEFORE DELETE ON sandbox_executions
  FOR EACH ROW EXECUTE FUNCTION reject_sandbox_execution_delete();

CREATE INDEX sandbox_executions_run_idx
  ON sandbox_executions (tenant_id, run_id, created_at DESC);
CREATE INDEX sandbox_executions_teardown_idx
  ON sandbox_executions (tenant_id, status, teardown_succeeded, created_at DESC);

ALTER TABLE sandbox_executions ENABLE ROW LEVEL SECURITY;
ALTER TABLE sandbox_executions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON sandbox_executions FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
GRANT SELECT, INSERT, UPDATE ON sandbox_executions TO app;
