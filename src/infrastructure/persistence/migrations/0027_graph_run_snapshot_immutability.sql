-- PLAN_39 M0.1 hardening — frozen run authority cannot be replaced by the app role.
-- Operational state columns remain updateable; deletion/retention is an admin-only operation.

CREATE FUNCTION enforce_graph_run_snapshot_immutability() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.runtime_identity IS DISTINCT FROM NEW.runtime_identity
    OR OLD.policy_snapshot IS DISTINCT FROM NEW.policy_snapshot
    OR OLD.snapshot_schema_version IS DISTINCT FROM NEW.snapshot_schema_version
  THEN
    RAISE EXCEPTION 'graph run identity and policy snapshot are immutable'
      USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER graph_run_snapshot_immutability
  BEFORE UPDATE OF runtime_identity, policy_snapshot, snapshot_schema_version ON graph_runs
  FOR EACH ROW EXECUTE FUNCTION enforce_graph_run_snapshot_immutability();

REVOKE DELETE ON graph_runs FROM app;
