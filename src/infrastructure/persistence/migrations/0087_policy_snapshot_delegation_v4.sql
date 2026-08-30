-- PLAN_54 C3 Phase 2: the frozen policy now carries the *compiled* delegation decision.
--
-- v3 froze the delegation policy's identity (ref/version/hash/digest/epoch) but not its
-- content. The execution gateway therefore never saw the owner's "절대 금지" list -- the
-- provider compiled it, copied five identity fields onto the snapshot, and dropped the
-- rest. An owner could forbid a tool and watch it keep running.
--
-- v4 adds `forbidden_actions` and `allowed_a0_actions` to the frozen snapshot. A v3 row
-- cannot be resumed under v4: its JSON has no such lists, and defaulting them to empty
-- would mean *guessing* that the owner forbade nothing. That guess is the fail-open the
-- gate exists to prevent, so v3 joins v1/v2 as terminalization-only.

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
      snapshot_schema_version IN (1, 2, 3, 4)
      AND jsonb_typeof(runtime_identity) = 'object'
      AND jsonb_typeof(policy_snapshot) = 'object'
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

-- The v3 delegation-identity constraint stays as written: it still governs rows that were
-- written at v3 and must keep governing them after this migration.
ALTER TABLE graph_runs
  ADD CONSTRAINT graph_runs_runtime_delegation_v4 CHECK (
    snapshot_schema_version IS DISTINCT FROM 4
    OR (
      runtime_identity ->> 'executable_digest' ~ '^sha256:[0-9a-f]{64}$'
      AND policy_snapshot ?& ARRAY[
        'delegation_policy_ref', 'delegation_policy_version',
        'delegation_policy_hash', 'compiled_authorization_digest', 'revocation_epoch',
        'forbidden_actions', 'allowed_a0_actions'
      ]
      AND NULLIF(policy_snapshot ->> 'delegation_policy_ref', '') IS NOT NULL
      AND jsonb_typeof(policy_snapshot -> 'delegation_policy_version') = 'number'
      AND (policy_snapshot ->> 'delegation_policy_version') ~ '^[1-9][0-9]*$'
      AND policy_snapshot ->> 'delegation_policy_hash' ~ '^[0-9a-f]{64}$'
      AND policy_snapshot ->> 'compiled_authorization_digest'
        ~ '^sha256:[0-9a-f]{64}$'
      AND jsonb_typeof(policy_snapshot -> 'revocation_epoch') = 'number'
      AND (policy_snapshot ->> 'revocation_epoch') ~ '^(0|[1-9][0-9]*)$'
      -- 🔒 배열이어야 한다. 객체나 문자열이 들어오면 `?&` 는 통과시키고 파이썬 쪽
      --    되읽기가 그제서야 터진다 — 그때는 run 이 이미 만들어진 뒤다.
      AND jsonb_typeof(policy_snapshot -> 'forbidden_actions') = 'array'
      AND jsonb_typeof(policy_snapshot -> 'allowed_a0_actions') = 'array'
    )
  ) NOT VALID;

-- Expand only. The guard accepts BOTH v3 and v4 here so a rolling deploy can run the old
-- revision (writing v3) and the new one (writing v4) at the same time. Requiring v4 is the
-- cutover, and it lives in `contracts/0087_*` -- applied after the v3 revision is drained.
-- (`contracts/0048_*` established this split; putting the cutover in the migration would
-- fail every in-flight v3 write the moment the migration lands.)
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
  IF NEW.snapshot_schema_version NOT IN (3, 4)
    OR jsonb_typeof(NEW.runtime_identity) IS DISTINCT FROM 'object'
    OR NEW.runtime_identity ->> 'executable_digest' !~ '^sha256:[0-9a-f]{64}$'
    OR jsonb_typeof(NEW.policy_snapshot) IS DISTINCT FROM 'object'
    OR NOT NEW.policy_snapshot ?& ARRAY[
      'delegation_policy_ref', 'delegation_policy_version',
      'delegation_policy_hash', 'compiled_authorization_digest', 'revocation_epoch'
    ]
    OR (
      NEW.snapshot_schema_version = 4
      AND NOT NEW.policy_snapshot ?& ARRAY['forbidden_actions', 'allowed_a0_actions']
    ) THEN
    RAISE EXCEPTION 'new graph runtime snapshots require schema v3 or v4 delegation binding'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION enforce_graph_run_executable_digest() FROM PUBLIC;
