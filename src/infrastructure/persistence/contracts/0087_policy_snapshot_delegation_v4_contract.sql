-- Contract phase for migration 0087 (PLAN_54 C3 Phase 2).  Deliberately outside the
-- migrations directory: applying it before the schema-v3 revision is drained would fail
-- every in-flight v3 write the moment it lands.  `contracts/0048_*` established the split.
--
-- After cutover a v3 row may only terminalize.  Its frozen JSON has no forbidden/allowed
-- lists, and defaulting them to empty would mean *guessing* that the owner forbade
-- nothing -- the exact fail-open this gate exists to prevent.

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'public.graph_runs'::regclass
      AND conname = 'graph_runs_runtime_delegation_v4'
  ) THEN
    RAISE EXCEPTION 'delegation v4 expand migration is not applied';
  END IF;
END
$$;

LOCK TABLE graph_runs IN SHARE ROW EXCLUSIVE MODE;

CREATE OR REPLACE FUNCTION enforce_graph_run_executable_digest() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
  -- Pre-v4 runs do not carry the compiled delegation decision. They may only fail closed.
  IF TG_OP = 'UPDATE' AND OLD.snapshot_schema_version IN (1, 2, 3) THEN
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
  IF NEW.snapshot_schema_version IS DISTINCT FROM 4
    OR jsonb_typeof(NEW.runtime_identity) IS DISTINCT FROM 'object'
    OR NOT NEW.runtime_identity ? 'executable_digest'
    OR NEW.runtime_identity ->> 'executable_digest' !~ '^sha256:[0-9a-f]{64}$'
    OR jsonb_typeof(NEW.policy_snapshot) IS DISTINCT FROM 'object'
    OR NOT NEW.policy_snapshot ?& ARRAY[
      'delegation_policy_ref', 'delegation_policy_version',
      'delegation_policy_hash', 'compiled_authorization_digest', 'revocation_epoch',
      'forbidden_actions', 'allowed_a0_actions'
    ] THEN
    RAISE EXCEPTION 'new graph runtime snapshots require schema v4 delegation binding'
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
