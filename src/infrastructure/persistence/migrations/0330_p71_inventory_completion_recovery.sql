-- One completion-only followup after a committed native write and result.
-- Stopped/takeover Cases and any run still executing are deliberately ineligible.
CREATE OR REPLACE FUNCTION app.inventory_completion_recovery_ready(
  p_tenant uuid,p_case uuid,p_snapshot uuid,p_before_version integer) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT EXISTS(SELECT 1 FROM manager_cases c
    JOIN agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id AND s.case_id=c.case_id
    JOIN manager_demands d ON d.tenant_id=c.tenant_id AND d.store_id=c.store_id
      AND d.demand_id=(s.payload->'reviewed_payload'->'tool_arguments'->'inventory_objective'->>'inventory_demand_id')::uuid
    JOIN inventory_demand_specs spec ON spec.tenant_id=d.tenant_id
      AND spec.store_id=d.store_id AND spec.demand_id=d.demand_id
    JOIN agent_manager_case_tool_receipts t ON t.tenant_id=c.tenant_id AND t.case_id=c.case_id
      AND t.store_id=c.store_id AND t.action='record_result' AND t.after_version=p_before_version
    JOIN graph_runs r ON r.tenant_id=t.tenant_id AND r.run_id=t.run_id
    WHERE c.tenant_id=p_tenant AND c.case_id=p_case AND s.snapshot_id=p_snapshot
      AND c.store_id=s.store_id AND c.feature_id='F07' AND c.owner_kind='agent'
      AND c.source_type='manager_intent' AND c.source_ref='accepted-intent:'||s.snapshot_id::text
      AND c.lifecycle='monitoring' AND c.effect_capability='INTERNAL_WRITE'
      AND c.version IN (p_before_version,p_before_version+1)
      AND s.producer_kind='agent' AND s.expires_at>statement_timestamp()
      AND t.expires_at>statement_timestamp() AND t.result_ref=ANY(c.evidence_refs)
      AND t.acting_for_actor_id=s.accepted_by AND r.status='completed'
      AND r.capability='mgr01' AND r.runtime_identity->>'store_id'=c.store_id::text
      AND r.runtime_identity->'authority_context'->>'manager_case_id'=c.case_id::text
      AND r.runtime_identity->'authority_context'->>'manager_stage'='agent'
      AND s.payload->'reviewed_payload'->>'feature_id'='F07'
      AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'kind'='task'
      AND d.quantity=(s.payload->'reviewed_payload'->'tool_arguments'->'inventory_objective'->>'inventory_target_quantity')::numeric
      AND coalesce((SELECT sum(a.received) FROM manager_demand_allocations a
        WHERE a.tenant_id=d.tenant_id AND a.demand_id=d.demand_id),0)>=d.quantity
      AND EXISTS(SELECT 1 FROM inventory_supply_apportionments a
        WHERE a.tenant_id=c.tenant_id AND a.store_id=c.store_id AND a.case_id=c.case_id
          AND a.demand_id=d.demand_id AND a.created_by_run_id=r.run_id
          AND a.authority_basis='standing_delegation')
      AND NOT EXISTS(SELECT 1 FROM graph_runs live WHERE live.tenant_id=c.tenant_id
        AND live.runtime_identity->'authority_context'->>'manager_case_id'=c.case_id::text
        AND live.status NOT IN ('completed','failed','timed_out','budget_exhausted','cancelled',
          'approval_rejected','policy_denied','model_blocked','policy_drift'))
      AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments w WHERE w.tenant_id=c.tenant_id
        AND w.purpose='case_agent_followup'
        AND w.source_ref='manager-inventory-completion-recovery:'||s.snapshot_id::text)
  );
$$;
REVOKE ALL ON FUNCTION app.inventory_completion_recovery_ready(uuid,uuid,uuid,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_completion_recovery_ready(uuid,uuid,uuid,integer) TO app;

DO $$
DECLARE installed text; initial_anchor text:='AND c.lifecycle=''detected'' AND c.version=1';
  tail_anchor text:='ORDER BY s.accepted_at,s.snapshot_id LIMIT p_limit;';
BEGIN
  SELECT replace(pg_get_functiondef('app.pending_manager_agent_checks(uuid,integer)'::regprocedure),chr(13),'') INTO installed;
  IF (length(installed)-length(replace(installed,initial_anchor,'')))/length(initial_anchor)<>1
    OR (length(installed)-length(replace(installed,tail_anchor,'')))/length(tail_anchor)<>1 THEN
    RAISE EXCEPTION 'inventory completion discovery differs from its expected contract';
  END IF;
  installed:=replace(installed,initial_anchor,'AND ((c.lifecycle=''detected'' AND c.version=1');
  installed:=replace(installed,tail_anchor,') OR app.inventory_completion_recovery_ready(
    s.tenant_id,s.case_id,s.snapshot_id,c.version)) '||tail_anchor);
  EXECUTE installed;
END $$;

DO $$
DECLARE installed text; anchor text:='OR EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t';
BEGIN
  SELECT replace(pg_get_functiondef('app.require_wakeup_commitment_binding()'::regprocedure),chr(13),'') INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'inventory completion scheduling differs from its expected contract';
  END IF;
  EXECUTE replace(installed,anchor,'OR (
    NEW.source_ref=''manager-inventory-completion-recovery:''||s.snapshot_id::text
    AND NEW.reason_code=''inventory_completion_recovery''
    AND NEW.created_at=c.updated_at AND NEW.due_at=NEW.created_at+interval ''1 microsecond''
    AND c.evidence_refs @> ARRAY[NEW.source_ref]
    AND app.inventory_completion_recovery_ready(c.tenant_id,c.case_id,s.snapshot_id,c.version-1))
    '||anchor);
END $$;
