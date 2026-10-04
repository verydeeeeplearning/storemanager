-- PLAN68 K06 Phase 5 (D68-17): liveness of the tick that consumes manager messages and wakeups.
--
-- A deployment can be configured for the worker while no tick actually runs; then accepted
-- messages and due rechecks wait silently. Each tick that assembled the manager runtime
-- records one heartbeat row. The row holds platform counts only (no tenant, store, actor or
-- message identifiers). The intake screen reads only the last successful tick time.

CREATE TABLE agent_manager_worker_heartbeats (
  worker text PRIMARY KEY CHECK(worker IN ('manager_tick')),
  last_attempt_at timestamptz NOT NULL,
  last_success_at timestamptz NULL,
  in_flight_leases integer NOT NULL CHECK(in_flight_leases>=0),
  oldest_due_wait_seconds integer NULL CHECK(oldest_due_wait_seconds>=0),
  CHECK(last_success_at IS NULL OR last_success_at<=last_attempt_at)
);
ALTER TABLE agent_manager_worker_heartbeats ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_worker_heartbeats FORCE ROW LEVEL SECURITY;
REVOKE ALL ON agent_manager_worker_heartbeats FROM PUBLIC,app,authenticated;
-- No direct grant: the record and read functions below are the only paths.

-- Called by the tick through the maintenance role after its manager passes. The counts are
-- measured here so a worker cannot report a backlog it did not observe.
CREATE OR REPLACE FUNCTION app.record_manager_worker_heartbeat(p_success boolean)
RETURNS agent_manager_worker_heartbeats
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE
  now_at timestamptz := clock_timestamp();
  leases integer;
  oldest timestamptz;
  saved agent_manager_worker_heartbeats;
BEGIN
  IF p_success IS NULL THEN
    RAISE EXCEPTION 'heartbeat success must be explicit' USING ERRCODE='22004';
  END IF;
  SELECT (SELECT count(*) FROM agent_message_processing
            WHERE status='processing' AND lease_until>now_at)
       + (SELECT count(*) FROM agent_wakeup_claims
            WHERE status='claimed' AND lease_until>now_at)
    INTO leases;
  SELECT min(due) INTO oldest FROM (
    SELECT p.available_at AS due FROM agent_message_processing p
      WHERE p.status IN ('pending','processing') AND p.available_at<=now_at
    UNION ALL
    SELECT w.due_at FROM agent_wakeup_commitments w
      LEFT JOIN agent_wakeup_claims k
        ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id
      WHERE w.status='active' AND w.purpose='case_monitoring_recheck' AND w.due_at<=now_at
        -- Same occurrences the claim query hands out again: unclaimed, leased, waiting
        -- for a person, or linked to a run that ended without applying a result.
        AND (k.commitment_id IS NULL OR k.status IN ('claimed','attention')
          OR (k.status='linked' AND EXISTS(SELECT 1 FROM graph_runs r
            WHERE r.tenant_id=k.tenant_id AND r.run_id=k.run_id
              AND r.status IN ('completed','failed','timed_out','budget_exhausted','cancelled',
                'approval_rejected','policy_denied','model_blocked','policy_drift'))))
  ) waiting;
  INSERT INTO agent_manager_worker_heartbeats AS h(
      worker,last_attempt_at,last_success_at,in_flight_leases,oldest_due_wait_seconds)
    VALUES ('manager_tick',now_at,CASE WHEN p_success THEN now_at END,leases,
      CASE WHEN oldest IS NOT NULL THEN floor(extract(epoch FROM now_at-oldest))::integer END)
    ON CONFLICT (worker) DO UPDATE SET
      last_attempt_at=EXCLUDED.last_attempt_at,
      last_success_at=COALESCE(EXCLUDED.last_success_at,h.last_success_at),
      in_flight_leases=EXCLUDED.in_flight_leases,
      oldest_due_wait_seconds=EXCLUDED.oldest_due_wait_seconds
    RETURNING * INTO saved;
  RETURN saved;
END $$;
REVOKE ALL ON FUNCTION app.record_manager_worker_heartbeat(boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.record_manager_worker_heartbeat(boolean)
  TO manager_message_maintenance;

-- The intake screen needs only whether the worker ran recently.
CREATE OR REPLACE FUNCTION app.manager_worker_last_success()
RETURNS timestamptz LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT last_success_at FROM agent_manager_worker_heartbeats WHERE worker='manager_tick'
$$;
REVOKE ALL ON FUNCTION app.manager_worker_last_success() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_worker_last_success()
  TO app,manager_message_maintenance;
COMMENT ON TABLE agent_manager_worker_heartbeats IS
  'PLAN68 D68-17 manager tick liveness: platform counts only, written through '
  'app.record_manager_worker_heartbeat by the maintenance role.';
