-- Accepted F07 work can carry the same concrete inventory objective as derived work.
DO $$
DECLARE installed text; anchor text:='''completion_conditions'',''business_date'']';
BEGIN
  SELECT pg_get_functiondef('app.require_agent_intent_revision_binding()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'inventory declaration field guard differs';
  END IF;
  EXECUTE replace(installed,anchor,'''completion_conditions'',''business_date'',''inventory_demand_id'']');
END $$;

CREATE OR REPLACE FUNCTION app.require_accepted_inventory_objective_revision() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE body jsonb:=NEW.payload->'payload'; args jsonb:=body->'tool_arguments';
  declaration jsonb:=args->'autonomous_declaration'; goal jsonb:=args->'inventory_objective';
BEGIN
  IF declaration->>'inventory_demand_id' IS NULL AND goal IS NULL THEN RETURN NEW; END IF;
  IF NOT coalesce(body->>'feature_id'='F07' AND declaration->>'kind'='task'
      AND declaration->'completion_conditions'='[]'::jsonb AND jsonb_typeof(goal)='object'
      AND goal-ARRAY['inventory_demand_id','inventory_target_quantity','inventory_received_at_open']='{}'::jsonb
      AND goal->>'inventory_demand_id'=declaration->>'inventory_demand_id'
      AND body->'completion_contract'->'required_facts'='["inventory_target_received"]'::jsonb
      AND body->'completion_contract'->'human_attestation_required'='false'::jsonb
      AND body->'completion_contract'->'required_internal_writes'='[]'::jsonb
      AND body->'completion_contract'->'required_external_receipts'='[]'::jsonb
      AND body->'completion_contract'->'required_approvals'='[]'::jsonb,false) THEN
    RAISE EXCEPTION 'inventory declaration requires a bounded ledger objective' USING ERRCODE='42501';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text||':demand:'||(goal->>'inventory_demand_id')::uuid::text,0));
  IF NOT EXISTS(SELECT 1 FROM manager_demands d JOIN inventory_demand_specs s
      ON s.tenant_id=d.tenant_id AND s.store_id=d.store_id AND s.demand_id=d.demand_id
      WHERE d.tenant_id=NEW.tenant_id AND d.store_id=(body->'scope'->>'store_id')::uuid
        AND d.demand_id=(goal->>'inventory_demand_id')::uuid
        AND d.quantity=(goal->>'inventory_target_quantity')::numeric
        AND d.quantity>(goal->>'inventory_received_at_open')::numeric
        AND (goal->>'inventory_received_at_open')::numeric>=0
        AND coalesce((SELECT sum(received) FROM manager_demand_allocations a
          WHERE a.tenant_id=d.tenant_id AND a.demand_id=d.demand_id),0)
          =(goal->>'inventory_received_at_open')::numeric) THEN
    RAISE EXCEPTION 'accepted inventory objective differs from the current store ledger' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER accepted_inventory_objective_revision BEFORE INSERT ON agent_intent_revisions
  FOR EACH ROW EXECUTE FUNCTION app.require_accepted_inventory_objective_revision();
REVOKE ALL ON FUNCTION app.require_accepted_inventory_objective_revision() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_accepted_inventory_objective_revision() TO app;

CREATE OR REPLACE FUNCTION app.accepted_inventory_task_target(
  p_tenant uuid,p_store uuid,p_case uuid,p_demand uuid,p_run uuid) RETURNS boolean
LANGUAGE sql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT EXISTS(SELECT 1 FROM agent_manager_case_run_bindings b
    JOIN agent_accepted_intent_snapshots s ON s.tenant_id=b.tenant_id AND s.snapshot_id=b.accepted_snapshot_id
    JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
      AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id
    JOIN manager_demands d ON d.tenant_id=s.tenant_id AND d.store_id=s.store_id AND d.demand_id=p_demand
    WHERE b.tenant_id=p_tenant AND b.store_id=p_store AND b.case_id=p_case AND b.run_id=p_run
      AND b.expires_at>clock_timestamp() AND s.case_id=p_case AND s.store_id=p_store
      AND s.accepted_by::text=app.current_actor_id() AND s.expires_at>clock_timestamp()
      AND s.producer_kind='agent' AND s.payload->'reviewed_payload'->>'feature_id'='F07'
      AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'kind'='task'
      AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'inventory_demand_id'=p_demand::text
      AND s.payload->'reviewed_payload'->'tool_arguments'->'inventory_objective'->>'inventory_demand_id'=p_demand::text
      AND (s.payload->'reviewed_payload'->'tool_arguments'->'inventory_objective'->>'inventory_target_quantity')::numeric=d.quantity)
$$;
REVOKE ALL ON FUNCTION app.accepted_inventory_task_target(uuid,uuid,uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.accepted_inventory_task_target(uuid,uuid,uuid,uuid,uuid) TO app;

DO $$
DECLARE installed text;
  case_anchor text:='AND c.source_type=''manager_derived_task''';
  join_anchor text:='JOIN agent_manager_derived_tasks task';
  target_anchor text:='AND task.child_case_id=NEW.case_id AND task.inventory_demand_id=NEW.demand_id AND task.acting_for_actor_id::text=NEW.created_by
        AND task.expires_at>clock_timestamp() AND w.kind=''derived_task''
        AND w.subject_id=NEW.case_id AND w.source_id=task.task_id';
BEGIN
  SELECT pg_get_functiondef('app.require_inventory_apportionment_authority()'::regprocedure) INTO installed;
  -- The official runner preserves CRLF; test fixture text reads use LF.
  installed:=replace(installed,chr(13),'');
  IF (length(installed)-length(replace(installed,case_anchor,'')))/length(case_anchor)<>1
    OR (length(installed)-length(replace(installed,join_anchor,'')))/length(join_anchor)<>1
    OR (length(installed)-length(replace(installed,target_anchor,'')))/length(target_anchor)<>1 THEN
    RAISE EXCEPTION 'accepted inventory authority differs from its expected installed guards';
  END IF;
  installed:=replace(installed,case_anchor,'AND c.source_type IN (''manager_derived_task'',''manager_intent'')');
  installed:=replace(installed,join_anchor,'LEFT JOIN agent_manager_derived_tasks task');
  installed:=replace(installed,target_anchor,'AND (('||substr(target_anchor,5)||') OR (
    w.kind IN (''scheduled'',''source_receipt'') AND w.subject_id=NEW.case_id
    AND app.accepted_inventory_task_target(NEW.tenant_id,NEW.store_id,NEW.case_id,NEW.demand_id,NEW.created_by_run_id)))');
  EXECUTE installed;

  SELECT pg_get_functiondef('app.require_manager_agent_case_tool_receipt()'::regprocedure) INTO installed;
  installed:=replace(installed,chr(13),'');
  IF (length(installed)-length(replace(installed,case_anchor,'')))/length(case_anchor)<>1 THEN
    RAISE EXCEPTION 'inventory result receipt source guard differs';
  END IF;
  EXECUTE replace(installed,case_anchor,'AND c.source_type IN (''manager_derived_task'',''manager_intent'')');
END $$;

CREATE OR REPLACE FUNCTION app.require_accepted_inventory_completion() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE goal jsonb; target uuid;
BEGIN
  IF NEW.action<>'complete_case' THEN RETURN NEW; END IF;
  SELECT s.payload->'reviewed_payload'->'tool_arguments'->'inventory_objective' INTO goal
    FROM agent_accepted_intent_snapshots s JOIN manager_cases c
    ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id
    WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.case_id AND c.feature_id='F07'
      AND c.source_type='manager_intent';
  IF goal IS NULL THEN RETURN NEW; END IF;
  target:=(goal->>'inventory_demand_id')::uuid;
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text||':demand:'||target::text,0));
  IF NOT app.accepted_inventory_task_target(NEW.tenant_id,NEW.store_id,NEW.case_id,target,NEW.run_id)
    OR coalesce((SELECT sum(received) FROM manager_demand_allocations
      WHERE tenant_id=NEW.tenant_id AND demand_id=target),0)<(goal->>'inventory_target_quantity')::numeric THEN
    RAISE EXCEPTION 'accepted inventory objective has not been fulfilled' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER accepted_inventory_completion BEFORE INSERT ON agent_manager_case_tool_receipts
  FOR EACH ROW EXECUTE FUNCTION app.require_accepted_inventory_completion();
REVOKE ALL ON FUNCTION app.require_accepted_inventory_completion() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_accepted_inventory_completion() TO app;
