-- PLAN_70 P1/P6/P8: one frozen source binding and one service-owned run per wake.
-- No plaintext is copied here. Claim generation is deliberately not run identity.
CREATE TABLE agent_manager_wakeups (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  kind text NOT NULL CHECK(kind IN ('message','scheduled','source_receipt','responsibility_round')),
  source_id uuid NOT NULL,
  subject_id uuid,
  occurrence_key text CHECK(occurrence_key IS NULL OR occurrence_key ~ '^[A-Za-z0-9:+_.-]{1,100}$'),
  conversation_id uuid,
  message_id uuid,
  store_id uuid NOT NULL,
  acting_for_actor_id uuid NOT NULL,
  acting_for_role text NOT NULL CHECK(acting_for_role IN ('owner','hq_admin','store_manager')),
  source_sha256 text NOT NULL CHECK(source_sha256 ~ '^[0-9a-f]{64}$'),
  prepared_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>prepared_at),
  idempotency_key text NOT NULL CHECK(length(idempotency_key) BETWEEN 1 AND 300),
  run_id uuid NOT NULL,
  PRIMARY KEY(tenant_id,idempotency_key),
  UNIQUE(tenant_id,run_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,acting_for_actor_id) REFERENCES users(tenant_id,id),
  FOREIGN KEY(tenant_id,conversation_id) REFERENCES agent_conversations,
  FOREIGN KEY(tenant_id,message_id) REFERENCES agent_conversation_messages,
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  CHECK((kind='message')=(message_id IS NOT NULL)),
  CHECK(kind<>'message' OR (source_id=message_id AND conversation_id IS NOT NULL
    AND subject_id IS NULL AND occurrence_key IS NULL
    AND idempotency_key='manager-agent:message:'||message_id::text)),
  CHECK(kind='message' OR subject_id IS NOT NULL),
  CHECK((kind IN ('scheduled','responsibility_round'))=(occurrence_key IS NOT NULL))
);
CREATE UNIQUE INDEX agent_manager_wakeup_one_message ON agent_manager_wakeups(tenant_id,message_id)
  WHERE message_id IS NOT NULL;
CREATE INDEX agent_manager_wakeup_conversation ON agent_manager_wakeups(tenant_id,conversation_id)
  WHERE conversation_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.require_manager_agent_wakeup()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
DECLARE identity jsonb; authority jsonb; principal proactive_service_principals;
BEGIN
  IF TG_OP='UPDATE' THEN
    RAISE EXCEPTION 'manager wake source and run are immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NEW.prepared_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'manager wakeup requires current acting_for authority' USING ERRCODE='42501';
  END IF;
  -- Later phases add their verified case/occurrence source admission here.
  IF NEW.kind<>'message' OR NOT EXISTS(
    SELECT 1 FROM agent_conversation_messages m
      JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id
      JOIN agent_conversations v ON v.tenant_id=m.tenant_id AND v.conversation_id=m.conversation_id
      JOIN agent_message_processing p ON p.tenant_id=m.tenant_id AND p.message_id=m.message_id
      JOIN agent_conversation_stores s ON s.tenant_id=m.tenant_id AND s.conversation_id=m.conversation_id
    WHERE m.tenant_id=NEW.tenant_id AND m.message_id=NEW.message_id AND m.role='user'
      AND m.conversation_id=NEW.conversation_id AND s.store_id=NEW.store_id
      AND v.owner_actor_id=NEW.acting_for_actor_id AND c.owner_actor_id=NEW.acting_for_actor_id
      AND v.status='active' AND NEW.expires_at<=v.expires_at AND NEW.expires_at<=c.expires_at
      AND m.content_sha256=NEW.source_sha256 AND c.content_sha256=NEW.source_sha256
      AND p.status='processing' AND p.lease_until>clock_timestamp()
  ) THEN
    RAISE EXCEPTION 'manager wakeup requires its current accepted private source' USING ERRCODE='42501';
  END IF;
  SELECT runtime_identity INTO identity FROM graph_runs
    WHERE tenant_id=NEW.tenant_id AND run_id=NEW.run_id AND capability='mgr01';
  SELECT * INTO principal FROM proactive_service_principals WHERE tenant_id=NEW.tenant_id;
  authority:=identity->'authority_context';
  IF identity IS NULL OR principal.active IS DISTINCT FROM true
    OR identity->>'actor_id' IS DISTINCT FROM principal.principal_id::text
    OR identity->>'actor_role' IS DISTINCT FROM 'platform_service_account'
    OR identity->>'auth_type' IS DISTINCT FROM 'platform_service_account'
    OR identity->>'caller_actor_id' IS DISTINCT FROM NEW.acting_for_actor_id::text
    OR identity->>'store_id' IS DISTINCT FROM NEW.store_id::text
    OR identity->>'idempotency_key' IS DISTINCT FROM NEW.idempotency_key
    OR authority->>'manager_stage' IS DISTINCT FROM 'agent'
    OR authority->>'manager_wakeup_kind' IS DISTINCT FROM NEW.kind
    OR authority->>'manager_message_id' IS DISTINCT FROM NEW.message_id::text
    OR authority->>'manager_conversation_id' IS DISTINCT FROM NEW.conversation_id::text
    OR authority->>'acting_for_actor_id' IS DISTINCT FROM NEW.acting_for_actor_id::text
    OR authority->>'acting_for_role' IS DISTINCT FROM NEW.acting_for_role
    OR authority->>'manager_input_sha256' IS DISTINCT FROM NEW.source_sha256
    OR authority->>'service_credential_version' IS DISTINCT FROM principal.credential_version
    OR authority->>'service_revocation_epoch' IS DISTINCT FROM principal.revocation_epoch::text
    OR (authority->>'manager_input_prepared_at')::timestamptz IS DISTINCT FROM NEW.prepared_at
    OR (authority->>'manager_input_expires_at')::timestamptz IS DISTINCT FROM NEW.expires_at THEN
    RAISE EXCEPTION 'manager wakeup differs from its frozen service run' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_agent_wakeup_binding BEFORE INSERT OR UPDATE ON agent_manager_wakeups
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_agent_wakeup();

ALTER TABLE agent_manager_wakeups ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_wakeups FORCE ROW LEVEL SECURITY;
CREATE POLICY private_manager_agent_wakeup ON agent_manager_wakeups FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND acting_for_role=app.current_actor_role()
    AND app.manager_conversation_visible(tenant_id,conversation_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND acting_for_role=app.current_actor_role()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
REVOKE ALL ON agent_manager_wakeups FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_wakeups TO app;
REVOKE ALL ON FUNCTION app.require_manager_agent_wakeup() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_manager_agent_wakeup() TO app;
COMMENT ON TABLE agent_manager_wakeups IS
  'PLAN70 immutable source -> service run. No plaintext. Retention purge deletes before private source and graph run.';
