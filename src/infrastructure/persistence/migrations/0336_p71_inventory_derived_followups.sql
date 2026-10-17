-- Reuse the derived task's retained objective for each committed inventory recheck.
ALTER TABLE agent_manager_case_run_bindings ADD COLUMN derived_occurrence_key text
  CHECK(derived_occurrence_key IS NULL OR (derived_task_id IS NOT NULL
    AND length(btrim(derived_occurrence_key)) BETWEEN 1 AND 200));
DROP INDEX case_run_binding_derived_once;
CREATE UNIQUE INDEX case_run_binding_derived_occurrence
  ON agent_manager_case_run_bindings(tenant_id,derived_task_id,coalesce(derived_occurrence_key,'once'))
  WHERE derived_task_id IS NOT NULL;

DO $$
DECLARE installed text; anchor text;
BEGIN
  SELECT pg_get_functiondef('app.require_wakeup_commitment_binding()'::regprocedure) INTO installed;
  anchor:='IF NEW.purpose=''case_agent_followup'' THEN';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'inventory derived promise guard differs';
  END IF;
  EXECUTE replace(installed,anchor,$guard$
  IF NEW.purpose='case_agent_followup' AND EXISTS(SELECT 1 FROM agent_manager_derived_tasks d
    WHERE d.tenant_id=NEW.tenant_id AND d.child_case_id=NEW.subject_id
      AND d.feature_id='F07' AND d.inventory_demand_id IS NOT NULL) THEN
    IF NEW.subject_kind<>'manager_case' OR NEW.recurrence_seconds IS NOT NULL
      OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
      OR NOT EXISTS(SELECT 1 FROM agent_manager_derived_tasks d JOIN manager_cases c
        ON c.tenant_id=d.tenant_id AND c.case_id=d.child_case_id AND c.store_id=d.store_id
        JOIN agent_manager_case_tool_receipts t ON t.tenant_id=c.tenant_id AND t.case_id=c.case_id
        WHERE d.tenant_id=NEW.tenant_id AND d.child_case_id=NEW.subject_id AND d.store_id=NEW.store_id
          AND d.expires_at>clock_timestamp() AND d.expires_at>NEW.due_at
          AND d.acting_for_actor_id::text=NEW.created_by AND NEW.created_by=app.current_actor_id()
          AND d.acting_for_role=app.current_actor_role() AND c.owner_kind='agent'
          AND c.source_type='manager_derived_task' AND c.source_ref='derived-task:'||d.task_id::text
          AND c.lifecycle='monitoring' AND c.next_check_at=NEW.due_at
          AND t.action='schedule_check' AND t.after_version=c.version
          AND t.acting_for_actor_id=d.acting_for_actor_id AND t.acting_for_role=d.acting_for_role
          AND NEW.source_ref='manager-agent-tool:'||t.receipt_id::text)
      OR (NEW.supersedes_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments p
        WHERE p.tenant_id=NEW.tenant_id AND p.commitment_id=NEW.supersedes_id
          AND p.subject_id=NEW.subject_id AND p.purpose=NEW.purpose AND p.status='superseded')) THEN
      RAISE EXCEPTION 'inventory derived followup requires its exact retained scheduling receipt'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.purpose='case_agent_followup' THEN
  $guard$);

  SELECT pg_get_functiondef('app.require_derived_task_wakeup()'::regprocedure) INTO installed;
  anchor:='OR NEW.occurrence_key IS DISTINCT FROM ''once''';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'derived wake occurrence guard differs';
  END IF;
  EXECUTE replace(installed,anchor,$guard$
    OR (NEW.occurrence_key IS DISTINCT FROM 'once' AND NOT EXISTS(
      SELECT 1 FROM agent_wakeup_commitments p WHERE p.tenant_id=NEW.tenant_id
        AND NEW.occurrence_key='followup:'||p.commitment_id::text
        AND p.subject_kind='manager_case' AND p.subject_id=NEW.subject_id AND p.store_id=NEW.store_id
        AND p.purpose='case_agent_followup' AND p.status='active' AND p.due_at<=NEW.prepared_at
        AND p.created_by=NEW.acting_for_actor_id::text AND case_row.next_check_at=p.due_at
        AND task.feature_id='F07' AND task.inventory_demand_id IS NOT NULL))
  $guard$);

  SELECT pg_get_functiondef('app.require_derived_run_binding()'::regprocedure) INTO installed;
  anchor:='OR wake_row.source_id IS DISTINCT FROM NEW.derived_task_id';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'derived occurrence binding guard differs';
  END IF;
  EXECUTE replace(installed,anchor,anchor||'
    OR wake_row.occurrence_key IS DISTINCT FROM coalesce(NEW.derived_occurrence_key,''once'')');
END $$;
