-- Expand phase for executable-bound durable runtime state.
--
-- This migration runs while the previous schema-v1 revision may still serve
-- traffic.  It therefore accepts both v1 and v2 writers.  The new image writes
-- schema v2 plus executable_digest.  Enforcement is activated only after the
-- old revision is drained by scripts/db/contract_runtime_executable_digest.py.

-- 0025 admitted only schema v1.  Replace its shape check atomically so v1 remains
-- valid while schema v2 adds executable binding.  NOT VALID avoids a legacy scan
-- but PostgreSQL still enforces the check for every new or changed row.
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
      snapshot_schema_version IN (1, 2)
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
  ) NOT VALID;

-- New schema-v2 rows are bound immediately.  Schema-v1 rows remain writable
-- during the expand window so the old revision is not taken down by migration.
ALTER TABLE graph_runs
  ADD CONSTRAINT graph_runs_runtime_executable_digest_v2 CHECK (
    snapshot_schema_version IS DISTINCT FROM 2
    OR (
      runtime_identity ? 'executable_digest'
      AND runtime_identity ->> 'executable_digest' ~ '^sha256:[0-9a-f]{64}$'
    )
  ) NOT VALID;

-- Old Deep Agent workers omit this column; new workers populate it.  The
-- post-drain contract step makes it mandatory for fresh jobs.
ALTER TABLE deep_agent_jobs
  ADD COLUMN executable_digest text NULL;
