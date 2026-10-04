-- PLAN68 K08-A: the model reassessment is scheduled on the K05 wakeup ledger.
--
-- User decision 2026-10-05: a reassessment is reserved only after a K06 recheck saw the source
-- change and kept the case in monitoring. Keeping it on the same ledger keeps one owner of
-- "when work resumes" and reuses the K06 claim, run and recovery path. A reassessment does not
-- move the case's next check, so its binding differs from the recheck binding:
--   case_monitoring_recheck  the case is monitoring and next_check_at equals due_at (0145)
--   case_reassessment        the case is monitoring; due_at is independent of next_check_at
-- Both purposes are cancelled when the case leaves monitoring.

ALTER TABLE agent_wakeup_commitments DROP CONSTRAINT agent_wakeup_commitments_purpose_check;
ALTER TABLE agent_wakeup_commitments ADD CONSTRAINT agent_wakeup_commitments_purpose_check
  CHECK(purpose IN ('case_monitoring_recheck','case_reassessment'));

CREATE OR REPLACE FUNCTION app.require_wakeup_commitment_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.status<>'active' OR NEW.version<>1 OR NEW.closed_at IS NOT NULL THEN
    RAISE EXCEPTION 'a wakeup commitment starts active at version 1' USING ERRCODE='42501';
  END IF;
  IF NEW.subject_kind<>'manager_case' THEN
    RAISE EXCEPTION 'responsibility wakeups are not wired' USING ERRCODE='42501';
  END IF;
  IF NEW.purpose='case_monitoring_recheck' AND NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.lifecycle='monitoring' AND c.next_check_at=NEW.due_at) THEN
    RAISE EXCEPTION 'case monitoring wakeup must match the monitoring case next check'
      USING ERRCODE='42501';
  END IF;
  IF NEW.purpose='case_reassessment' AND NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.lifecycle='monitoring') THEN
    RAISE EXCEPTION 'a case reassessment needs a monitoring case' USING ERRCODE='42501';
  END IF;
  IF NEW.supersedes_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments p
      WHERE p.tenant_id=NEW.tenant_id AND p.commitment_id=NEW.supersedes_id
        AND p.subject_kind=NEW.subject_kind AND p.subject_id=NEW.subject_id
        AND p.purpose=NEW.purpose AND p.store_id IS NOT DISTINCT FROM NEW.store_id
        AND p.status='superseded') THEN
    RAISE EXCEPTION 'a successor must name its own superseded predecessor' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app.cancel_wakeups_when_case_leaves_monitoring()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF OLD.lifecycle='monitoring' AND NEW.lifecycle<>'monitoring' THEN
    UPDATE agent_wakeup_commitments
      SET status='cancelled',closed_at=GREATEST(clock_timestamp(),created_at),
          version=version+1,reason_code='case_left_monitoring'
      WHERE tenant_id=NEW.tenant_id AND subject_kind='manager_case' AND subject_id=NEW.case_id
        AND purpose IN ('case_monitoring_recheck','case_reassessment') AND status='active';
  END IF;
  RETURN NULL;
END $$;

-- The reassessment run acts for the acceptor exactly like the recheck run (D68-18). The lookup
-- keeps its 0148 narrowness and only widens the purpose it answers for.
CREATE OR REPLACE FUNCTION app.manager_recheck_owner(p_tenant uuid,p_commitment uuid)
RETURNS TABLE(snapshot_id uuid,store_id uuid,accepted_by uuid,role text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'recheck owner lookup is for the tenant wakeup worker only'
      USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT s.snapshot_id,s.store_id,s.accepted_by,
    (SELECT m.role FROM tenant_memberships m
      WHERE m.tenant_id=s.tenant_id AND m.user_id=s.accepted_by::text AND m.status='active'
        AND m.role IN ('owner','hq_admin','store_manager')
        AND (m.store_id IS NULL OR m.store_id=s.store_id)
      ORDER BY array_position(ARRAY['owner','hq_admin','store_manager'],m.role),m.id
      LIMIT 1)
    FROM agent_wakeup_commitments w
    JOIN agent_wakeup_claims k ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id
    JOIN manager_cases mc ON mc.tenant_id=w.tenant_id AND mc.case_id=w.subject_id
    JOIN agent_accepted_intent_snapshots s ON s.tenant_id=mc.tenant_id AND s.case_id=mc.case_id
    WHERE w.tenant_id=p_tenant AND w.commitment_id=p_commitment AND w.status='active'
      AND w.subject_kind='manager_case'
      AND w.purpose IN ('case_monitoring_recheck','case_reassessment')
      AND k.status IN ('claimed','linked','attention')
      AND mc.source_type='manager_intent'
      AND mc.source_ref='accepted-intent:'||s.snapshot_id::text
      AND s.expires_at>statement_timestamp();
END $$;
REVOKE ALL ON FUNCTION app.manager_recheck_owner(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_recheck_owner(uuid,uuid) TO app;
