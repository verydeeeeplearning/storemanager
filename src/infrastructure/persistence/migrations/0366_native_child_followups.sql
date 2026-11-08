-- A followup repeats execution of one Case; it never creates another business round.
-- Wake idempotency remains unique per round/Case/occurrence and bindings remain unique per run.
DROP INDEX case_run_binding_round_once;

CREATE OR REPLACE FUNCTION app.manager_native_round_target(p_tenant uuid,p_case uuid)
RETURNS TABLE(accepted_by uuid,acting_for_role text,round_id uuid,responsibility_id uuid)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'round discovery is tenant-worker metadata only' USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT o.acting_for_actor_id,o.acting_for_role,o.round_id,o.responsibility_id
  FROM agent_manager_native_rounds o JOIN agent_manager_native_responsibilities n
    ON n.tenant_id=o.tenant_id AND n.responsibility_id=o.responsibility_id
  JOIN manager_cases c ON c.tenant_id=o.tenant_id AND c.case_id=o.child_case_id
    AND c.store_id=o.store_id
  WHERE o.tenant_id=p_tenant AND o.child_case_id=p_case
    AND n.state='active' AND n.stop_epoch=o.stop_epoch AND n.store_id=o.store_id
    AND n.accepted_by=o.acting_for_actor_id AND n.acting_for_role=o.acting_for_role
    AND LEAST(n.expires_at,o.expires_at)>clock_timestamp()
    AND c.source_type='manager_native_round' AND c.source_ref='native-responsibility-round:'
      ||o.snapshot_id::text||':e'||o.stop_epoch::text||':r'||o.ordinal::text
    AND EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=o.tenant_id
      AND m.user_id=o.acting_for_actor_id::text AND m.role=o.acting_for_role AND m.status='active'
      AND (m.role IN ('owner','hq_admin') OR m.store_id=o.store_id));
END $$;
REVOKE ALL ON FUNCTION app.manager_native_round_target(uuid,uuid) FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.manager_native_round_target(uuid,uuid) TO app;

-- Keep the installed typed feedback, owner reply and scheduling proofs, now for exact descendants.
DO $$
DECLARE installed text;
  root_join text := 'JOIN agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id AND s.case_id=c.case_id';
  child_join text := $join$
    JOIN LATERAL app.manager_task_origin(c.tenant_id,c.store_id,c.case_id,
      app.current_actor_id()::uuid) origin ON origin.expires_at>NEW.due_at
    JOIN agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id
      AND s.snapshot_id=origin.snapshot_id
      AND (c.source_type<>'manager_native_round' OR EXISTS(
        SELECT 1 FROM agent_manager_native_rounds o JOIN agent_manager_native_responsibilities n
          ON n.tenant_id=o.tenant_id AND n.responsibility_id=o.responsibility_id
        WHERE o.tenant_id=c.tenant_id AND o.child_case_id=c.case_id
          AND n.state='active' AND n.stop_epoch=o.stop_epoch AND n.expires_at>NEW.due_at))
  $join$;
  inventory_branch text := 'IF NEW.purpose=''case_agent_followup'' AND EXISTS';
BEGIN
  SELECT replace(pg_get_functiondef('app.require_wakeup_commitment_binding()'::regprocedure),chr(13),'')
    INTO installed;
  IF (length(installed)-length(replace(installed,root_join,'')))/length(root_join)<>1
    OR (length(installed)-length(replace(installed,inventory_branch,'')))/length(inventory_branch)<>1 THEN
    RAISE EXCEPTION 'child followup differs from the installed scheduling contract';
  END IF;
  installed:=replace(installed,root_join,child_join);
  FOREACH root_join IN ARRAY ARRAY[
    'NEW.source_ref=''manager-agent-accepted-check:''',
    'NEW.source_ref=''manager-agent-accepted-task:''',
    'NEW.source_ref=''manager-inventory-completion-recovery:'''
  ] LOOP
    IF (length(installed)-length(replace(installed,root_join,'')))/length(root_join)<>1 THEN
      RAISE EXCEPTION 'root acceptance proof differs from the installed contract';
    END IF;
    installed:=replace(installed,root_join,'origin.root_case_id=c.case_id AND '||root_join);
  END LOOP;
  -- Proactive inventory's existing contract is retained when there is no private acceptance.
  installed:=replace(installed,inventory_branch,$branch$
    IF NEW.purpose='case_agent_followup' AND NOT EXISTS(
      SELECT 1 FROM app.manager_task_origin(NEW.tenant_id,NEW.store_id,NEW.subject_id,
        app.current_actor_id()::uuid)) AND EXISTS
  $branch$);
  EXECUTE installed;
END $$;

DO $$
DECLARE installed text;
  occurrence text := 'OR NEW.occurrence_key IS DISTINCT FROM ''r''||round_row.ordinal::text';
  claim_guard text := $old$
    OR NOT EXISTS(SELECT 1 FROM agent_wakeup_claims k
      WHERE k.tenant_id=NEW.tenant_id AND k.commitment_id=round_row.commitment_id
        AND k.status='claimed' AND k.lease_until>clock_timestamp())
  $old$;
BEGIN
  SELECT replace(pg_get_functiondef('app.require_native_round_wakeup()'::regprocedure),chr(13),'')
    INTO installed;
  claim_guard:=btrim(claim_guard,E' \n\r');
  IF (length(installed)-length(replace(installed,occurrence,'')))/length(occurrence)<>1
    OR (length(installed)-length(replace(installed,claim_guard,'')))/length(claim_guard)<>1 THEN
    RAISE EXCEPTION 'round followup differs from the installed wake contract';
  END IF;
  installed:=replace(installed,occurrence,$new$
    OR (NEW.occurrence_key IS DISTINCT FROM 'r'||round_row.ordinal::text
      AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments p JOIN agent_wakeup_claims k
        ON k.tenant_id=p.tenant_id AND k.commitment_id=p.commitment_id
        WHERE p.tenant_id=NEW.tenant_id AND p.subject_kind='manager_case'
          AND p.subject_id=NEW.subject_id AND p.store_id=NEW.store_id
          AND p.purpose='case_agent_followup' AND p.status='active'
          AND p.created_by=NEW.acting_for_actor_id::text AND p.due_at=case_row.next_check_at
          AND p.due_at<=clock_timestamp() AND case_row.lifecycle='monitoring'
          AND NEW.occurrence_key='followup:'||p.commitment_id::text
          AND k.status='claimed' AND k.lease_until>clock_timestamp()))
  $new$);
  installed:=replace(installed,claim_guard,$new$
    OR (NEW.occurrence_key='r'||round_row.ordinal::text AND NOT EXISTS(
      SELECT 1 FROM agent_wakeup_claims k WHERE k.tenant_id=NEW.tenant_id
        AND k.commitment_id=round_row.commitment_id
        AND k.status='claimed' AND k.lease_until>clock_timestamp()))
  $new$);
  EXECUTE installed;
END $$;

-- Deferred bundle proof follows the actual occurrence's claim, including a resumed round.
DO $$
DECLARE installed text;
  old_join text := 'k.commitment_id=o.commitment_id';
BEGIN
  SELECT pg_get_functiondef('app.require_native_round_wake_bundle()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,old_join,'')))/length(old_join)<>1 THEN
    RAISE EXCEPTION 'round followup differs from the installed atomic bundle';
  END IF;
  EXECUTE replace(installed,old_join,$new$
    ((NEW.occurrence_key='r'||o.ordinal::text AND k.commitment_id=o.commitment_id)
      OR NEW.occurrence_key='followup:'||k.commitment_id::text)
  $new$);
END $$;
