-- PLAN_27 Task 6 · agent evolution M0.1 — runtime identity/full policy freeze.
-- Legacy rows remain readable by non-runtime surfaces, but an agentic v1 row must carry the
-- complete pair. There is deliberately no default/backfill: missing versions are not guessed.

ALTER TABLE graph_runs
  ADD COLUMN runtime_identity jsonb NULL,
  ADD COLUMN policy_snapshot jsonb NULL,
  ADD COLUMN snapshot_schema_version int NULL;

ALTER TABLE graph_runs
  ADD CONSTRAINT graph_runs_runtime_snapshot_shape CHECK (
    (
      snapshot_schema_version IS NULL
      AND runtime_identity IS NULL
      AND policy_snapshot IS NULL
    )
    OR
    (
      snapshot_schema_version = 1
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
      AND NULLIF(runtime_identity ->> 'auth_type', '') IS NOT NULL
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
  );
