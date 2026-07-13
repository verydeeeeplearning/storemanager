-- PLAN_39 M0.5/M2 -- durable trajectory, frozen runtime canary, and server eval evidence.
-- All event/eval payloads are opaque refs.  Raw prompts, model text, PII, credentials,
-- and client-computed scores have no column in this schema.

CREATE FUNCTION reject_append_only_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = '42501';
END
$$;

CREATE TABLE agent_trace_baselines (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  capability text NOT NULL,
  baseline_ref text NOT NULL,
  revision integer NOT NULL CHECK (revision > 0),
  required_events_by_path jsonb NOT NULL
    CHECK (jsonb_typeof(required_events_by_path) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, capability, baseline_ref),
  CHECK (baseline_ref LIKE '%:%' AND baseline_ref !~ '[[:space:]]')
);

CREATE TRIGGER agent_trace_baselines_append_only
  BEFORE UPDATE OR DELETE ON agent_trace_baselines
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

CREATE TABLE agent_trajectory_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  run_id uuid NOT NULL,
  trace_id text NOT NULL,
  session_id text NOT NULL,
  capability text NOT NULL,
  event_seq integer NOT NULL CHECK (event_seq > 0),
  event_name text NOT NULL CHECK (event_name IN (
    'agent.run','agent.step','privacy.policy_decision','redaction.apply','model.turn',
    'output.sanitize','tool.call','approval.gate','driver.call','outbox.dispatch',
    'eval.sample_decision','eval.sample','guardrail.block','trace.persist'
  )),
  span_id text NOT NULL,
  parent_span_id text NULL,
  occurred_at timestamptz NOT NULL,
  graph_version text NOT NULL,
  prompt_version text NOT NULL,
  agent_version text NOT NULL,
  model_name text NULL,
  tool_registry_version text NOT NULL,
  model_policy_version text NOT NULL,
  policy_version text NOT NULL,
  policy_snapshot_hash text NOT NULL,
  redaction_policy_ref text NOT NULL,
  trace_policy_ref text NOT NULL,
  data_class text NOT NULL CHECK (data_class IN ('public','internal','confidential','restricted')),
  retention_class text NOT NULL,
  payload_ref text NULL,
  payload_ref_acl text NULL,
  cost_ref text NULL,
  eval_ref text NULL,
  baseline_ref text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, capability, baseline_ref)
    REFERENCES agent_trace_baselines(tenant_id, capability, baseline_ref),
  UNIQUE (tenant_id, run_id, event_seq),
  UNIQUE (tenant_id, run_id, span_id),
  CHECK (payload_ref IS NULL OR (payload_ref LIKE '%:%' AND payload_ref !~ '[[:space:]]')),
  CHECK (payload_ref_acl IS NULL OR (
    payload_ref_acl LIKE '%:%' AND payload_ref_acl !~ '[[:space:]]'
  )),
  CHECK (cost_ref IS NULL OR (cost_ref LIKE '%:%' AND cost_ref !~ '[[:space:]]')),
  CHECK (eval_ref IS NULL OR (eval_ref LIKE '%:%' AND eval_ref !~ '[[:space:]]')),
  CHECK (baseline_ref LIKE '%:%' AND baseline_ref !~ '[[:space:]]'),
  CHECK (event_name <> 'model.turn' OR cost_ref IS NOT NULL)
);

CREATE FUNCTION enforce_trajectory_sequence() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE expected_seq integer;
BEGIN
  -- The parent row lock serializes concurrent appenders for one run.
  PERFORM 1 FROM graph_runs
    WHERE tenant_id = NEW.tenant_id AND run_id = NEW.run_id
    FOR UPDATE;
  SELECT COALESCE(max(event_seq), 0) + 1 INTO expected_seq
    FROM agent_trajectory_events
    WHERE tenant_id = NEW.tenant_id AND run_id = NEW.run_id;
  IF NEW.event_seq <> expected_seq THEN
    RAISE EXCEPTION 'trajectory event_seq must be %, got %', expected_seq, NEW.event_seq
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER trajectory_sequence
  BEFORE INSERT ON agent_trajectory_events
  FOR EACH ROW EXECUTE FUNCTION enforce_trajectory_sequence();
CREATE TRIGGER trajectory_append_only
  BEFORE UPDATE OR DELETE ON agent_trajectory_events
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

CREATE INDEX agent_trajectory_trace_idx
  ON agent_trajectory_events (tenant_id, trace_id, event_seq);
CREATE INDEX agent_trajectory_eval_idx
  ON agent_trajectory_events (tenant_id, capability, created_at DESC)
  WHERE eval_ref IS NOT NULL;

-- Old rows are backfilled from matching immutable run snapshots when possible.  An
-- unresolved row stays explicitly unavailable instead of silently choosing a model.
ALTER TABLE model_versions ADD COLUMN model_name text NULL;
UPDATE model_versions AS versions
SET model_name = (
  SELECT runs.runtime_identity ->> 'model_name'
  FROM graph_runs AS runs
  WHERE runs.tenant_id = versions.tenant_id
    AND runs.capability = versions.capability
    AND runs.runtime_identity ->> 'graph_version'
      = versions.version_bundle ->> 'graph_version'
    AND runs.runtime_identity ->> 'prompt_version'
      = versions.version_bundle ->> 'prompt_version'
    AND runs.runtime_identity ->> 'agent_version'
      = versions.version_bundle ->> 'agent_version'
    AND runs.runtime_identity ->> 'tool_registry_version'
      = versions.version_bundle ->> 'tool_registry_version'
    AND runs.runtime_identity ->> 'model_policy_version'
      = versions.version_bundle ->> 'model_policy_version'
    AND runs.runtime_identity ->> 'policy_version'
      = versions.version_bundle ->> 'policy_version'
  ORDER BY runs.created_at DESC
  LIMIT 1
)
WHERE model_name IS NULL;
UPDATE model_versions SET model_name = '__version_unavailable__' WHERE model_name IS NULL;
ALTER TABLE model_versions ALTER COLUMN model_name SET NOT NULL;
ALTER TABLE model_versions ADD CONSTRAINT model_versions_model_name_nonempty
  CHECK (btrim(model_name) <> '');

CREATE TABLE runtime_canary_assignments (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  run_id uuid NOT NULL,
  capability text NOT NULL,
  assignment text NOT NULL CHECK (assignment IN ('baseline','candidate')),
  bucket integer NOT NULL CHECK (bucket BETWEEN 0 AND 9999),
  rollout_percent integer NOT NULL CHECK (rollout_percent BETWEEN 0 AND 100),
  salt_version text NOT NULL,
  baseline_variant jsonb NOT NULL CHECK (jsonb_typeof(baseline_variant) = 'object'),
  candidate_variant jsonb NULL CHECK (
    candidate_variant IS NULL OR jsonb_typeof(candidate_variant) = 'object'
  ),
  selected_variant jsonb NOT NULL CHECK (jsonb_typeof(selected_variant) = 'object'),
  selected_variant_hash text NOT NULL,
  assigned_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id) ON DELETE CASCADE,
  UNIQUE (tenant_id, run_id)
);

CREATE TRIGGER runtime_canary_assignment_append_only
  BEFORE UPDATE OR DELETE ON runtime_canary_assignments
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();
CREATE INDEX runtime_canary_capability_idx
  ON runtime_canary_assignments (tenant_id, capability, assignment, assigned_at DESC);

CREATE TABLE runtime_canary_evidence (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  capability text NOT NULL,
  candidate_version text NOT NULL,
  rollout_percent integer NOT NULL CHECK (rollout_percent BETWEEN 0 AND 100),
  window_started_at timestamptz NOT NULL,
  window_ended_at timestamptz NOT NULL CHECK (window_ended_at > window_started_at),
  samples integer NOT NULL CHECK (samples >= 0),
  successes integer NOT NULL CHECK (successes BETWEEN 0 AND samples),
  errors integer NOT NULL CHECK (errors BETWEEN 0 AND samples),
  average_cost_krw bigint NOT NULL CHECK (average_cost_krw >= 0),
  min_samples integer NOT NULL CHECK (min_samples > 0),
  min_success_rate double precision NOT NULL CHECK (min_success_rate BETWEEN 0 AND 1),
  max_error_rate double precision NOT NULL CHECK (max_error_rate BETWEEN 0 AND 1),
  max_average_cost_krw bigint NOT NULL CHECK (max_average_cost_krw >= 0),
  rollout_step_percent integer NOT NULL CHECK (rollout_step_percent BETWEEN 1 AND 100),
  run_set_digest text NOT NULL CHECK (run_set_digest ~ '^[0-9a-f]{64}$'),
  evidence_ref text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, capability, candidate_version)
    REFERENCES model_versions(tenant_id, capability, version),
  UNIQUE (tenant_id, evidence_ref),
  CHECK (evidence_ref LIKE '%:%' AND evidence_ref !~ '[[:space:]]')
);

CREATE TRIGGER runtime_canary_evidence_append_only
  BEFORE UPDATE OR DELETE ON runtime_canary_evidence
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();
CREATE INDEX runtime_canary_evidence_candidate_idx
  ON runtime_canary_evidence (tenant_id, capability, candidate_version, created_at DESC);

CREATE TABLE eval_golden_cases (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  dataset_id uuid NOT NULL,
  case_key text NOT NULL,
  input_ref text NOT NULL,
  expected_output_ref text NOT NULL,
  required_events text[] NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, dataset_id)
    REFERENCES eval_datasets(tenant_id, id) ON DELETE CASCADE,
  UNIQUE (tenant_id, dataset_id, case_key),
  UNIQUE (tenant_id, id),
  CHECK (input_ref LIKE '%:%' AND input_ref !~ '[[:space:]]'),
  CHECK (expected_output_ref LIKE '%:%' AND expected_output_ref !~ '[[:space:]]'),
  CHECK (cardinality(required_events) > 0)
);

ALTER TABLE eval_runs
  ADD COLUMN server_generated boolean NOT NULL DEFAULT false,
  ADD COLUMN trajectory_complete boolean NOT NULL DEFAULT false,
  ADD COLUMN evidence_ref text NULL;
ALTER TABLE eval_runs ADD CONSTRAINT eval_runs_server_evidence_shape CHECK (
  (server_generated = false AND trajectory_complete = false AND evidence_ref IS NULL)
  OR
  (server_generated = true AND evidence_ref LIKE '%:%' AND evidence_ref !~ '[[:space:]]')
);

CREATE TABLE eval_case_results (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  eval_run_id uuid NOT NULL,
  golden_case_id uuid NOT NULL,
  source_run_id uuid NOT NULL,
  passed boolean NOT NULL,
  failure_codes text[] NOT NULL DEFAULT '{}',
  trajectory_digest text NOT NULL,
  grader_version text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, eval_run_id) REFERENCES eval_runs(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, source_run_id) REFERENCES graph_runs(tenant_id, run_id),
  FOREIGN KEY (tenant_id, golden_case_id) REFERENCES eval_golden_cases(tenant_id, id),
  UNIQUE (tenant_id, eval_run_id, golden_case_id)
);

CREATE TABLE eval_run_evidence (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  eval_run_id uuid NOT NULL,
  dataset_id uuid NOT NULL,
  candidate_version text NOT NULL,
  grader_version text NOT NULL,
  case_count integer NOT NULL CHECK (case_count > 0),
  passed_count integer NOT NULL CHECK (passed_count BETWEEN 0 AND case_count),
  trajectory_digest text NOT NULL,
  evidence_ref text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, eval_run_id) REFERENCES eval_runs(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, dataset_id) REFERENCES eval_datasets(tenant_id, id),
  UNIQUE (tenant_id, eval_run_id),
  UNIQUE (tenant_id, evidence_ref),
  CHECK (evidence_ref LIKE '%:%' AND evidence_ref !~ '[[:space:]]'),
  CHECK (trajectory_digest ~ '^[0-9a-f]{64}$'),
  CHECK (btrim(candidate_version) <> '' AND btrim(grader_version) <> '')
);

CREATE TRIGGER eval_golden_cases_append_only
  BEFORE UPDATE OR DELETE ON eval_golden_cases
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();
CREATE TRIGGER eval_case_results_append_only
  BEFORE UPDATE OR DELETE ON eval_case_results
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();
CREATE TRIGGER eval_run_evidence_append_only
  BEFORE UPDATE OR DELETE ON eval_run_evidence
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

CREATE INDEX eval_case_results_source_idx
  ON eval_case_results (tenant_id, source_run_id, created_at DESC);
CREATE INDEX eval_evidence_candidate_idx
  ON eval_run_evidence (tenant_id, candidate_version, created_at DESC);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'agent_trace_baselines','agent_trajectory_events','runtime_canary_assignments',
    'runtime_canary_evidence','eval_golden_cases','eval_case_results','eval_run_evidence'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
    EXECUTE format('GRANT SELECT, INSERT ON %I TO app', t);
  END LOOP;
END
$$;

REVOKE UPDATE, DELETE, TRUNCATE ON
  agent_trace_baselines, agent_trajectory_events, runtime_canary_assignments,
  runtime_canary_evidence, eval_golden_cases, eval_case_results, eval_run_evidence
FROM app;
