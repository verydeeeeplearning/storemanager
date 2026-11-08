-- Purpose survives shorter-lived artifact metadata; immutable notes retain this tag.
ALTER TABLE agent_manager_case_notes ADD COLUMN question_purpose text NOT NULL DEFAULT 'facts';
ALTER TABLE agent_manager_case_notes ADD CONSTRAINT manager_note_question_purpose
  CHECK (question_purpose IN ('facts','feedback') AND (kind='question' OR question_purpose='facts'));

-- Preserve every installed guard. An exact mode command releases only its durable optional wait.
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
        SELECT 1 FROM agent_store command
        JOIN agent_store i ON i.tenant_id=command.tenant_id
          AND i.namespace=ARRAY['manager_task_interaction',s.accepted_by::text]
          AND i.key=c.case_id::text
        WHERE command.tenant_id=NEW.tenant_id
          AND command.namespace=ARRAY['manager_task_interaction_receipts',s.accepted_by::text]
          AND command.value->>'owner_actor_id'=s.accepted_by::text
          AND command.value->>'store_id'=NEW.store_id::text
          AND command.value->>'resume_ref'=NEW.source_ref
          AND command.value->'response'=i.value
          AND command.value->'before'->>'tenant_id'=NEW.tenant_id::text
          AND command.value->'before'->>'owner_actor_id'=s.accepted_by::text
          AND command.value->'before'->>'case_id'=c.case_id::text
          AND command.value->'before'->>'store_id'=NEW.store_id::text
          AND command.value->'before'->>'mode'='collaborative'
          AND command.value->'before'->>'feedback_artifact_ref' IS NOT NULL
          AND (command.value->'before'->>'feedback_case_version')::integer=c.version-1
          AND c.evidence_refs @> ARRAY['manager-agent-case-question:'||
              (command.value->'before'->>'feedback_note_id')]
          AND i.value->>'tenant_id'=NEW.tenant_id::text
          AND i.value->>'owner_actor_id'=s.accepted_by::text
          AND i.value->>'case_id'=c.case_id::text AND i.value->>'store_id'=NEW.store_id::text
          AND i.value->>'mode'='autonomous'
          AND i.value->'feedback_artifact_ref'='null'::jsonb
          AND i.value->'feedback_note_id'='null'::jsonb
          AND i.value->'feedback_case_version'='null'::jsonb
          AND (i.value->>'version')::integer=(command.value->'before'->>'version')::integer+1
          AND (i.value->>'updated_at')::timestamptz=NEW.created_at
          AND (i.value->>'expires_at')::timestamptz>NEW.due_at))
    OR EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t
  $guard$);
END $$;
