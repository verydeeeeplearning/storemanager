-- PLAN_39 M2: durable execution requests for server-owned golden evaluations.
-- Callers select an already-curated dataset and candidate only.  Cases, grader,
-- metrics, trajectories, and promotion evidence are never accepted from the API.

-- Shadow evaluation runs are first-class graph runs, but the live `/tick` queue
-- and runtime-canary monitor must never consume them.  The mode is immutable and
-- defaults existing/ordinary runs to `live` during this additive migration.
ALTER TABLE graph_runs
  ADD COLUMN execution_mode text NOT NULL DEFAULT 'live'
    CHECK (execution_mode IN ('live','shadow'));

CREATE FUNCTION enforce_graph_run_execution_mode_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.execution_mode <> OLD.execution_mode THEN
    RAISE EXCEPTION 'graph run execution mode is immutable' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER graph_run_execution_mode_immutable
  BEFORE UPDATE OF execution_mode ON graph_runs
  FOR EACH ROW EXECUTE FUNCTION enforce_graph_run_execution_mode_immutable();

-- A curated ref is executable only when it is frozen to one tenant-owned store.
-- Keeping scope in a separate append-only table lets already-deployed, unscoped
-- legacy cases fail closed instead of guessing a store during migration.
CREATE TABLE eval_golden_case_scopes (
  tenant_id uuid NOT NULL REFERENCES tenants,
  golden_case_id uuid NOT NULL,
  store_id uuid NOT NULL,
  input_ref_acl text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, golden_case_id),
  FOREIGN KEY (tenant_id, golden_case_id)
    REFERENCES eval_golden_cases(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, store_id)
    REFERENCES stores(tenant_id, id),
  CHECK (input_ref_acl = 'store:' || store_id::text || ':read')
);

CREATE TRIGGER eval_golden_case_scopes_append_only
  BEFORE UPDATE OR DELETE ON eval_golden_case_scopes
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

ALTER TABLE eval_golden_case_scopes ENABLE ROW LEVEL SECURITY;
ALTER TABLE eval_golden_case_scopes FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON eval_golden_case_scopes FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
GRANT SELECT, INSERT ON eval_golden_case_scopes TO app;
REVOKE UPDATE, DELETE, TRUNCATE ON eval_golden_case_scopes FROM app;

CREATE TABLE golden_eval_jobs (
  job_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  dataset_id uuid NOT NULL,
  capability text NOT NULL,
  candidate_version text NOT NULL,
  evaluator_version text NOT NULL,
  idempotency_key text NOT NULL,
  request_digest text NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
  requested_by text NOT NULL,
  status text NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','running','completed','failed','timed_out')),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND max_attempts),
  max_attempts integer NOT NULL CHECK (max_attempts BETWEEN 1 AND 5),
  deadline_at timestamptz NOT NULL,
  lease_owner text NULL,
  lease_expires_at timestamptz NULL,
  eval_run_id uuid NULL,
  error_code text NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz NULL,
  finished_at timestamptz NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, dataset_id)
    REFERENCES eval_datasets(tenant_id, id),
  FOREIGN KEY (tenant_id, capability, candidate_version)
    REFERENCES model_versions(tenant_id, capability, version),
  FOREIGN KEY (tenant_id, eval_run_id)
    REFERENCES eval_runs(tenant_id, id),
  UNIQUE (tenant_id, job_id),
  UNIQUE (tenant_id, idempotency_key),
  CHECK (length(idempotency_key) BETWEEN 1 AND 240 AND idempotency_key !~ '[[:cntrl:]]'),
  CHECK (length(evaluator_version) BETWEEN 1 AND 200),
  CHECK (btrim(requested_by) <> ''),
  CHECK (deadline_at > created_at),
  CHECK (
    (status = 'queued' AND attempts = 0 AND lease_owner IS NULL
      AND lease_expires_at IS NULL AND started_at IS NULL AND finished_at IS NULL
      AND eval_run_id IS NULL AND error_code IS NULL)
    OR
    (status = 'running' AND attempts > 0 AND lease_owner IS NOT NULL
      AND lease_expires_at IS NOT NULL AND started_at IS NOT NULL
      AND finished_at IS NULL AND eval_run_id IS NULL)
    OR
    (status = 'completed' AND lease_owner IS NULL AND lease_expires_at IS NULL
      AND finished_at IS NOT NULL AND eval_run_id IS NOT NULL AND error_code IS NULL)
    OR
    (status IN ('failed','timed_out') AND lease_owner IS NULL
      AND lease_expires_at IS NULL AND finished_at IS NOT NULL
      AND eval_run_id IS NULL AND error_code IS NOT NULL)
  )
);

CREATE FUNCTION enforce_golden_eval_job_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.job_id <> OLD.job_id
    OR NEW.tenant_id <> OLD.tenant_id
    OR NEW.dataset_id <> OLD.dataset_id
    OR NEW.capability <> OLD.capability
    OR NEW.candidate_version <> OLD.candidate_version
    OR NEW.evaluator_version <> OLD.evaluator_version
    OR NEW.idempotency_key <> OLD.idempotency_key
    OR NEW.request_digest <> OLD.request_digest
    OR NEW.requested_by <> OLD.requested_by
    OR NEW.max_attempts <> OLD.max_attempts
    OR NEW.deadline_at <> OLD.deadline_at
    OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'golden eval immutable request changed' USING ERRCODE = '42501';
  END IF;
  IF OLD.status IN ('completed','failed','timed_out') THEN
    RAISE EXCEPTION 'golden eval terminal job is immutable' USING ERRCODE = '42501';
  END IF;
  IF (OLD.status = 'queued' AND NEW.status NOT IN ('running','failed','timed_out'))
    OR (OLD.status = 'running' AND NEW.status NOT IN (
      'running','completed','failed','timed_out'
    )) THEN
    RAISE EXCEPTION 'invalid golden eval transition % -> %', OLD.status, NEW.status
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER golden_eval_job_transition
  BEFORE UPDATE ON golden_eval_jobs
  FOR EACH ROW EXECUTE FUNCTION enforce_golden_eval_job_transition();

CREATE FUNCTION enforce_golden_eval_completion() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'completed' AND OLD.status <> 'completed' THEN
    PERFORM 1 FROM eval_runs AS r
      JOIN eval_run_evidence AS e
        ON e.tenant_id=r.tenant_id AND e.eval_run_id=r.id
      WHERE r.tenant_id=NEW.tenant_id AND r.id=NEW.eval_run_id
        AND r.dataset_id=NEW.dataset_id
        AND r.candidate_version=NEW.candidate_version
        AND r.evaluator_version=NEW.evaluator_version
        AND r.server_generated=true AND r.trajectory_complete=true
        AND r.evidence_ref=e.evidence_ref
        AND e.dataset_id=NEW.dataset_id
        AND e.candidate_version=NEW.candidate_version
        AND e.grader_version=NEW.evaluator_version
        AND r.total=e.case_count AND r.passed=e.passed_count;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'golden eval completion requires matching server evidence'
        USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER golden_eval_completion_guard
  BEFORE UPDATE ON golden_eval_jobs
  FOR EACH ROW EXECUTE FUNCTION enforce_golden_eval_completion();
CREATE TRIGGER golden_eval_jobs_no_delete
  BEFORE DELETE ON golden_eval_jobs
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

CREATE INDEX golden_eval_jobs_claim_idx
  ON golden_eval_jobs (tenant_id, status, deadline_at, created_at, job_id)
  WHERE status IN ('queued','running');

ALTER TABLE golden_eval_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE golden_eval_jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON golden_eval_jobs FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT, INSERT ON golden_eval_jobs TO app;
GRANT UPDATE (
  status, attempts, lease_owner, lease_expires_at, eval_run_id, error_code,
  started_at, finished_at, updated_at
) ON golden_eval_jobs TO app;
REVOKE DELETE, TRUNCATE ON golden_eval_jobs FROM app;
