-- PLAN_71 흐름 hb: 매니저 워커 하트비트가 native 재개 약속(case_agent_followup)도 지연 판단에 셉니다.
--
-- 0172의 app.record_manager_worker_heartbeat 본문에서 약속 목적 필터만 넓힙니다.
-- 0172는 옛 목적 세 가지(case_monitoring_recheck, case_reassessment, responsibility_round)만 세었습니다.
-- native 매니저는 case_agent_followup 약속을 같은 tick 단계에서 claim 하므로(PostgresManagerWakeupClaims의
-- purpose 인자), 기한이 지났는데 워커가 처리하지 않은 follow-up 약속이 oldest_due_wait_seconds에
-- 잡히지 않았습니다. 옛 목적 세 가지는 그대로 세어 기존 동작을 유지합니다.
--
-- 시그니처, 언어, SECURITY DEFINER, search_path는 그대로이며, 기존 EXECUTE 권한(manager_message_maintenance)은
-- CREATE OR REPLACE가 유지합니다. 지운 표(옛 단계 표 17개)를 참조하지 않습니다.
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
      WHERE w.status='active'
        AND w.purpose IN ('case_monitoring_recheck','case_reassessment','responsibility_round',
          'case_agent_followup')
        AND w.due_at<=now_at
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
