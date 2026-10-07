-- PLAN68 rounds 4.3 (docs/release/plan68/responsibility-rounds-implementation-plan-20261007.md).
-- A round child is rechecked (K06) and reassessed (K08-A) for its recurring acceptor, like an
-- accepted single Case for its acceptor (0148, 0153). app.manager_recheck_owner joins the single
-- Case review only, and its RETURNS TABLE cannot gain a column in place, so the round child gets
-- its own lookup with the same narrowness: only a claimed active recheck or reassessment
-- occurrence of a round child whose round record and recurring review are still kept. It
-- returns the same columns, so the caller re-reads the review by the child's own round.
-- The parent's state is not read: a stop ends future rounds, while a child already open keeps
-- its own Case controls (plan 1.3).
CREATE OR REPLACE FUNCTION app.manager_round_child_owner(p_tenant uuid,p_commitment uuid)
RETURNS TABLE(snapshot_id uuid,store_id uuid,accepted_by uuid,role text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'round child owner lookup is for the tenant wakeup worker only'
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
    JOIN agent_responsibility_rounds o ON o.tenant_id=mc.tenant_id AND o.case_id=mc.case_id
    JOIN agent_accepted_responsibility_snapshots s
      ON s.tenant_id=o.tenant_id AND s.snapshot_id=o.snapshot_id
    WHERE w.tenant_id=p_tenant AND w.commitment_id=p_commitment AND w.status='active'
      AND w.subject_kind='manager_case'
      AND w.purpose IN ('case_monitoring_recheck','case_reassessment')
      AND k.status IN ('claimed','linked','attention')
      AND mc.source_type='manager_responsibility'
      AND mc.source_ref='responsibility-round:'||o.snapshot_id::text||':e'||o.stop_epoch::text
        ||':r'||o.ordinal::text
      AND mc.store_id=s.store_id
      AND s.expires_at>statement_timestamp() AND o.expires_at>statement_timestamp();
END $$;
REVOKE ALL ON FUNCTION app.manager_round_child_owner(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_round_child_owner(uuid,uuid) TO app;
