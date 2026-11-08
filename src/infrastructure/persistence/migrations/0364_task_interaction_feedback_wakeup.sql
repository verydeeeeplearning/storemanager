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
          AND EXISTS(SELECT 1 FROM manager_case_events e
            WHERE e.tenant_id=c.tenant_id AND e.case_id=c.case_id
              AND e.event_type='case.feedback_requested'
              AND e.evidence_refs @> ARRAY[
                'manager-agent-case-question:'||(command.value->'before'->>'feedback_note_id'),
                'manager-feedback-wait:'||(command.value->'before'->>'feedback_case_version'),
                'manager-interaction-version:'||(command.value->'before'->>'version'),
                command.value->'before'->>'feedback_artifact_ref'])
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

-- Keep existing facts/receipt checks; distinguish only the new typed feedback.
DO $$
DECLARE
  installed text;
  anchor text;
BEGIN
  SELECT replace(pg_get_functiondef('app.require_manager_agent_case_note()'::regprocedure),chr(13),'')
    INTO installed;
  anchor := 'AND r.action=CASE NEW.kind WHEN ''result'' THEN ''record_result'' ELSE ''ask_owner'' END';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'private note binding differs from the installed contract';
  END IF;
  EXECUTE replace(installed,anchor,anchor || $guard$
    AND (NEW.kind<>'question' OR r.result_case->'next_user_action'->>'kind'=
      CASE NEW.question_purpose WHEN 'feedback' THEN 'PROVIDE_FEEDBACK' ELSE 'PROVIDE_FACTS' END)
  $guard$);

  SELECT replace(pg_get_functiondef('app.require_manager_question_reply()'::regprocedure),chr(13),'')
    INTO installed;
  anchor := 'c.next_user_action->>''kind''=''PROVIDE_FACTS''';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'private answer binding differs from the installed contract';
  END IF;
  EXECUTE replace(installed,anchor,$guard$
    c.next_user_action->>'kind'=CASE n.question_purpose
      WHEN 'feedback' THEN 'PROVIDE_FEEDBACK' ELSE 'PROVIDE_FACTS' END
  $guard$);
END $$;

-- A retained business event proves why a Case is waiting even after the
-- shorter-lived question/artifact body has expired. Preferences alone never do.
CREATE OR REPLACE FUNCTION app.require_manager_feedback_event() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(
    SELECT 1 FROM agent_manager_case_tool_receipts t
    JOIN agent_manager_case_notes n ON n.tenant_id=t.tenant_id AND n.receipt_id=t.receipt_id
    JOIN manager_cases c ON c.tenant_id=t.tenant_id AND c.case_id=t.case_id AND c.store_id=t.store_id
    JOIN agent_store i ON i.tenant_id=t.tenant_id
      AND i.namespace=ARRAY['manager_task_interaction',t.acting_for_actor_id::text]
      AND i.key=c.case_id::text
    JOIN graph_runs r ON r.tenant_id=t.tenant_id AND r.run_id=t.run_id
    WHERE t.tenant_id=NEW.tenant_id AND t.receipt_id=NEW.event_id AND t.case_id=NEW.case_id
      AND t.store_id=NEW.store_id AND t.action='ask_owner' AND t.terminal
      AND t.after_version=c.version AND c.lifecycle='needs_takeover' AND c.owner_kind='agent'
      AND c.next_user_action->>'kind'='PROVIDE_FEEDBACK'
      AND n.kind='question' AND n.question_purpose='feedback'
      AND n.case_id=c.case_id AND n.store_id=c.store_id AND n.owner_actor_id=t.acting_for_actor_id
      AND NEW.actor_type='platform_service_account' AND NEW.source_type='manager_agent'
      AND NEW.actor_ref=r.runtime_identity->>'actor_id'
      AND NEW.source_ref='manager-run:'||t.run_id::text AND NEW.occurred_at=t.created_at
      AND NEW.evidence_refs @> ARRAY[t.result_ref,'manager-feedback-wait:'||c.version::text,
          'manager-interaction-version:'||(i.value->>'version'),i.value->>'feedback_artifact_ref']
      AND i.value->>'mode'='collaborative' AND i.value->>'case_id'=c.case_id::text
      AND i.value->>'store_id'=c.store_id::text
      AND i.value->>'owner_actor_id'=t.acting_for_actor_id::text
      AND i.value->>'feedback_note_id'=n.note_id::text
      AND (i.value->>'feedback_case_version')::integer=c.version
      AND c.evidence_refs @> ARRAY[t.result_ref,i.value->>'feedback_artifact_ref']) THEN
    RAISE EXCEPTION 'feedback wait has no exact typed native receipt and Task binding' USING ERRCODE='42501';
  END IF;
  RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION app.require_manager_feedback_event() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_manager_feedback_event() TO app;
CREATE CONSTRAINT TRIGGER manager_feedback_event_binding AFTER INSERT ON manager_case_events
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.event_type='case.feedback_requested')
  EXECUTE FUNCTION app.require_manager_feedback_event();
CREATE TRIGGER manager_feedback_event_immutable BEFORE UPDATE ON manager_case_events
  FOR EACH ROW WHEN (OLD.event_type='case.feedback_requested' OR NEW.event_type='case.feedback_requested')
  EXECUTE FUNCTION app.immutable_manager_agent_case_record();
