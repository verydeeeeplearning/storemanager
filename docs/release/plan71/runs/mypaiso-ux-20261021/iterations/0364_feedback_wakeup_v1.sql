-- A user can release their Task's optional artifact-feedback wait by changing
-- its interaction mode. Preserve the installed guards for every other wakeup.
DO $$
DECLARE
  installed text;
  anchor text := 'OR EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t';
BEGIN
  SELECT replace(pg_get_functiondef('app.require_wakeup_commitment_binding()'::regprocedure),chr(13),'')
    INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'Task interaction wakeup guard differs from the installed contract';
  END IF;
  EXECUTE replace(installed,anchor,$guard$
    OR (NEW.reason_code='optional_feedback_released'
      AND NEW.source_ref ~ '^manager-interaction:[0-9a-f-]{36}$'
      AND NEW.created_at=c.updated_at
      AND NEW.due_at=NEW.created_at+interval '1 minute'
      AND c.evidence_refs @> ARRAY[NEW.source_ref]
      AND EXISTS (
        SELECT 1 FROM agent_store f
        JOIN agent_store i ON i.tenant_id=f.tenant_id
          AND i.namespace=ARRAY['manager_task_interaction',s.accepted_by::text]
          AND i.key=c.case_id::text
        JOIN agent_manager_case_notes n ON n.tenant_id=f.tenant_id AND n.note_id::text=f.key
        JOIN agent_manager_case_tool_receipts t ON t.tenant_id=n.tenant_id
          AND t.receipt_id=n.receipt_id AND t.case_id=n.case_id AND t.store_id=n.store_id
        JOIN graph_runs r ON r.tenant_id=t.tenant_id AND r.run_id=t.run_id
        WHERE f.tenant_id=NEW.tenant_id
          AND f.namespace=ARRAY['manager_task_feedback',s.accepted_by::text]
          AND f.value->>'tenant_id'=NEW.tenant_id::text
          AND f.value->>'case_id'=c.case_id::text AND f.value->>'store_id'=NEW.store_id::text
          AND f.value->>'owner_actor_id'=s.accepted_by::text
          AND i.value->>'tenant_id'=NEW.tenant_id::text
          AND i.value->>'owner_actor_id'=s.accepted_by::text
          AND i.value->>'case_id'=c.case_id::text AND i.value->>'store_id'=NEW.store_id::text
          AND i.value->>'mode'='autonomous' AND i.value->'feedback_artifact_ref'='null'::jsonb
          AND (i.value->>'version')::integer=(f.value->>'interaction_version')::integer+1
          AND (i.value->>'updated_at')::timestamptz=NEW.created_at
          AND (i.value->>'expires_at')::timestamptz>NEW.due_at
          AND (f.value->>'expires_at')::timestamptz>NEW.due_at
          AND n.case_id=c.case_id AND n.store_id=NEW.store_id AND n.owner_actor_id=s.accepted_by
          AND n.kind='question' AND n.expires_at>NEW.due_at
          AND t.action='ask_owner' AND t.terminal AND t.after_version=c.version-1
          AND t.acting_for_actor_id=s.accepted_by AND t.acting_for_role=app.current_actor_role()
          AND t.expires_at>NEW.due_at
          AND r.status IN ('completed','cancelled','failed','policy_denied','timed_out')))
    OR EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t
  $guard$);
END $$;
