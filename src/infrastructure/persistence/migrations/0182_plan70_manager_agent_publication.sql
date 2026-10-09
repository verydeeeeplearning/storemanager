-- PLAN70 P3/P11: one immutable answer or store-choice question per accepted message.
CREATE TABLE agent_manager_message_publications (
  tenant_id uuid NOT NULL,
  source_message_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  acting_for_actor_id uuid NOT NULL,
  run_id uuid,
  tool_call_id text NOT NULL CHECK(length(btrim(tool_call_id)) BETWEEN 1 AND 200),
  content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
  result_message_id uuid NOT NULL,
  kind text NOT NULL CHECK(kind IN ('answer','store_selection')),
  producer_run_version bigint,
  producer_lease_owner text,
  created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,source_message_id),
  UNIQUE(tenant_id,result_message_id),
  FOREIGN KEY(tenant_id,conversation_id,source_message_id)
    REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id),
  FOREIGN KEY(tenant_id,conversation_id,result_message_id)
    REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id),
  FOREIGN KEY(tenant_id,conversation_id,acting_for_actor_id)
    REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES agent_manager_wakeups(tenant_id,run_id),
  CHECK((kind='answer')=(run_id IS NOT NULL)),
  CHECK((kind='answer')=(producer_run_version IS NOT NULL AND producer_lease_owner IS NOT NULL))
);
CREATE UNIQUE INDEX manager_agent_publication_call ON agent_manager_message_publications(tenant_id,run_id,tool_call_id)
  WHERE run_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.require_manager_agent_publication()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF TG_OP='UPDATE' THEN
    RAISE EXCEPTION 'manager publication is immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_visible(NEW.tenant_id,NEW.conversation_id)
    OR NOT EXISTS(SELECT 1 FROM agent_conversation_messages m JOIN agent_message_processing p
        ON p.tenant_id=m.tenant_id AND p.message_id=NEW.source_message_id
      JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id
      WHERE m.tenant_id=NEW.tenant_id AND m.message_id=NEW.result_message_id
        AND m.conversation_id=NEW.conversation_id AND m.role='assistant'
        AND m.content_sha256=NEW.content_sha256 AND c.expires_at>clock_timestamp()
        AND p.status='completed' AND p.result_message_id=NEW.result_message_id) THEN
    RAISE EXCEPTION 'manager publication requires its current private committed result' USING ERRCODE='42501';
  END IF;
  IF NEW.kind='answer' AND NOT EXISTS(
    SELECT 1 FROM agent_manager_wakeups w JOIN graph_runs r ON r.tenant_id=w.tenant_id AND r.run_id=w.run_id
    WHERE w.tenant_id=NEW.tenant_id AND w.run_id=NEW.run_id AND w.message_id=NEW.source_message_id
      AND w.acting_for_actor_id=NEW.acting_for_actor_id AND w.expires_at>clock_timestamp()
      AND r.run_version=NEW.producer_run_version AND r.lease_owner=NEW.producer_lease_owner
      AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
      AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
  ) THEN
    RAISE EXCEPTION 'manager answer requires its exact current graph lease' USING ERRCODE='42501';
  END IF;
  IF NEW.kind='store_selection' AND NOT EXISTS(
    SELECT 1 FROM agent_conversation_messages m JOIN agent_conversations c
      ON c.tenant_id=m.tenant_id AND c.conversation_id=m.conversation_id
    WHERE m.tenant_id=NEW.tenant_id AND m.message_id=NEW.source_message_id
      AND m.selected_store_id IS NULL AND c.scope_count>1
      AND NOT EXISTS(SELECT 1 FROM agent_manager_wakeups w
        WHERE w.tenant_id=m.tenant_id AND w.message_id=m.message_id)
  ) THEN
    RAISE EXCEPTION 'store choice question cannot acquire graph or tool authority' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_agent_publication_binding BEFORE INSERT OR UPDATE ON agent_manager_message_publications
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_agent_publication();
ALTER TABLE agent_manager_message_publications ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_message_publications FORCE ROW LEVEL SECURITY;
CREATE POLICY private_manager_agent_publication ON agent_manager_message_publications FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND app.manager_conversation_visible(tenant_id,conversation_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
REVOKE ALL ON agent_manager_message_publications FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_message_publications TO app;
REVOKE ALL ON FUNCTION app.require_manager_agent_publication() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_manager_agent_publication() TO app;
COMMENT ON TABLE agent_manager_message_publications IS
  'PLAN70 no plaintext: answer or scope question + immutable processing result. Purge before private messages and wakeups.';

-- Discovery remains metadata-only. Revoked and expired inputs are admitted to
-- current-authority verification so they retire explicitly rather than vanish.
CREATE OR REPLACE FUNCTION app.due_manager_agent_messages(p_tenant uuid,p_limit integer)
RETURNS TABLE(message_id uuid,owner_actor_id uuid,owner_role text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
  SELECT p.message_id,c.owner_actor_id,coalesce(w.acting_for_role,current_member.role,'owner')
    FROM agent_message_processing p JOIN agent_conversations c
      ON c.tenant_id=p.tenant_id AND c.conversation_id=p.conversation_id
    LEFT JOIN agent_manager_wakeups w ON w.tenant_id=p.tenant_id AND w.message_id=p.message_id
    LEFT JOIN LATERAL(SELECT m.role FROM tenant_memberships m
      WHERE m.tenant_id=p_tenant AND m.user_id=c.owner_actor_id::text AND m.status='active'
        AND m.role IN ('owner','hq_admin','store_manager')
      ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'hq_admin' THEN 1 ELSE 2 END LIMIT 1
    ) current_member ON true
    WHERE p.tenant_id=p_tenant AND p.status IN ('pending','processing')
      AND (p.status='processing' OR p.available_at<=statement_timestamp())
    ORDER BY p.available_at,p.message_id LIMIT least(greatest(p_limit,1),100)
$$;
REVOKE ALL ON FUNCTION app.due_manager_agent_messages(uuid,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.due_manager_agent_messages(uuid,integer) TO manager_message_maintenance;

-- Preserve the old metadata retirement scope, adding source retention and the
-- frozen autonomous submitter/service bindings. No private content is returned.
CREATE OR REPLACE FUNCTION app.retire_manager_message(p_tenant uuid,p_message uuid)
RETURNS SETOF public.agent_message_processing LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
DECLARE conversation public.agent_conversations%ROWTYPE;
  processing public.agent_message_processing%ROWTYPE; retirement_reason text;
BEGIN
  SELECT c.* INTO conversation FROM agent_conversations c JOIN agent_message_processing p
    ON p.tenant_id=c.tenant_id AND p.conversation_id=c.conversation_id
    WHERE p.tenant_id=p_tenant AND p.message_id=p_message;
  IF NOT FOUND THEN RETURN; END IF;
  PERFORM m.id FROM tenant_memberships m WHERE m.tenant_id=p_tenant
    AND m.user_id=conversation.owner_actor_id::text ORDER BY m.id FOR SHARE;
  SELECT c.* INTO conversation FROM agent_conversations c WHERE c.tenant_id=p_tenant
    AND c.conversation_id=conversation.conversation_id FOR UPDATE;
  IF NOT FOUND THEN RETURN; END IF;
  SELECT p.* INTO processing FROM agent_message_processing p
    WHERE p.tenant_id=p_tenant AND p.message_id=p_message FOR UPDATE;
  IF NOT FOUND OR processing.status IN ('completed','failed') THEN RETURN; END IF;
  IF conversation.expires_at<=clock_timestamp()
    OR EXISTS(SELECT 1 FROM agent_conversation_messages m JOIN agent_conversation_contents c
      ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id
      WHERE m.tenant_id=p_tenant AND m.message_id=p_message AND c.expires_at<=clock_timestamp())
    OR EXISTS(SELECT 1 FROM agent_manager_wakeups w WHERE w.tenant_id=p_tenant
      AND w.message_id=p_message AND w.expires_at<=clock_timestamp()) THEN
    retirement_reason:='retention_expired';
  ELSIF conversation.status<>'active'
    OR (SELECT count(*) FROM agent_conversation_stores s WHERE s.tenant_id=p_tenant
      AND s.conversation_id=conversation.conversation_id)<>conversation.scope_count
    OR NOT EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=p_tenant
      AND m.user_id=conversation.owner_actor_id::text AND m.status='active'
      AND m.role IN ('owner','hq_admin','store_manager') AND (m.role IN ('owner','hq_admin')
        OR NOT EXISTS(SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=p_tenant
          AND s.conversation_id=conversation.conversation_id AND NOT EXISTS(
            SELECT 1 FROM tenant_memberships granted WHERE granted.tenant_id=p_tenant
              AND granted.user_id=conversation.owner_actor_id::text AND granted.role=m.role
              AND granted.status='active' AND granted.store_id=s.store_id))))
    OR EXISTS(SELECT 1 FROM agent_manager_wakeups w JOIN graph_runs r
      ON r.tenant_id=w.tenant_id AND r.run_id=w.run_id LEFT JOIN proactive_service_principals s
      ON s.tenant_id=w.tenant_id WHERE w.tenant_id=p_tenant AND w.message_id=p_message
      AND (NOT EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=w.tenant_id
          AND m.user_id=w.acting_for_actor_id::text AND m.role=w.acting_for_role AND m.status='active')
        OR s.active IS DISTINCT FROM true
        OR r.runtime_identity->>'actor_id' IS DISTINCT FROM s.principal_id::text
        OR r.runtime_identity->'authority_context'->>'service_credential_version'
          IS DISTINCT FROM s.credential_version
        OR r.runtime_identity->'authority_context'->>'service_revocation_epoch'
          IS DISTINCT FROM s.revocation_epoch::text)) THEN
    retirement_reason:='access_revoked';
  ELSE RETURN;
  END IF;
  RETURN QUERY UPDATE agent_message_processing p SET status='failed',
    claim_generation=p.claim_generation+1,lease_owner=NULL,lease_until=NULL,
    result_message_id=NULL,error_code=retirement_reason
    WHERE p.tenant_id=p_tenant AND p.message_id=p_message RETURNING p.*;
END $$;
REVOKE ALL ON FUNCTION app.retire_manager_message(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.retire_manager_message(uuid,uuid) TO manager_message_maintenance;
