-- Contract phase for migration 0048.  This file is deliberately outside the
-- normal migrations directory: applying it before the schema-v1 revision is
-- drained would break the rolling deployment.

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_attribute
    WHERE attrelid = 'public.deep_agent_jobs'::regclass
      AND attname = 'executable_digest' AND NOT attisdropped
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.graph_runs'::regclass
      AND conname = 'graph_runs_runtime_executable_digest_v2'
  ) THEN
    RAISE EXCEPTION 'runtime executable digest expand migration is not applied';
  END IF;
END
$$;

-- Acquire every writer lock before checking/installing any guard.  Waiting old
-- transactions finish first; writes released after COMMIT see all guards.
LOCK TABLE graph_runs, model_versions, runtime_canary_assignments,
  promotion_proposals, automation_registry, deep_agent_jobs
  IN SHARE ROW EXCLUSIVE MODE;

CREATE OR REPLACE FUNCTION enforce_graph_run_executable_digest() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
  -- Pre-v3 runs do not carry PLAN_40 delegation authority. They may only fail
  -- closed; schema v2 remains the PLAN_39 executable-digest shape.
  -- completed as success, or have its frozen snapshot changed after contract.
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

  -- Non-agent legacy rows have no frozen runtime snapshot and remain supported.
  IF NEW.snapshot_schema_version IS NULL
    AND NEW.runtime_identity IS NULL
    AND NEW.policy_snapshot IS NULL THEN
    RETURN NEW;
  END IF;
  IF NEW.snapshot_schema_version IS DISTINCT FROM 3
    OR jsonb_typeof(NEW.runtime_identity) IS DISTINCT FROM 'object'
    OR NOT NEW.runtime_identity ? 'executable_digest'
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

-- Existing JSON carriers may change metadata while their frozen JSON remains
-- byte-for-byte equal.  Fresh rows and JSON replacements require the digest.
CREATE FUNCTION enforce_runtime_executable_digest_columns() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
  column_name text;
  new_value jsonb;
  old_value jsonb;
BEGIN
  FOREACH column_name IN ARRAY TG_ARGV LOOP
    new_value := to_jsonb(NEW) -> column_name;
    IF TG_OP = 'UPDATE' THEN
      old_value := to_jsonb(OLD) -> column_name;
      IF new_value IS NOT DISTINCT FROM old_value THEN
        CONTINUE;
      END IF;
    END IF;
    -- candidate_variant is nullable; required carriers already have NOT NULL.
    IF new_value = 'null'::jsonb THEN
      CONTINUE;
    END IF;
    IF new_value IS NULL
      OR jsonb_typeof(new_value) IS DISTINCT FROM 'object'
      OR NOT new_value ? 'executable_digest'
      OR new_value ->> 'executable_digest' !~ '^sha256:[0-9a-f]{64}$' THEN
      RAISE EXCEPTION '% requires executable_digest when % is inserted or changed',
        TG_TABLE_NAME, column_name USING ERRCODE = '23514';
    END IF;
  END LOOP;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION enforce_runtime_executable_digest_columns() FROM PUBLIC;

CREATE TRIGGER model_versions_executable_digest_guard
  BEFORE INSERT OR UPDATE ON model_versions
  FOR EACH ROW EXECUTE FUNCTION enforce_runtime_executable_digest_columns(
    'version_bundle'
  );

CREATE TRIGGER runtime_canary_executable_digest_guard
  BEFORE INSERT OR UPDATE ON runtime_canary_assignments
  FOR EACH ROW EXECUTE FUNCTION enforce_runtime_executable_digest_columns(
    'baseline_variant', 'candidate_variant', 'selected_variant'
  );

CREATE TRIGGER promotion_proposals_executable_digest_guard
  BEFORE INSERT OR UPDATE ON promotion_proposals
  FOR EACH ROW EXECUTE FUNCTION enforce_runtime_executable_digest_columns(
    'candidate_bundle', 'known_good_bundle', 'runtime_identity'
  );

CREATE TRIGGER automation_registry_executable_digest_guard
  BEFORE INSERT OR UPDATE ON automation_registry
  FOR EACH ROW EXECUTE FUNCTION enforce_runtime_executable_digest_columns(
    'identity_snapshot'
  );

CREATE FUNCTION enforce_deep_agent_executable_digest() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
  parent_identity jsonb;
BEGIN
  SELECT runtime_identity INTO parent_identity
    FROM graph_runs
    WHERE tenant_id = NEW.tenant_id AND run_id = NEW.parent_run_id
    FOR SHARE;
  IF NEW.executable_digest IS NULL
    OR NEW.executable_digest !~ '^sha256:[0-9a-f]{64}$'
    OR parent_identity ->> 'executable_digest'
      IS DISTINCT FROM NEW.executable_digest THEN
    RAISE EXCEPTION 'deep agent job changed frozen parent authority'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION enforce_deep_agent_executable_digest() FROM PUBLIC;

CREATE TRIGGER deep_agent_executable_digest_guard
  BEFORE INSERT ON deep_agent_jobs
  FOR EACH ROW EXECUTE FUNCTION enforce_deep_agent_executable_digest();

CREATE FUNCTION enforce_deep_agent_executable_digest_update() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
  IF OLD.executable_digest IS NULL THEN
    IF NEW.executable_digest IS NULL
      AND OLD.status IN ('queued', 'running')
      AND NEW.status = 'failed'
      AND NEW.error_code = 'version_unavailable' THEN
      RETURN NEW;
    END IF;
    RAISE EXCEPTION 'legacy deep agent job may only terminalize version_unavailable'
      USING ERRCODE = '23514';
  END IF;
  IF NEW.executable_digest IS DISTINCT FROM OLD.executable_digest THEN
    RAISE EXCEPTION 'deep agent immutable authority changed'
      USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION enforce_deep_agent_executable_digest_update() FROM PUBLIC;

CREATE TRIGGER deep_agent_executable_digest_immutable
  BEFORE UPDATE ON deep_agent_jobs
  FOR EACH ROW EXECUTE FUNCTION enforce_deep_agent_executable_digest_update();
