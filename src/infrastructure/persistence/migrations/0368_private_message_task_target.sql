-- Target IDs are tombstone references; use always resolves the currently retained private work.
ALTER TABLE agent_conversation_messages ADD COLUMN target_case_id uuid;
ALTER TABLE agent_conversation_messages ADD COLUMN target_case_version integer;
ALTER TABLE agent_conversation_messages ADD COLUMN target_interaction_version integer;
ALTER TABLE agent_conversation_messages ADD CONSTRAINT manager_message_task_target_shape CHECK(
  (target_case_id IS NULL AND target_case_version IS NULL AND target_interaction_version IS NULL)
  OR (role='user' AND target_case_id IS NOT NULL AND target_case_version>0
      AND target_case_version IS NOT NULL AND target_interaction_version IS NOT NULL
      AND target_interaction_version>=0));

CREATE OR REPLACE FUNCTION app.manager_message_task_target(p_tenant uuid,p_conversation uuid,p_case uuid)
RETURNS TABLE(store_id uuid,case_version integer,interaction_version integer)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT c.store_id,c.version,COALESCE((i.value->>'version')::integer,0)
  FROM manager_cases c
  JOIN LATERAL app.manager_task_origin(c.tenant_id,c.store_id,c.case_id,
    app.current_actor_id()::uuid) o ON true
  JOIN agent_conversation_messages m ON m.tenant_id=c.tenant_id
    AND m.message_id=o.source_message_id AND m.conversation_id=p_conversation AND m.role='user'
  LEFT JOIN agent_store i ON i.tenant_id=c.tenant_id
    AND i.namespace=ARRAY['manager_task_interaction',app.current_actor_id()]
    AND i.key=c.case_id::text AND (i.value->>'expires_at')::timestamptz>clock_timestamp()
  WHERE c.tenant_id=p_tenant AND c.case_id=p_case AND c.kind='task'
    AND p_tenant=app.current_tenant_id() AND app.manager_conversation_owner(p_tenant,p_conversation)
    AND EXISTS(SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=p_tenant
      AND s.conversation_id=p_conversation AND s.store_id=c.store_id)
    AND (i.tenant_id IS NULL OR (i.value->>'tenant_id'=p_tenant::text
      AND i.value->>'case_id'=c.case_id::text AND i.value->>'store_id'=c.store_id::text
      AND i.value->>'owner_actor_id'=app.current_actor_id()))
$$;

CREATE OR REPLACE FUNCTION app.freeze_manager_message_task_target() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE target record;
BEGIN
  IF NEW.target_case_id IS NULL THEN
    IF NEW.target_case_version IS NOT NULL OR NEW.target_interaction_version IS NOT NULL THEN
      RAISE EXCEPTION 'Task versions require their exact message target' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  SELECT * INTO target FROM app.manager_message_task_target(
    NEW.tenant_id,NEW.conversation_id,NEW.target_case_id);
  IF NOT FOUND OR NEW.role<>'user'
    OR (NEW.selected_store_id IS NOT NULL AND NEW.selected_store_id<>target.store_id) THEN
    RAISE EXCEPTION 'message Task target is outside its retained private conversation' USING ERRCODE='42501';
  END IF;
  NEW.selected_store_id:=target.store_id;
  NEW.target_case_version:=target.case_version;
  NEW.target_interaction_version:=target.interaction_version;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.manager_message_task_target(uuid,uuid,uuid),
  app.freeze_manager_message_task_target() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.manager_message_task_target(uuid,uuid,uuid),
  app.freeze_manager_message_task_target() TO app;
CREATE TRIGGER manager_message_task_target BEFORE INSERT ON agent_conversation_messages
  FOR EACH ROW EXECUTE FUNCTION app.freeze_manager_message_task_target();

CREATE OR REPLACE FUNCTION app.reject_targeted_message_intake() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF EXISTS(SELECT 1 FROM agent_conversation_messages m WHERE m.tenant_id=NEW.tenant_id
      AND m.message_id=NEW.source_message_tombstone_id AND m.target_case_id IS NOT NULL) THEN
    RAISE EXCEPTION 'a targeted Task instruction cannot open new work' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.reject_targeted_message_intake() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.reject_targeted_message_intake() TO app;
CREATE TRIGGER manager_message_targeted_intake BEFORE INSERT ON agent_accepted_intent_snapshots
  FOR EACH ROW EXECUTE FUNCTION app.reject_targeted_message_intake();
