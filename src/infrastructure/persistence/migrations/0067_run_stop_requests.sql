-- PLAN_40A §3.2.1/§9.4: durable stop-after-current-step and dispatch-start fencing.

ALTER TABLE graph_runs
  ADD COLUMN stop_requested_at timestamptz NULL,
  ADD COLUMN stop_reason text NULL,
  ADD COLUMN stop_requested_by text NULL,
  ADD COLUMN stop_requested_run_version integer NULL,
  ADD COLUMN stop_consumed_at timestamptz NULL,
  ADD CONSTRAINT graph_runs_stop_request_shape CHECK (
    (stop_requested_at IS NULL
      AND stop_reason IS NULL
      AND stop_requested_by IS NULL
      AND stop_requested_run_version IS NULL
      AND stop_consumed_at IS NULL)
    OR
    (stop_requested_at IS NOT NULL
      AND stop_reason IS NOT NULL AND btrim(stop_reason) <> ''
      AND length(stop_reason) <= 120
      AND stop_requested_by IS NOT NULL AND btrim(stop_requested_by) <> ''
      AND length(stop_requested_by) <= 200
      AND stop_requested_run_version >= 0
      AND (stop_consumed_at IS NULL OR stop_consumed_at >= stop_requested_at))
  ),
  ADD CONSTRAINT graph_runs_consumed_stop_is_cancelled CHECK (
    stop_consumed_at IS NULL OR (status = 'cancelled' AND termination_reason = 'cancelled')
  );

CREATE INDEX graph_runs_pending_stop_idx
  ON graph_runs (tenant_id, lease_expires_at, created_at)
  WHERE stop_requested_at IS NOT NULL AND stop_consumed_at IS NULL;

ALTER TABLE outbox
  ADD COLUMN run_id uuid NULL,
  ADD COLUMN dispatch_started_at timestamptz NULL,
  ADD CONSTRAINT outbox_run_fk
    FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id);

CREATE INDEX outbox_run_dispatch_idx
  ON outbox (tenant_id, run_id, created_at)
  WHERE run_id IS NOT NULL AND status IN ('pending','failed','leased');

CREATE OR REPLACE FUNCTION app.restrict_outbox_envelope_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(NEW.tenant_id, NEW.run_id, NEW.approval_request_id, NEW.idempotency_key,
         NEW.job_type, NEW.payload_ref, NEW.aggregate_payload_hash,
         NEW.execute_before, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.tenant_id, OLD.run_id, OLD.approval_request_id, OLD.idempotency_key,
         OLD.job_type, OLD.payload_ref, OLD.aggregate_payload_hash,
         OLD.execute_before, OLD.created_at)
  THEN
    RAISE EXCEPTION 'outbox envelope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app.guard_graph_run_stop_audit()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF OLD.status IN (
       'completed','failed','timed_out','budget_exhausted','cancelled',
       'approval_rejected','policy_denied','model_blocked','policy_drift'
     )
     AND ROW(NEW.stop_requested_at, NEW.stop_reason, NEW.stop_requested_by,
             NEW.stop_requested_run_version, NEW.stop_consumed_at)
         IS DISTINCT FROM
         ROW(OLD.stop_requested_at, OLD.stop_reason, OLD.stop_requested_by,
             OLD.stop_requested_run_version, OLD.stop_consumed_at)
  THEN
    RAISE EXCEPTION 'terminal graph run stop audit is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.stop_requested_at IS NOT NULL
     AND ROW(NEW.stop_requested_at, NEW.stop_reason, NEW.stop_requested_by,
             NEW.stop_requested_run_version)
         IS DISTINCT FROM
         ROW(OLD.stop_requested_at, OLD.stop_reason, OLD.stop_requested_by,
             OLD.stop_requested_run_version)
  THEN
    RAISE EXCEPTION 'graph run stop request audit is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.stop_consumed_at IS NOT NULL
     AND NEW.stop_consumed_at IS DISTINCT FROM OLD.stop_consumed_at
  THEN
    RAISE EXCEPTION 'graph run consumed stop audit is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER graph_runs_stop_audit_guard
  BEFORE UPDATE OF stop_requested_at, stop_reason, stop_requested_by,
    stop_requested_run_version, stop_consumed_at ON graph_runs
  FOR EACH ROW EXECUTE FUNCTION app.guard_graph_run_stop_audit();

GRANT UPDATE (
  status, termination_reason, lease_owner, lease_expires_at, run_version, updated_at,
  stop_requested_at, stop_reason, stop_requested_by, stop_requested_run_version,
  stop_consumed_at
) ON graph_runs TO app;
GRANT UPDATE (status, lease_owner, lease_expires_at, cancel_requested_at,
  dispatch_started_at) ON outbox TO app;

COMMENT ON COLUMN graph_runs.stop_requested_run_version IS
  'Fencing generation held by the worker allowed to finish its current pure step';
COMMENT ON COLUMN outbox.dispatch_started_at IS
  'Provider boundary confirmation; cancellation after this point is request-only';
