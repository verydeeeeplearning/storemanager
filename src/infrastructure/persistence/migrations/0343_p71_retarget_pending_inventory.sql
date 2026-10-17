-- Preserve the physical root while a newly delayed assigned share moves again.
ALTER TABLE inventory_pending_reallocations
  ADD COLUMN previous_allocation_id uuid,
  ADD COLUMN previous_received_before numeric,
  ADD COLUMN previous_released_before numeric,
  ADD FOREIGN KEY(tenant_id,previous_allocation_id)
    REFERENCES inventory_pending_reallocations(tenant_id,allocation_id),
  ADD CONSTRAINT inventory_reallocation_previous_shape CHECK(
    (previous_allocation_id IS NULL AND previous_received_before IS NULL AND previous_released_before IS NULL)
    OR (previous_allocation_id IS NOT NULL AND previous_received_before IS NOT NULL
      AND previous_released_before IS NOT NULL
      AND previous_allocation_id<>allocation_id AND previous_allocation_id<>source_allocation_id
      AND previous_received_before BETWEEN 0 AND 1000000 AND scale(previous_received_before)<=21
      AND previous_released_before BETWEEN 0 AND 1000000 AND scale(previous_released_before)<=21)
  );
CREATE INDEX inventory_pending_previous ON inventory_pending_reallocations(tenant_id,previous_allocation_id)
  WHERE previous_allocation_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.inventory_transferable_pending(t uuid,s uuid,a_id uuid)
RETURNS numeric LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT greatest(0,app.inventory_source_remaining(t,s,b.allocation_id)
    -coalesce((SELECT sum(a.quantity-a.received-a.released)
      FROM inventory_pending_reallocations x JOIN manager_demand_allocations a
        ON a.tenant_id=x.tenant_id AND a.allocation_id=x.allocation_id
      WHERE x.tenant_id=t AND x.store_id=s AND x.source_allocation_id=b.allocation_id),0))
  FROM inventory_order_allocations b WHERE b.tenant_id=t AND b.store_id=s AND b.allocation_id=a_id
  UNION ALL
  SELECT CASE WHEN (CASE WHEN p.id IS NOT NULL THEN p.expected_arrival ELSE m.expected_arrival END)>need.needed_until
      AND (CASE WHEN p.id IS NOT NULL THEN p.expected_arrival ELSE m.expected_arrival END)>=statement_timestamp()
    THEN a.quantity-a.received-a.released ELSE 0 END
  FROM inventory_pending_reallocations x
  JOIN manager_demand_allocations a ON a.tenant_id=x.tenant_id AND a.allocation_id=x.allocation_id
  JOIN manager_demands need ON need.tenant_id=x.tenant_id AND need.demand_id=x.demand_id
  JOIN inventory_order_allocations b ON b.tenant_id=x.tenant_id AND b.allocation_id=x.source_allocation_id
  JOIN inventory_order_reconciliations r ON r.tenant_id=b.tenant_id AND r.allocation_id=b.allocation_id
  JOIN manual_order_attestations m ON m.tenant_id=r.tenant_id AND m.id=r.attestation_id
  LEFT JOIN LATERAL app.current_inventory_delivery_promise(x.tenant_id,x.store_id,x.source_allocation_id) p ON true
  WHERE x.tenant_id=t AND x.store_id=s AND x.allocation_id=a_id
$$;
REVOKE ALL ON FUNCTION app.inventory_transferable_pending(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_transferable_pending(uuid,uuid,uuid) TO app;

CREATE OR REPLACE FUNCTION app.guard_inventory_pending_reallocation()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'app'
AS $function$
DECLARE b inventory_order_allocations; original manager_demand_allocations; target manager_demand_allocations;
  old_need manager_demands; new_need manager_demands; old_spec inventory_demand_specs; new_spec inventory_demand_specs;
  actual numeric; reconciled_release numeric; eta timestamptz; updated record;
  previous inventory_pending_reallocations; prior manager_demand_allocations; prior_need manager_demands;
BEGIN
  PERFORM app.lock_inventory_stock(NEW.tenant_id,NEW.store_id);
  IF NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'pending reallocation requires its current writer' USING ERRCODE='42501';
  END IF;
  SELECT * INTO b FROM inventory_order_allocations WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
    AND allocation_id=NEW.source_allocation_id AND demand_id=NEW.source_demand_id;
  SELECT * INTO original FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id AND allocation_id=b.allocation_id;
  SELECT * INTO target FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
    AND allocation_id=NEW.allocation_id AND demand_id=NEW.demand_id;
  SELECT * INTO old_need FROM manager_demands WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.source_demand_id;
  SELECT * INTO new_need FROM manager_demands WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND demand_id=NEW.demand_id;
  SELECT * INTO old_spec FROM inventory_demand_specs WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.source_demand_id;
  SELECT * INTO new_spec FROM inventory_demand_specs WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.demand_id;
  SELECT canonical_quantity,released_quantity INTO actual,reconciled_release FROM inventory_order_reconciliations WHERE tenant_id=NEW.tenant_id AND allocation_id=b.allocation_id;
  SELECT * INTO updated FROM app.current_inventory_delivery_promise(NEW.tenant_id,NEW.store_id,b.allocation_id);
  IF FOUND THEN eta:=updated.expected_arrival;
  ELSE SELECT m.expected_arrival INTO eta FROM manual_order_attestations m WHERE m.tenant_id=NEW.tenant_id
    AND m.store_id=NEW.store_id AND m.proposal_id=b.proposal_id AND m.proposal_version=b.proposal_version;
  END IF;
  IF NEW.previous_allocation_id IS NOT NULL THEN
    SELECT * INTO previous FROM inventory_pending_reallocations WHERE tenant_id=NEW.tenant_id
      AND store_id=NEW.store_id AND allocation_id=NEW.previous_allocation_id;
    SELECT * INTO prior FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id
      AND store_id=NEW.store_id AND allocation_id=NEW.previous_allocation_id;
    SELECT * INTO prior_need FROM manager_demands WHERE tenant_id=NEW.tenant_id
      AND store_id=NEW.store_id AND demand_id=previous.demand_id;
    IF previous.id IS NULL OR prior.allocation_id IS NULL OR prior_need.demand_id IS NULL
      OR previous.source_allocation_id IS DISTINCT FROM NEW.source_allocation_id
      OR previous.source_demand_id IS DISTINCT FROM NEW.source_demand_id
      OR prior.received IS DISTINCT FROM NEW.previous_received_before
      OR prior.released IS DISTINCT FROM NEW.previous_released_before+NEW.canonical_quantity
      OR NEW.previous_received_before+NEW.previous_released_before+NEW.canonical_quantity>prior.quantity
      OR new_need.needed_from<=prior_need.needed_until OR eta<=prior_need.needed_until THEN
      RAISE EXCEPTION 'assigned pending retarget needs its exact conserved previous share and new delay' USING ERRCODE='23514';
    END IF;
  END IF;
  IF b.allocation_id IS NULL OR target.allocation_id IS NULL OR new_need.demand_id IS NULL
    OR NEW.source_released_before IS DISTINCT FROM app.inventory_source_released_quantity(NEW.tenant_id,NEW.store_id,b.allocation_id)+coalesce((SELECT sum(x.canonical_quantity-x.source_unallocated_before)
      FROM inventory_pending_reallocations x WHERE x.tenant_id=NEW.tenant_id AND x.source_allocation_id=b.allocation_id),0)
    OR actual IS NULL
    OR NEW.canonical_quantity>app.inventory_transferable_pending(NEW.tenant_id,NEW.store_id,b.allocation_id)
    OR NEW.source_unallocated_before IS DISTINCT FROM (CASE WHEN NEW.previous_allocation_id IS NOT NULL
      THEN NEW.canonical_quantity ELSE greatest(0,NEW.canonical_quantity-(original.quantity-NEW.source_received_before-NEW.source_released_before)) END)
    OR original.received<>NEW.source_received_before OR original.released<>NEW.canonical_quantity-NEW.source_unallocated_before+NEW.source_released_before
    OR target.quantity<>NEW.canonical_quantity OR target.received<>0 OR target.released<>0
    OR target.available_at<>NEW.expected_arrival OR target.created_by_actor_id IS DISTINCT FROM NEW.created_by
    OR target.created_by_run_id IS DISTINCT FROM NEW.created_by_run_id OR target.source_ref<>'inventory-pending:'||NEW.id::text
    OR old_spec.sku IS DISTINCT FROM new_spec.sku OR b.sku IS DISTINCT FROM old_spec.sku
    OR old_spec.unit IS DISTINCT FROM new_spec.unit
    OR new_need.needed_from<=old_need.needed_until
    OR new_need.needed_until>clock_timestamp()+interval '14 days'
    OR eta IS NULL OR eta<=old_need.needed_until
    OR eta<clock_timestamp() OR eta>new_need.needed_until OR NEW.expected_arrival IS DISTINCT FROM eta THEN
    RAISE EXCEPTION 'pending reallocation needs the complete balance and a current later-period schedule' USING ERRCODE='23514';
  END IF;
  NEW.created_at:=clock_timestamp();
  RETURN NEW;
END $function$
;

CREATE OR REPLACE FUNCTION app.require_inventory_reallocation_authority()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'app'
AS $function$
DECLARE v delegation_policy_versions; granted boolean:=false; refs text[]:='{}';
  key text; run graph_runs; action text:='inventory_pending_stock_reallocate'; previous_demand_id uuid;
BEGIN
  IF NEW.authority_basis='human_command' THEN RETURN NEW; END IF;
  SELECT demand_id INTO previous_demand_id FROM manager_demand_allocations
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND allocation_id=NEW.previous_allocation_id;
  -- The same sorted serialization keys as compile_for_effect_from_cursor.
  FOR key IN SELECT k FROM unnest(ARRAY[
    NEW.tenant_id::text||':TENANT:*:*',
    NEW.tenant_id::text||':STORE:'||NEW.store_id::text||':*',
    NEW.tenant_id::text||':FEATURE:*:F07',
    NEW.tenant_id::text||':STORE_FEATURE:'||NEW.store_id::text||':F07',
    NEW.tenant_id::text||':delegation-revocation']) k ORDER BY k LOOP
    PERFORM pg_advisory_xact_lock_shared(hashtextextended(key,0));
  END LOOP;
  PERFORM 1 FROM manager_cases c WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.case_id
    AND c.store_id=NEW.store_id AND c.feature_id='F07' AND c.owner_kind='agent'
    AND c.effect_capability='INTERNAL_WRITE' AND c.source_type IN ('manager_derived_task','manager_intent')
    AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring') FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'inventory assignment requires its current agent-owned inventory Case' USING ERRCODE='42501';
  END IF;
  SELECT * INTO run FROM graph_runs WHERE tenant_id=NEW.tenant_id AND run_id=NEW.created_by_run_id FOR SHARE;
  IF NOT FOUND OR run.capability<>'mgr01' OR run.run_version<>NEW.producer_run_version
    OR run.lease_owner IS DISTINCT FROM NEW.producer_lease_owner
    OR run.lease_expires_at IS NULL OR run.lease_expires_at<=clock_timestamp()
    OR run.stop_requested_at IS NOT NULL
    OR run.status NOT IN ('created','context_loading','planning','running','resuming','dispatching')
    OR run.runtime_identity->>'store_id' IS DISTINCT FROM NEW.store_id::text
    OR run.runtime_identity->>'caller_actor_id' IS DISTINCT FROM NEW.created_by
    OR run.runtime_identity->'authority_context'->>'manager_case_id' IS DISTINCT FROM NEW.case_id::text
    OR run.runtime_identity->'authority_context'->>'manager_stage' IS DISTINCT FROM 'agent'
    OR run.runtime_identity->'authority_context'->>'acting_for_role' IS DISTINCT FROM app.current_actor_role()
    OR NOT EXISTS(SELECT 1 FROM agent_manager_case_run_bindings b
      JOIN agent_manager_wakeups w ON w.tenant_id=b.tenant_id AND w.run_id=b.run_id
      LEFT JOIN agent_manager_derived_tasks task ON task.tenant_id=b.tenant_id AND task.task_id=b.derived_task_id
      WHERE b.tenant_id=NEW.tenant_id AND b.run_id=NEW.created_by_run_id AND b.case_id=NEW.case_id
        AND b.store_id=NEW.store_id AND b.expires_at>clock_timestamp()
        AND ((task.child_case_id=NEW.case_id AND task.inventory_demand_id=ANY(ARRAY[NEW.source_demand_id,previous_demand_id]) AND task.acting_for_actor_id::text=NEW.created_by
        AND task.expires_at>clock_timestamp() AND w.kind='derived_task'
        AND w.subject_id=NEW.case_id AND w.source_id=task.task_id) OR (
    w.kind IN ('scheduled','source_receipt') AND w.subject_id=NEW.case_id
    AND (app.accepted_inventory_task_target(NEW.tenant_id,NEW.store_id,NEW.case_id,NEW.source_demand_id,NEW.created_by_run_id)
      OR (previous_demand_id IS NOT NULL AND app.accepted_inventory_task_target(NEW.tenant_id,NEW.store_id,NEW.case_id,previous_demand_id,NEW.created_by_run_id)))))
        AND w.acting_for_actor_id::text=NEW.created_by AND w.acting_for_role=app.current_actor_role()
        AND w.expires_at>clock_timestamp())
    OR NOT EXISTS(SELECT 1 FROM proactive_service_principals p WHERE p.tenant_id=NEW.tenant_id
      AND p.active AND run.runtime_identity->>'actor_id'=p.principal_id::text
      AND run.runtime_identity->>'actor_role'='platform_service_account'
      AND run.runtime_identity->>'auth_type'='platform_service_account'
      AND run.runtime_identity->'authority_context'->>'service_credential_version'=p.credential_version
      AND run.runtime_identity->'authority_context'->>'service_revocation_epoch'=p.revocation_epoch::text) THEN
    RAISE EXCEPTION 'inventory assignment requires its exact current service lease' USING ERRCODE='42501';
  END IF;
  FOR v IN SELECT * FROM (
    SELECT DISTINCT ON (scope_kind,store_id,feature_id) * FROM delegation_policy_versions
      WHERE tenant_id=NEW.tenant_id AND effective_from<=clock_timestamp()
      ORDER BY scope_kind,store_id,feature_id,version DESC
    ) current WHERE (store_id IS NULL OR store_id=NEW.store_id)
      AND (feature_id IS NULL OR feature_id='F07')
      AND (expires_at IS NULL OR expires_at>clock_timestamp()) LOOP
    refs:=array_append(refs,'delegation-policy:'||v.policy_id::text||':v'||v.version::text);
    IF action=ANY(v.forbidden_actions) THEN
      RAISE EXCEPTION 'inventory assignment is currently prohibited' USING ERRCODE='42501';
    END IF;
    IF action=ANY(v.allowed_a0_actions) THEN granted:=true; END IF;
  END LOOP;
  IF NOT granted OR NOT (refs @> NEW.delegation_policy_refs AND refs <@ NEW.delegation_policy_refs)
    OR EXISTS(SELECT 1 FROM (SELECT forbidden_actions FROM delegation_policy_revocations
      WHERE tenant_id=NEW.tenant_id ORDER BY revocation_epoch DESC LIMIT 1) overlay
      WHERE action=ANY(overlay.forbidden_actions)) THEN
    RAISE EXCEPTION 'inventory assignment requires all current delegation evidence' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $function$
;

CREATE OR REPLACE FUNCTION app.require_inventory_reallocation_evidence()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'app'
AS $function$
DECLARE x inventory_pending_reallocations; a manager_demand_allocations; original manager_demand_allocations;
  received numeric; released numeric; active_pending numeric; previous_id uuid;
BEGIN
  IF TG_TABLE_NAME='inventory_pending_reallocations' THEN previous_id:=NEW.previous_allocation_id; END IF;
  FOR x IN SELECT * FROM inventory_pending_reallocations WHERE tenant_id=NEW.tenant_id
    AND allocation_id IN (NEW.allocation_id,previous_id) LOOP
  SELECT * INTO a FROM manager_demand_allocations WHERE tenant_id=x.tenant_id AND allocation_id=x.allocation_id;
  SELECT * INTO original FROM manager_demand_allocations WHERE tenant_id=x.tenant_id AND allocation_id=x.source_allocation_id;
  SELECT coalesce(sum(received_quantity),0),coalesce(sum(released_quantity),0) INTO received,released
    FROM inventory_reallocation_settlements WHERE tenant_id=x.tenant_id AND reallocation_id=x.id;
  released:=released+coalesce((SELECT sum(y.canonical_quantity) FROM inventory_pending_reallocations y
    WHERE y.tenant_id=x.tenant_id AND y.previous_allocation_id=x.allocation_id),0);
  SELECT coalesce(sum(c.quantity-c.received-c.released),0) INTO active_pending
    FROM inventory_pending_reallocations y JOIN manager_demand_allocations c
      ON c.tenant_id=y.tenant_id AND c.allocation_id=y.allocation_id
    WHERE y.tenant_id=x.tenant_id AND y.source_allocation_id=x.source_allocation_id;
  IF a.quantity<>x.canonical_quantity OR a.received<>received OR a.released<>released
    OR original.received<x.source_received_before
    OR original.released<x.canonical_quantity-x.source_unallocated_before+x.source_released_before
    OR active_pending+original.quantity-original.received-original.released
      >app.inventory_source_remaining(x.tenant_id,x.store_id,x.source_allocation_id) THEN
    RAISE EXCEPTION 'reallocated counters require their conserved source journals' USING ERRCODE='23514';
  END IF;
  END LOOP;
  RETURN NULL;
END $function$
;

-- Validate both ends even when a direct INSERT did not update the previous row.
CREATE CONSTRAINT TRIGGER inventory_reallocation_lineage_evidence
  AFTER INSERT ON inventory_pending_reallocations DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.require_inventory_reallocation_evidence();
