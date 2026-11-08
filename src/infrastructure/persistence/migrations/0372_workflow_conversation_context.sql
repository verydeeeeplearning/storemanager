-- Workflow editing and trusted execution carry separate, immutable message context.
ALTER TABLE agent_conversation_messages
  ADD COLUMN selected_workflow_id uuid,
  ADD COLUMN expected_workflow_revision integer,
  ADD COLUMN workflow_run_id uuid;
ALTER TABLE agent_conversation_messages ADD CONSTRAINT workflow_message_selection_shape CHECK(
  (selected_workflow_id IS NULL AND expected_workflow_revision IS NULL AND workflow_run_id IS NULL)
  OR (selected_workflow_id IS NOT NULL AND expected_workflow_revision IS NOT NULL
    AND expected_workflow_revision>0 AND selected_store_id IS NOT NULL
    AND target_case_id IS NULL AND role='user'));
ALTER TABLE agent_conversation_messages ADD CONSTRAINT workflow_message_definition_binding
  FOREIGN KEY(tenant_id,selected_store_id,selected_workflow_id,expected_workflow_revision)
  REFERENCES store_workflow_revisions(tenant_id,store_id,workflow_id,revision);
ALTER TABLE agent_conversation_messages ADD CONSTRAINT workflow_message_run_binding
  FOREIGN KEY(tenant_id,selected_store_id,workflow_run_id)
  REFERENCES store_workflow_runs(tenant_id,store_id,run_id);

CREATE OR REPLACE FUNCTION app.freeze_workflow_message_context() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE current_revision integer;
BEGIN
  IF NEW.selected_workflow_id IS NULL THEN RETURN NEW; END IF;
  IF NOT app.manager_repository_scope_allowed(NEW.tenant_id,NEW.selected_store_id)
    OR NOT app.manager_conversation_owner(NEW.tenant_id,NEW.conversation_id)
    OR NOT EXISTS(SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=NEW.tenant_id
      AND s.conversation_id=NEW.conversation_id AND s.store_id=NEW.selected_store_id) THEN
    RAISE EXCEPTION 'workflow message is outside its current private scope' USING ERRCODE='42501';
  END IF;
  IF NEW.workflow_run_id IS NULL THEN
    SELECT draft_revision INTO current_revision FROM store_workflows
      WHERE tenant_id=NEW.tenant_id AND store_id=NEW.selected_store_id
        AND workflow_id=NEW.selected_workflow_id FOR SHARE;
    IF NOT FOUND OR current_revision<>NEW.expected_workflow_revision THEN
      RAISE EXCEPTION 'workflow draft revision changed' USING ERRCODE='23514';
    END IF;
  ELSIF NOT EXISTS(SELECT 1 FROM store_workflow_runs r
      WHERE r.tenant_id=NEW.tenant_id AND r.store_id=NEW.selected_store_id
        AND r.run_id=NEW.workflow_run_id AND r.workflow_id=NEW.selected_workflow_id
        AND r.revision=NEW.expected_workflow_revision
        AND r.requested_by::text=app.current_actor_id() AND r.status='queued') THEN
    RAISE EXCEPTION 'workflow execution message differs from its immutable run' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.freeze_workflow_message_context() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.freeze_workflow_message_context() TO app;
CREATE TRIGGER workflow_message_context BEFORE INSERT ON agent_conversation_messages
  FOR EACH ROW EXECUTE FUNCTION app.freeze_workflow_message_context();

CREATE OR REPLACE FUNCTION app.reject_workflow_authoring_task_intake() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF EXISTS(SELECT 1 FROM agent_conversation_messages m WHERE m.tenant_id=NEW.tenant_id
    AND m.message_id=NEW.source_message_tombstone_id AND m.selected_workflow_id IS NOT NULL
    AND m.workflow_run_id IS NULL) THEN
    RAISE EXCEPTION 'workflow editing cannot open unrelated operational work' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.reject_workflow_authoring_task_intake() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.reject_workflow_authoring_task_intake() TO app;
CREATE TRIGGER workflow_authoring_task_intake BEFORE INSERT ON agent_accepted_intent_snapshots
  FOR EACH ROW EXECUTE FUNCTION app.reject_workflow_authoring_task_intake();
