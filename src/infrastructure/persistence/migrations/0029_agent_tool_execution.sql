-- PLAN_39 M1: authoritative store facts and replay-safe MON-03 draft metadata.

ALTER TABLE stores
  ADD COLUMN IF NOT EXISTS annual_revenue_krw bigint,
  ADD COLUMN IF NOT EXISTS employee_count int,
  ADD CONSTRAINT stores_annual_revenue_nonnegative
    CHECK (annual_revenue_krw IS NULL OR annual_revenue_krw >= 0),
  ADD CONSTRAINT stores_employee_count_nonnegative
    CHECK (employee_count IS NULL OR employee_count >= 0);

ALTER TABLE grant_applications
  ADD COLUMN IF NOT EXISTS idempotency_key text,
  ADD COLUMN IF NOT EXISTS tool_call_id text,
  ADD COLUMN IF NOT EXISTS input_hash text,
  ADD COLUMN IF NOT EXISTS preview_hash text,
  ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now(),
  ADD CONSTRAINT grant_applications_input_hash_shape
    CHECK (input_hash IS NULL OR input_hash ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT grant_applications_preview_hash_shape
    CHECK (preview_hash IS NULL OR preview_hash ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT grant_applications_agent_status_reversible
    CHECK (idempotency_key IS NULL OR status IN ('draft', 'expired'));

CREATE UNIQUE INDEX grant_applications_tenant_idempotency_key_unique
  ON grant_applications (tenant_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE OR REPLACE FUNCTION guard_agent_grant_draft_immutability()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF OLD.idempotency_key IS NOT NULL AND (
    NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key OR
    NEW.tool_call_id IS DISTINCT FROM OLD.tool_call_id OR
    NEW.input_hash IS DISTINCT FROM OLD.input_hash OR
    NEW.preview_hash IS DISTINCT FROM OLD.preview_hash OR
    NEW.draft IS DISTINCT FROM OLD.draft
  ) THEN
    RAISE EXCEPTION 'agent grant draft payload is immutable';
  END IF;
  RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS grant_applications_agent_draft_immutable ON grant_applications;
CREATE TRIGGER grant_applications_agent_draft_immutable
BEFORE UPDATE ON grant_applications
FOR EACH ROW EXECUTE FUNCTION guard_agent_grant_draft_immutability();

-- Cross-process carrier for the exact ToolCallEnvelope + signed ToolDecision.
-- LangGraph checkpoints keep only authorization_ref; arguments remain under State Plane RLS.
CREATE TABLE agent_tool_authorizations (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  authorization_ref text NOT NULL,
  run_id uuid NOT NULL,
  tool_call_id text NOT NULL,
  capability text NOT NULL,
  policy_snapshot_hash text NOT NULL,
  graph_version text NOT NULL,
  prompt_version text NOT NULL,
  agent_version text NOT NULL,
  model_name text NOT NULL,
  tool_registry_version text NOT NULL,
  model_policy_version text NOT NULL,
  policy_version text NOT NULL,
  call_payload jsonb NOT NULL CHECK (jsonb_typeof(call_payload) = 'object'),
  decision_payload jsonb NOT NULL CHECK (jsonb_typeof(decision_payload) = 'object'),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, authorization_ref),
  UNIQUE (tenant_id, tool_call_id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id)
);

ALTER TABLE agent_tool_authorizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_tool_authorizations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_tool_authorizations
  FOR ALL
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

CREATE FUNCTION reject_agent_tool_authorization_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'agent tool authorizations are immutable';
END
$$;

CREATE TRIGGER agent_tool_authorizations_immutable
  BEFORE UPDATE OR DELETE ON agent_tool_authorizations
  FOR EACH ROW EXECUTE FUNCTION reject_agent_tool_authorization_mutation();

GRANT SELECT ON agent_tool_authorizations TO app;
GRANT INSERT (
  tenant_id, authorization_ref, run_id, tool_call_id, capability,
  policy_snapshot_hash, graph_version, prompt_version, agent_version,
  model_name, tool_registry_version, model_policy_version, policy_version,
  call_payload, decision_payload, payload_hash
) ON agent_tool_authorizations TO app;
