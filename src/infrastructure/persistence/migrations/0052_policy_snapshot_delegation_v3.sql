-- PLAN_40 delegation freeze is schema v3. Schema v2 is already occupied by
-- PLAN_39 executable_digest, so changing its meaning would make parked runs
-- replay under authority they never froze.
--
-- Existing v1/v2 JSON is deliberately not backfilled: fabricating delegation
-- fields would enlarge or misstate authority. Those rows may only terminalize
-- version_unavailable after this migration.

ALTER TABLE graph_runs
  DROP CONSTRAINT graph_runs_runtime_snapshot_shape;
ALTER TABLE graph_runs
  ADD CONSTRAINT graph_runs_runtime_snapshot_shape CHECK (
    (
      snapshot_schema_version IS NULL
      AND runtime_identity IS NULL
      AND policy_snapshot IS NULL
    )
    OR
    (
      snapshot_schema_version IN (1, 2, 3)
      AND runtime_identity IS NOT NULL
      AND policy_snapshot IS NOT NULL
      AND jsonb_typeof(runtime_identity) = 'object'
      AND jsonb_typeof(policy_snapshot) = 'object'
      AND runtime_identity ?& ARRAY[
        'tenant_id', 'store_id', 'actor_id', 'actor_role', 'session_id', 'thread_id',
        'run_id', 'trace_id', 'event_id', 'idempotency_key', 'graph_version',
        'prompt_version', 'agent_version', 'model_name', 'tool_registry_version',
        'model_policy_version', 'policy_version', 'okf_commit_sha', 'ruleset_version',
        'auth_type'
      ]
      AND policy_snapshot ?& ARRAY[
        'tenant_id', 'snapshot_hash', 'policy_version', 'tool_registry_version',
        'model_policy_version', 'tool_policy_version', 'budget_policy_version',
        'approval_policy_version', 'data_classification_policy_ref',
        'redaction_policy_ref', 'trace_policy_ref', 'allowed_tools', 'allowed_models',
        'approval_thresholds', 'autonomy_limits', 'budget_caps',
        'trace_retention_policy', 'provider_allowlist'
      ]
      AND runtime_identity ->> 'tenant_id' IS NOT DISTINCT FROM tenant_id::text
      AND runtime_identity ->> 'run_id' IS NOT DISTINCT FROM run_id::text
      AND runtime_identity ->> 'store_id' IS NOT DISTINCT FROM store_id::text
      AND policy_snapshot ->> 'tenant_id' IS NOT DISTINCT FROM tenant_id::text
      AND NULLIF(runtime_identity ->> 'actor_id', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'actor_role', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'session_id', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'thread_id', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'trace_id', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'event_id', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'idempotency_key', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'graph_version', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'prompt_version', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'agent_version', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'model_name', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'tool_registry_version', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'model_policy_version', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'policy_version', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'okf_commit_sha', '') IS NOT NULL
      AND NULLIF(runtime_identity ->> 'ruleset_version', '') IS NOT NULL
      AND runtime_identity ->> 'auth_type' IN ('on_behalf_of', 'platform_service_account')
      AND NULLIF(policy_snapshot ->> 'snapshot_hash', '') IS NOT NULL
      AND NULLIF(policy_snapshot ->> 'policy_version', '') IS NOT NULL
      AND NULLIF(policy_snapshot ->> 'tool_registry_version', '') IS NOT NULL
      AND NULLIF(policy_snapshot ->> 'model_policy_version', '') IS NOT NULL
      AND NULLIF(policy_snapshot ->> 'tool_policy_version', '') IS NOT NULL
      AND NULLIF(policy_snapshot ->> 'budget_policy_version', '') IS NOT NULL
      AND NULLIF(policy_snapshot ->> 'approval_policy_version', '') IS NOT NULL
      AND NULLIF(policy_snapshot ->> 'data_classification_policy_ref', '') IS NOT NULL
      AND NULLIF(policy_snapshot ->> 'redaction_policy_ref', '') IS NOT NULL
      AND NULLIF(policy_snapshot ->> 'trace_policy_ref', '') IS NOT NULL
      AND runtime_identity ->> 'policy_version'
        IS NOT DISTINCT FROM policy_snapshot ->> 'policy_version'
      AND runtime_identity ->> 'tool_registry_version'
        IS NOT DISTINCT FROM policy_snapshot ->> 'tool_registry_version'
      AND runtime_identity ->> 'model_policy_version'
        IS NOT DISTINCT FROM policy_snapshot ->> 'model_policy_version'
      AND jsonb_typeof(policy_snapshot -> 'allowed_models') = 'array'
      AND (policy_snapshot -> 'allowed_models') ? (runtime_identity ->> 'model_name')
      AND jsonb_typeof(policy_snapshot -> 'provider_allowlist') = 'array'
      AND jsonb_typeof(policy_snapshot -> 'allowed_tools') = 'object'
      AND jsonb_typeof(policy_snapshot -> 'approval_thresholds') = 'object'
      AND jsonb_typeof(policy_snapshot -> 'autonomy_limits') = 'object'
      AND jsonb_typeof(policy_snapshot -> 'budget_caps') = 'object'
      AND jsonb_typeof(policy_snapshot -> 'trace_retention_policy') = 'object'
    )
  ) NOT VALID;

ALTER TABLE graph_runs
  ADD CONSTRAINT graph_runs_runtime_delegation_v3 CHECK (
    snapshot_schema_version IS DISTINCT FROM 3
    OR (
      runtime_identity ->> 'executable_digest' ~ '^sha256:[0-9a-f]{64}$'
      AND policy_snapshot ?& ARRAY[
        'delegation_policy_ref', 'delegation_policy_version',
        'delegation_policy_hash', 'compiled_authorization_digest', 'revocation_epoch'
      ]
      AND NULLIF(policy_snapshot ->> 'delegation_policy_ref', '') IS NOT NULL
      AND jsonb_typeof(policy_snapshot -> 'delegation_policy_version') = 'number'
      AND (policy_snapshot ->> 'delegation_policy_version') ~ '^[1-9][0-9]*$'
      AND policy_snapshot ->> 'delegation_policy_hash' ~ '^[0-9a-f]{64}$'
      AND policy_snapshot ->> 'compiled_authorization_digest'
        ~ '^sha256:[0-9a-f]{64}$'
      AND jsonb_typeof(policy_snapshot -> 'revocation_epoch') = 'number'
      AND (policy_snapshot ->> 'revocation_epoch') ~ '^(0|[1-9][0-9]*)$'
    )
  ) NOT VALID;

CREATE OR REPLACE FUNCTION enforce_graph_run_executable_digest() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND OLD.snapshot_schema_version IN (1, 2) THEN
    IF NEW.snapshot_schema_version IS NOT DISTINCT FROM OLD.snapshot_schema_version
      AND NEW.runtime_identity IS NOT DISTINCT FROM OLD.runtime_identity
      AND NEW.policy_snapshot IS NOT DISTINCT FROM OLD.policy_snapshot
      AND NEW.status = 'failed'
      AND NEW.termination_reason = 'version_unavailable' THEN
      RETURN NEW;
    END IF;
    RAISE EXCEPTION 'legacy graph runtime may only terminalize version_unavailable'
      USING ERRCODE = '23514';
  END IF;
  IF NEW.snapshot_schema_version IS NULL
    AND NEW.runtime_identity IS NULL
    AND NEW.policy_snapshot IS NULL THEN
    RETURN NEW;
  END IF;
  IF NEW.snapshot_schema_version IS DISTINCT FROM 3
    OR jsonb_typeof(NEW.runtime_identity) IS DISTINCT FROM 'object'
    OR NEW.runtime_identity ->> 'executable_digest' !~ '^sha256:[0-9a-f]{64}$'
    OR jsonb_typeof(NEW.policy_snapshot) IS DISTINCT FROM 'object'
    OR NOT NEW.policy_snapshot ?& ARRAY[
      'delegation_policy_ref', 'delegation_policy_version',
      'delegation_policy_hash', 'compiled_authorization_digest', 'revocation_epoch'
    ] THEN
    RAISE EXCEPTION 'new graph runtime snapshots require schema v3 delegation binding'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION enforce_graph_run_executable_digest() FROM PUBLIC;
DROP TRIGGER IF EXISTS graph_runs_executable_digest_guard ON graph_runs;
CREATE TRIGGER graph_runs_executable_digest_guard
  BEFORE INSERT OR UPDATE ON graph_runs
  FOR EACH ROW EXECUTE FUNCTION enforce_graph_run_executable_digest();
