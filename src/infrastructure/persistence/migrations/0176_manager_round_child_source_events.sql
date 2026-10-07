-- PLAN68 rounds 4.4 (docs/release/plan68/responsibility-rounds-implementation-plan-20261007.md).
-- A sales or menu cost receipt reaches a recurring review's round child (K07) like an accepted
-- single F05 Case (0151). The child's business day is its round slot's Korean day (D5, user
-- decision 2026-10-07), so no private work evidence is read. app.manager_source_event_targets
-- stays as it is: its RETURNS TABLE cannot gain the column that tells a round child apart, so
-- this lookup returns the same columns with the same narrowness and the caller marks its rows
-- as round children, whose events correlate to the child itself (D4).
-- F03 staff replies do not reach round children (D6, user decision 2026-10-07): contact
-- preparation reads only the single Case review, so no prepared contact can name a round child.
CREATE OR REPLACE FUNCTION app.manager_round_child_source_event_targets(
  p_tenant uuid, p_store uuid, p_business_date date)
RETURNS TABLE(case_id uuid, intent_id uuid, store_id uuid, business_date date, lifecycle text,
  owner_kind text, version integer, active_commitment_id uuid, round_state text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
#variable_conflict use_column
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'round child source event target lookup is for the tenant inbox worker only'
      USING ERRCODE='42501';
  END IF;
  RETURN QUERY
  WITH children AS (
    SELECT mc.case_id, s.intent_id, s.store_id,
      timezone('Asia/Seoul', o.slot_at)::date AS day, mc.lifecycle, mc.owner_kind, mc.version
    FROM manager_cases mc
    JOIN agent_responsibility_rounds o ON o.tenant_id=mc.tenant_id AND o.case_id=mc.case_id
    JOIN agent_accepted_responsibility_snapshots s
      ON s.tenant_id=o.tenant_id AND s.snapshot_id=o.snapshot_id
    WHERE mc.tenant_id=p_tenant AND mc.store_id=p_store AND mc.feature_id='F05'
      AND mc.source_type='manager_responsibility'
      AND mc.source_ref='responsibility-round:'||o.snapshot_id::text||':e'||o.stop_epoch::text
        ||':r'||o.ordinal::text
      AND mc.lifecycle NOT IN ('resolved','cancelled','failed')
      AND s.store_id=p_store AND s.expires_at>statement_timestamp()
      AND o.expires_at>statement_timestamp()
  )
  SELECT c.case_id, c.intent_id, c.store_id, c.day, c.lifecycle, c.owner_kind, c.version,
    w.commitment_id,
    CASE
      WHEN k.status='attention' THEN 'attention'
      WHEN k.status='claimed' THEN 'in_progress'
      WHEN k.status='linked' AND NOT EXISTS(SELECT 1 FROM graph_runs r
          WHERE r.tenant_id=k.tenant_id AND r.run_id=k.run_id
            AND r.status IN ('completed','failed','timed_out','budget_exhausted','cancelled',
              'approval_rejected','policy_denied','model_blocked','policy_drift'))
        THEN 'in_progress'
      WHEN k.status='linked' THEN 'attention'
      ELSE 'none'
    END
  FROM children c
  LEFT JOIN agent_wakeup_commitments w
    ON w.tenant_id=p_tenant AND w.subject_kind='manager_case' AND w.subject_id=c.case_id
   AND w.purpose='case_monitoring_recheck' AND w.status='active'
  LEFT JOIN agent_wakeup_claims k ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id
  WHERE c.day=p_business_date
  ORDER BY c.case_id;
END $$;
REVOKE ALL ON FUNCTION app.manager_round_child_source_event_targets(uuid,uuid,date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_round_child_source_event_targets(uuid,uuid,date) TO app;
