-- PLAN_39 M5: durable, tenant-scoped jobs for stateless MON-03 Deep Agents.
-- The dossier body and child transcripts never enter Postgres.  Results contain only
-- content-addressed Storage references, digests, bounded usage and provenance refs.

CREATE TABLE deep_agent_jobs (
  job_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  parent_run_id uuid NOT NULL,
  parent_run_version integer NOT NULL CHECK (parent_run_version >= 0),
  enqueued_by_lease_owner text NOT NULL,
  parent_step_id text NOT NULL,
  capability text NOT NULL DEFAULT 'mon03' CHECK (capability = 'mon03'),
  job_kind text NOT NULL CHECK (job_kind = 'mon03_grant_dossier'),
  status text NOT NULL DEFAULT 'queued' CHECK (status IN (
    'queued','running','completed','failed','cancelled','timed_out','budget_exhausted'
  )),
  task_ref text NOT NULL,
  input_ref text NOT NULL,
  input_schema_ref text NOT NULL,
  output_schema_ref text NOT NULL,
  policy_snapshot_hash text NOT NULL,
  graph_version text NOT NULL,
  prompt_version text NOT NULL,
  agent_version text NOT NULL,
  model_name text NOT NULL,
  tool_registry_version text NOT NULL,
  model_policy_version text NOT NULL,
  policy_version text NOT NULL,
  context_projection jsonb NOT NULL CHECK (jsonb_typeof(context_projection) = 'object'),
  model_request jsonb NOT NULL CHECK (jsonb_typeof(model_request) = 'object'),
  specialist_manifest jsonb NOT NULL CHECK (
    jsonb_typeof(specialist_manifest) = 'array'
    AND jsonb_array_length(specialist_manifest) BETWEEN 1 AND 3
  ),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL,
  timeout_seconds integer NOT NULL CHECK (timeout_seconds BETWEEN 30 AND 86400),
  max_attempts integer NOT NULL CHECK (max_attempts BETWEEN 1 AND 10),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND max_attempts),
  deadline_at timestamptz NOT NULL,
  lease_owner text NULL,
  lease_expires_at timestamptz NULL,
  error_code text NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz NULL,
  finished_at timestamptz NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, job_id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, parent_run_id)
    REFERENCES graph_runs(tenant_id, run_id) ON DELETE CASCADE,
  CHECK (btrim(parent_step_id) <> ''),
  CHECK (btrim(enqueued_by_lease_owner) <> ''),
  CHECK (task_ref LIKE '%:%' AND task_ref !~ '[[:space:]]'),
  CHECK (input_ref LIKE '%:%' AND input_ref !~ '[[:space:]]'),
  CHECK (input_schema_ref LIKE '%:%' AND input_schema_ref !~ '[[:space:]]'),
  CHECK (output_schema_ref LIKE '%:%' AND output_schema_ref !~ '[[:space:]]'),
  CHECK (btrim(policy_snapshot_hash) <> ''),
  CHECK (btrim(graph_version) <> '' AND btrim(prompt_version) <> ''),
  CHECK (btrim(agent_version) <> '' AND btrim(model_name) <> ''),
  CHECK (btrim(tool_registry_version) <> '' AND btrim(model_policy_version) <> ''),
  CHECK (btrim(policy_version) <> ''),
  CHECK (length(idempotency_key) BETWEEN 1 AND 240 AND idempotency_key !~ '[[:cntrl:]]'),
  CHECK (deadline_at > created_at),
  CHECK (
    model_request ? 'privacy_decision'
    AND model_request ? 'payload_refs'
    AND NOT model_request ?| ARRAY[
      'identity','raw_payload','context_projection','lease_owner','run_version'
    ]
  ),
  CHECK (context_projection ?& ARRAY[
    'capability','summary_ref','facts','citation_refs','candidate_tools','selected_refs'
  ]),
  CHECK (
    (status = 'queued' AND lease_owner IS NULL AND lease_expires_at IS NULL
      AND started_at IS NULL AND finished_at IS NULL)
    OR
    (status = 'running' AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL
      AND started_at IS NOT NULL AND finished_at IS NULL)
    OR
    (status IN ('completed','failed','cancelled','timed_out','budget_exhausted')
      AND lease_owner IS NULL AND lease_expires_at IS NULL AND finished_at IS NOT NULL)
  )
);

CREATE FUNCTION enforce_deep_agent_parent_freeze() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  parent_capability text;
  parent_version integer;
  parent_lease_owner text;
  parent_lease_expires_at timestamptz;
  parent_status text;
  parent_identity jsonb;
  parent_policy jsonb;
BEGIN
  SELECT capability, run_version, lease_owner, lease_expires_at, status,
         runtime_identity, policy_snapshot
    INTO parent_capability, parent_version, parent_lease_owner,
         parent_lease_expires_at, parent_status, parent_identity, parent_policy
    FROM graph_runs
    WHERE tenant_id = NEW.tenant_id AND run_id = NEW.parent_run_id
    FOR SHARE;
  IF NOT FOUND OR parent_identity IS NULL OR parent_policy IS NULL THEN
    RAISE EXCEPTION 'deep agent parent has no frozen runtime snapshot'
      USING ERRCODE = '23514';
  END IF;
  IF parent_capability <> 'mon03'
    OR parent_version IS DISTINCT FROM NEW.parent_run_version
    OR parent_lease_owner IS DISTINCT FROM NEW.enqueued_by_lease_owner
    OR parent_lease_expires_at IS NULL
    OR parent_lease_expires_at <= now()
    OR parent_status NOT IN ('created','context_loading','planning','running','resuming')
    OR parent_identity ->> 'tenant_id' IS DISTINCT FROM NEW.tenant_id::text
    OR parent_identity ->> 'run_id' IS DISTINCT FROM NEW.parent_run_id::text
    OR parent_identity ->> 'graph_version' IS DISTINCT FROM NEW.graph_version
    OR parent_identity ->> 'prompt_version' IS DISTINCT FROM NEW.prompt_version
    OR parent_identity ->> 'agent_version' IS DISTINCT FROM NEW.agent_version
    OR parent_identity ->> 'model_name' IS DISTINCT FROM NEW.model_name
    OR parent_identity ->> 'tool_registry_version' IS DISTINCT FROM NEW.tool_registry_version
    OR parent_identity ->> 'model_policy_version' IS DISTINCT FROM NEW.model_policy_version
    OR parent_identity ->> 'policy_version' IS DISTINCT FROM NEW.policy_version
    OR parent_policy ->> 'tenant_id' IS DISTINCT FROM NEW.tenant_id::text
    OR parent_policy ->> 'snapshot_hash' IS DISTINCT FROM NEW.policy_snapshot_hash
    OR parent_policy ->> 'tool_registry_version' IS DISTINCT FROM NEW.tool_registry_version
    OR parent_policy ->> 'model_policy_version' IS DISTINCT FROM NEW.model_policy_version
    OR parent_policy ->> 'policy_version' IS DISTINCT FROM NEW.policy_version
    OR NOT (parent_policy -> 'allowed_models') ? NEW.model_name THEN
    RAISE EXCEPTION 'deep agent job changed frozen parent authority'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER deep_agent_parent_freeze
  BEFORE INSERT ON deep_agent_jobs
  FOR EACH ROW EXECUTE FUNCTION enforce_deep_agent_parent_freeze();

CREATE FUNCTION enforce_deep_agent_job_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.job_id <> OLD.job_id
    OR NEW.tenant_id <> OLD.tenant_id
    OR NEW.parent_run_id <> OLD.parent_run_id
    OR NEW.parent_run_version <> OLD.parent_run_version
    OR NEW.enqueued_by_lease_owner <> OLD.enqueued_by_lease_owner
    OR NEW.parent_step_id <> OLD.parent_step_id
    OR NEW.capability <> OLD.capability
    OR NEW.job_kind <> OLD.job_kind
    OR NEW.task_ref <> OLD.task_ref
    OR NEW.input_ref <> OLD.input_ref
    OR NEW.input_schema_ref <> OLD.input_schema_ref
    OR NEW.output_schema_ref <> OLD.output_schema_ref
    OR NEW.policy_snapshot_hash <> OLD.policy_snapshot_hash
    OR NEW.graph_version <> OLD.graph_version
    OR NEW.prompt_version <> OLD.prompt_version
    OR NEW.agent_version <> OLD.agent_version
    OR NEW.model_name <> OLD.model_name
    OR NEW.tool_registry_version <> OLD.tool_registry_version
    OR NEW.model_policy_version <> OLD.model_policy_version
    OR NEW.policy_version <> OLD.policy_version
    OR NEW.context_projection <> OLD.context_projection
    OR NEW.model_request <> OLD.model_request
    OR NEW.specialist_manifest <> OLD.specialist_manifest
    OR NEW.payload_hash <> OLD.payload_hash
    OR NEW.idempotency_key <> OLD.idempotency_key
    OR NEW.timeout_seconds <> OLD.timeout_seconds
    OR NEW.max_attempts <> OLD.max_attempts
    OR NEW.deadline_at <> OLD.deadline_at
    OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'deep agent immutable authority changed' USING ERRCODE = '42501';
  END IF;
  IF OLD.status IN ('completed','failed','cancelled','timed_out','budget_exhausted') THEN
    RAISE EXCEPTION 'deep agent terminal job is immutable' USING ERRCODE = '42501';
  END IF;
  IF (OLD.status = 'queued' AND NEW.status NOT IN (
        'running','failed','cancelled','timed_out'
      ))
    OR (OLD.status = 'running' AND NEW.status NOT IN (
        'running','completed','failed','cancelled','timed_out','budget_exhausted'
      )) THEN
    RAISE EXCEPTION 'invalid deep agent job transition % -> %', OLD.status, NEW.status
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER deep_agent_job_transition
  BEFORE UPDATE ON deep_agent_jobs
  FOR EACH ROW EXECUTE FUNCTION enforce_deep_agent_job_transition();

CREATE FUNCTION reject_deep_agent_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = '42501';
END
$$;

CREATE TRIGGER deep_agent_jobs_no_delete
  BEFORE DELETE ON deep_agent_jobs
  FOR EACH ROW EXECUTE FUNCTION reject_deep_agent_delete();

CREATE TABLE deep_agent_results (
  result_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  job_id uuid NOT NULL,
  result_ref text NOT NULL,
  output_schema_ref text NOT NULL,
  output_digest text NOT NULL CHECK (output_digest ~ '^[0-9a-f]{64}$'),
  artifact_refs jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(artifact_refs) = 'array'),
  provenance_refs jsonb NOT NULL CHECK (
    jsonb_typeof(provenance_refs) = 'array' AND jsonb_array_length(provenance_refs) > 0
  ),
  usage jsonb NOT NULL CHECK (jsonb_typeof(usage) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, job_id)
    REFERENCES deep_agent_jobs(tenant_id, job_id) ON DELETE CASCADE,
  UNIQUE (tenant_id, job_id),
  UNIQUE (tenant_id, result_ref),
  CHECK (result_ref LIKE 'storage:%' AND result_ref !~ '[[:space:]]'),
  CHECK (output_schema_ref LIKE '%:%' AND output_schema_ref !~ '[[:space:]]')
);

CREATE FUNCTION enforce_deep_agent_result_insert() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE job_status text;
BEGIN
  SELECT status INTO job_status FROM deep_agent_jobs
    WHERE tenant_id = NEW.tenant_id AND job_id = NEW.job_id
    FOR SHARE;
  IF job_status IS DISTINCT FROM 'running' THEN
    RAISE EXCEPTION 'deep agent result requires a running job' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER deep_agent_result_insert_guard
  BEFORE INSERT ON deep_agent_results
  FOR EACH ROW EXECUTE FUNCTION enforce_deep_agent_result_insert();
CREATE TRIGGER deep_agent_results_append_only
  BEFORE UPDATE OR DELETE ON deep_agent_results
  FOR EACH ROW EXECUTE FUNCTION reject_deep_agent_delete();

CREATE TABLE deep_agent_job_events (
  event_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  job_id uuid NOT NULL,
  event_seq integer NOT NULL CHECK (event_seq > 0),
  event_name text NOT NULL CHECK (event_name IN (
    'queued','claimed','reclaimed','heartbeat','completed','failed','cancelled',
    'timed_out','budget_exhausted'
  )),
  event_ref text NOT NULL,
  details jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, job_id)
    REFERENCES deep_agent_jobs(tenant_id, job_id) ON DELETE CASCADE,
  UNIQUE (tenant_id, job_id, event_seq),
  UNIQUE (tenant_id, event_ref),
  CHECK (event_ref LIKE 'audit:deep-agent:%' AND event_ref !~ '[[:space:]]')
);

CREATE FUNCTION enforce_deep_agent_event_sequence() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE expected_seq integer;
BEGIN
  PERFORM 1 FROM deep_agent_jobs
    WHERE tenant_id = NEW.tenant_id AND job_id = NEW.job_id
    FOR UPDATE;
  SELECT COALESCE(max(event_seq), 0) + 1 INTO expected_seq
    FROM deep_agent_job_events
    WHERE tenant_id = NEW.tenant_id AND job_id = NEW.job_id;
  IF NEW.event_seq <> expected_seq THEN
    RAISE EXCEPTION 'deep agent event_seq must be %, got %', expected_seq, NEW.event_seq
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER deep_agent_event_sequence
  BEFORE INSERT ON deep_agent_job_events
  FOR EACH ROW EXECUTE FUNCTION enforce_deep_agent_event_sequence();
CREATE TRIGGER deep_agent_job_events_append_only
  BEFORE UPDATE OR DELETE ON deep_agent_job_events
  FOR EACH ROW EXECUTE FUNCTION reject_deep_agent_delete();

CREATE INDEX deep_agent_jobs_claim_idx
  ON deep_agent_jobs (tenant_id, status, deadline_at, created_at)
  WHERE status IN ('queued','running');
CREATE INDEX deep_agent_jobs_parent_idx
  ON deep_agent_jobs (tenant_id, parent_run_id, created_at DESC);
CREATE INDEX deep_agent_job_events_job_idx
  ON deep_agent_job_events (tenant_id, job_id, event_seq);

-- Join every parent-budget reservation back to the child job without putting child
-- transcripts or model output in the budget ledger.
ALTER TABLE model_budget_reservations
  ADD COLUMN deep_agent_job_id uuid NULL,
  ADD CONSTRAINT model_budget_deep_agent_job_fk
    FOREIGN KEY (tenant_id, deep_agent_job_id)
    REFERENCES deep_agent_jobs(tenant_id, job_id);
CREATE INDEX model_budget_deep_agent_job_idx
  ON model_budget_reservations (tenant_id, deep_agent_job_id)
  WHERE deep_agent_job_id IS NOT NULL;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'deep_agent_jobs','deep_agent_results','deep_agent_job_events'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
  END LOOP;
END
$$;

GRANT SELECT, INSERT ON deep_agent_jobs TO app;
GRANT UPDATE (
  status, attempts, lease_owner, lease_expires_at, error_code,
  started_at, finished_at, updated_at
) ON deep_agent_jobs TO app;
GRANT SELECT, INSERT ON deep_agent_results, deep_agent_job_events TO app;
GRANT INSERT (deep_agent_job_id) ON model_budget_reservations TO app;
REVOKE DELETE, TRUNCATE ON
  deep_agent_jobs, deep_agent_results, deep_agent_job_events FROM app;
REVOKE UPDATE ON deep_agent_results, deep_agent_job_events FROM app;
