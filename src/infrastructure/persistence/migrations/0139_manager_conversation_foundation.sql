-- PLAN68 M1 저장 기반: 대화, 메시지 처리, 처리 종료, 사건, 책임 초안, 판단
-- 2026-10-04 통합: 배포한 적 없는 원본 migration 0139~0143을 실행 순서 그대로 한 파일로 통합했다.
-- 여러 번 정의된 함수는 첫 정의 위치에 최종 정의만 유지했다. 이 함수들은 모두 plpgsql이며
-- 본문을 호출 시점에 해석하므로, 뒤 구역의 테이블을 참조해도 생성 시점에 오류가 발생하지 않는다.
-- 통합 전후 스키마는 pg_dump --schema-only와 카탈로그 비교로 같음을 확인했다.
-- 원본을 이미 적용한 DB에는 이 파일을 적용할 수 없으므로, DB를 초기화한 뒤 적용해야 한다.
-- 원본 파일 대응표: docs/release/plan68/merge-consolidation-plan-20261004.md '원본 대응' 절

-- ==============================================================================
-- 원본: 0139_agent_conversations.sql
-- ==============================================================================
-- PLAN_68 K02: private, owner-bound durable intake. No agent execution authority.
CREATE TABLE agent_conversations (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  conversation_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  scope_count integer NOT NULL CHECK(scope_count > 0 AND scope_count <= 100),
  version integer NOT NULL CHECK(version > 0),
  last_sequence integer NOT NULL CHECK(last_sequence >= 0),
  status text NOT NULL CHECK(status IN ('active','archived')),
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 300),
  PRIMARY KEY(tenant_id,conversation_id),
  UNIQUE(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,owner_actor_id) REFERENCES users(tenant_id,id),
  CHECK(updated_at >= created_at AND expires_at > created_at)
);
CREATE TABLE agent_conversation_stores (
  tenant_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  store_id uuid NOT NULL,
  PRIMARY KEY(tenant_id,conversation_id,store_id),
  FOREIGN KEY(tenant_id,conversation_id) REFERENCES agent_conversations,
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id)
);
CREATE TABLE agent_conversation_contents (
  tenant_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  content_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  body text NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 2000 AND body=btrim(body)),
  content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
  retention_policy_ref text NOT NULL,
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at > created_at),
  PRIMARY KEY(tenant_id,content_id),
  UNIQUE(tenant_id,conversation_id,content_id,content_sha256),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id)
    REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  CHECK(content_sha256=encode(sha256(convert_to(body,'UTF8')),'hex'))
);
CREATE TABLE agent_conversation_messages (
  tenant_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  message_id uuid NOT NULL,
  client_message_id uuid NOT NULL,
  sequence integer NOT NULL CHECK(sequence > 0),
  role text NOT NULL CHECK(role IN ('user','assistant')),
  content_id uuid NOT NULL,
  content_sha256 text NOT NULL,
  created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,message_id),
  UNIQUE(tenant_id,conversation_id,message_id),
  UNIQUE(tenant_id,conversation_id,sequence),
  UNIQUE(tenant_id,conversation_id,client_message_id),
  FOREIGN KEY(tenant_id,conversation_id) REFERENCES agent_conversations,
  FOREIGN KEY(tenant_id,conversation_id,content_id,content_sha256)
    REFERENCES agent_conversation_contents(tenant_id,conversation_id,content_id,content_sha256)
);
CREATE TABLE agent_message_processing (
  tenant_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  message_id uuid NOT NULL,
  status text NOT NULL CHECK(status IN ('pending','processing','completed','failed')),
  available_at timestamptz NOT NULL,
  claim_generation integer NOT NULL DEFAULT 0 CHECK(claim_generation >= 0),
  attempts integer NOT NULL DEFAULT 0 CHECK(attempts >= 0),
  lease_owner text,
  lease_until timestamptz,
  result_message_id uuid,
  error_code text CHECK(error_code IS NULL OR error_code ~ '^[a-z][a-z0-9_]{0,63}$'),
  PRIMARY KEY(tenant_id,message_id),
  FOREIGN KEY(tenant_id,conversation_id,message_id)
    REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id),
  FOREIGN KEY(tenant_id,conversation_id,result_message_id)
    REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id),
  CHECK((status='processing')=(lease_owner IS NOT NULL AND lease_until IS NOT NULL)),
  CHECK(status='processing' OR (lease_owner IS NULL AND lease_until IS NULL)),
  CHECK(status<>'processing' OR (claim_generation > 0 AND attempts > 0)),
  CHECK((status='completed')=(result_message_id IS NOT NULL)),
  CHECK(result_message_id IS NULL OR result_message_id<>message_id),
  CHECK(status<>'completed' OR error_code IS NULL),
  CHECK(status<>'failed' OR error_code IS NOT NULL)
);
CREATE INDEX agent_message_processing_due ON agent_message_processing(status,available_at)
  WHERE status IN ('pending','processing');
CREATE TABLE agent_conversation_commands (
  tenant_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  operation text NOT NULL CHECK(operation IN ('create','append')),
  idempotency_key text NOT NULL CHECK(length(idempotency_key) BETWEEN 1 AND 200),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  binding_hash text NOT NULL CHECK(binding_hash ~ '^[0-9a-f]{64}$'),
  conversation_id uuid NOT NULL,
  response jsonb NOT NULL CHECK(jsonb_typeof(response)='object'),
  created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,owner_actor_id,operation,idempotency_key),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id)
    REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id)
);

-- Definer functions resolve private scope without RLS recursion. They always bind
-- tenant, actor, current role and active membership from transaction-local claims.
CREATE OR REPLACE FUNCTION app.manager_conversation_member(p_tenant uuid, p_store uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
  SELECT p_tenant=app.current_tenant_id()
    AND app.current_actor_role() IN ('owner','hq_admin','store_manager')
    AND EXISTS(SELECT 1 FROM tenant_memberships m
      WHERE m.tenant_id=p_tenant AND m.user_id=app.current_actor_id()
        AND m.role=app.current_actor_role() AND m.status='active'
        AND (p_store IS NULL OR app.current_actor_role() IN ('owner','hq_admin') OR m.store_id=p_store))
$$;
CREATE OR REPLACE FUNCTION app.manager_conversation_owner(p_tenant uuid, p_conversation uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
  SELECT EXISTS(SELECT 1 FROM agent_conversations c
    WHERE c.tenant_id=p_tenant AND c.conversation_id=p_conversation
      AND c.owner_actor_id::text=app.current_actor_id() AND c.expires_at>now()
      AND app.manager_conversation_member(p_tenant,NULL))
$$;
CREATE OR REPLACE FUNCTION app.manager_conversation_visible(p_tenant uuid, p_conversation uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
  SELECT app.manager_conversation_owner(p_tenant,p_conversation)
    AND EXISTS(SELECT 1 FROM agent_conversation_stores s
      WHERE s.tenant_id=p_tenant AND s.conversation_id=p_conversation)
    AND NOT EXISTS(SELECT 1 FROM agent_conversation_stores s
      WHERE s.tenant_id=p_tenant AND s.conversation_id=p_conversation
        AND NOT app.manager_conversation_member(p_tenant,s.store_id))
$$;
CREATE OR REPLACE FUNCTION app.manager_conversation_scope_complete()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE expected integer; actual integer;
BEGIN
  SELECT scope_count INTO expected FROM agent_conversations
    WHERE tenant_id=NEW.tenant_id AND conversation_id=NEW.conversation_id;
  SELECT count(*) INTO actual FROM agent_conversation_stores
    WHERE tenant_id=NEW.tenant_id AND conversation_id=NEW.conversation_id;
  IF expected IS DISTINCT FROM actual THEN
    RAISE EXCEPTION 'conversation scope is incomplete' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER agent_conversation_scope_complete
  AFTER INSERT ON agent_conversations DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.manager_conversation_scope_complete();
CREATE CONSTRAINT TRIGGER agent_conversation_stores_complete
  AFTER INSERT ON agent_conversation_stores DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.manager_conversation_scope_complete();

CREATE OR REPLACE FUNCTION app.manager_content_retention()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE c agent_conversations%ROWTYPE;
BEGIN
  SELECT * INTO c FROM agent_conversations
    WHERE tenant_id=NEW.tenant_id AND conversation_id=NEW.conversation_id;
  IF NEW.expires_at>c.expires_at OR NEW.retention_policy_ref<>c.retention_policy_ref
    OR NEW.created_at<c.created_at THEN
    RAISE EXCEPTION 'private content retention binding mismatch' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER agent_content_retention BEFORE INSERT ON agent_conversation_contents
  FOR EACH ROW EXECUTE FUNCTION app.manager_content_retention();

-- A scoped app role must not rewind durable acceptance or replay a terminal job.
-- These guards protect transitions, not caller authority: RLS/current actor checks
-- still apply, and the future worker must verify the reason for metadata retirement.
CREATE OR REPLACE FUNCTION app.manager_conversation_update_guard()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF ROW(NEW.version,NEW.last_sequence,NEW.updated_at,NEW.status)
    IS NOT DISTINCT FROM ROW(OLD.version,OLD.last_sequence,OLD.updated_at,OLD.status) THEN
    RETURN NEW;
  END IF;
  IF NEW.version<>OLD.version+1 OR NEW.last_sequence<OLD.last_sequence
    OR NEW.last_sequence>OLD.last_sequence+1 OR NEW.updated_at<OLD.updated_at THEN
    RAISE EXCEPTION 'conversation counters must advance monotonically by one version'
      USING ERRCODE='23514';
  END IF;
  IF NEW.last_sequence>OLD.last_sequence AND (
    OLD.status<>'active' OR NEW.status<>'active'
    OR NOT EXISTS(SELECT 1 FROM agent_conversation_messages m
      WHERE m.tenant_id=OLD.tenant_id AND m.conversation_id=OLD.conversation_id
        AND m.sequence=NEW.last_sequence)) THEN
    RAISE EXCEPTION 'conversation sequence requires an accepted message in an active conversation'
      USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER agent_conversation_update_guard
  BEFORE UPDATE OF version,last_sequence,updated_at,status ON agent_conversations
  FOR EACH ROW EXECUTE FUNCTION app.manager_conversation_update_guard();

-- 통합: app.manager_processing_update_guard()는 원본 0139, 0152에서 차례로 정의되었다. 아래는 최종 정의(원본 0152)다.
CREATE OR REPLACE FUNCTION app.manager_processing_update_guard()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
DECLARE transition_at timestamptz := statement_timestamp();
BEGIN
  IF NEW IS NOT DISTINCT FROM OLD THEN RETURN NEW; END IF;
  IF ROW(NEW.tenant_id,NEW.conversation_id,NEW.message_id)
      IS DISTINCT FROM ROW(OLD.tenant_id,OLD.conversation_id,OLD.message_id)
    OR NEW.claim_generation<OLD.claim_generation OR NEW.attempts<OLD.attempts THEN
    RAISE EXCEPTION 'processing identity and counters cannot be rewound' USING ERRCODE='23514';
  END IF;
  IF OLD.status IN ('completed','failed') THEN
    RAISE EXCEPTION 'terminal processing result is immutable' USING ERRCODE='23514';
  END IF;

  -- retire_message_processing: metadata fence; no model result or execution grant.
  IF NEW.status='failed' AND NEW.error_code IN ('access_revoked','retention_expired')
    AND NEW.claim_generation=OLD.claim_generation+1 AND NEW.attempts=OLD.attempts
    AND NEW.available_at=OLD.available_at AND NEW.lease_owner IS NULL
    AND NEW.lease_until IS NULL AND NEW.result_message_id IS NULL THEN
    RETURN NEW;
  END IF;

  -- Explicit heartbeat preserves all fields except an extension of the live lease.
  IF OLD.status='processing' AND OLD.lease_until>transition_at
    AND NEW.lease_until>=OLD.lease_until
    AND NEW.lease_until<=transition_at+interval '300 seconds'
    AND (to_jsonb(NEW)-'lease_until')=(to_jsonb(OLD)-'lease_until') THEN
    RETURN NEW;
  END IF;

  -- claim_message_processing / expired-lease reclaim. No implicit lease renewal.
  IF NEW.status='processing'
    AND ((OLD.status='pending' AND OLD.available_at<=transition_at)
      OR (OLD.status='processing' AND OLD.lease_until<=transition_at))
    AND NEW.claim_generation=OLD.claim_generation+1 AND NEW.attempts=OLD.attempts+1
    AND NEW.available_at=OLD.available_at AND btrim(NEW.lease_owner)<>''
    AND NEW.lease_until>transition_at
    AND NEW.lease_until<=transition_at+interval '300 seconds'
    AND NEW.error_code IS NULL AND NEW.result_message_id IS NULL THEN
    RETURN NEW;
  END IF;

  -- claim_message_processing exhausted its caller-configured attempt limit.
  -- The configured maximum is not stored here, so this guard validates its shape;
  -- the trusted claim adapter remains responsible for checking that actual limit.
  IF NEW.status='failed' AND NEW.error_code='attempt_limit'
    AND ((OLD.status='pending' AND OLD.available_at<=transition_at)
      OR (OLD.status='processing' AND OLD.lease_until<=transition_at))
    AND NEW.claim_generation=OLD.claim_generation AND NEW.attempts=OLD.attempts
    AND NEW.available_at=OLD.available_at AND NEW.lease_owner IS NULL
    AND NEW.lease_until IS NULL AND NEW.result_message_id IS NULL THEN
    RETURN NEW;
  END IF;

  -- complete_message_processing / fail_message_processing require a live claim.
  IF OLD.status='processing' AND OLD.lease_until>transition_at
    AND NEW.claim_generation=OLD.claim_generation AND NEW.attempts=OLD.attempts
    AND NEW.lease_owner IS NULL AND NEW.lease_until IS NULL THEN
    IF NEW.status='completed' AND NEW.result_message_id IS NOT NULL
      AND NEW.result_message_id<>OLD.message_id AND NEW.error_code IS NULL
      AND NEW.available_at=OLD.available_at THEN RETURN NEW; END IF;
    IF NEW.status='failed' AND NEW.error_code IS NOT NULL
      AND NEW.result_message_id IS NULL AND NEW.available_at=OLD.available_at THEN
      RETURN NEW;
    END IF;
    IF NEW.status='pending' AND NEW.error_code IS NOT NULL
      AND NEW.result_message_id IS NULL AND NEW.available_at>transition_at THEN
      RETURN NEW;
    END IF;
  END IF;
  RAISE EXCEPTION 'processing transition requires a current claim or retirement fence'
    USING ERRCODE='23514';
END $$;
CREATE TRIGGER agent_processing_update_guard BEFORE UPDATE ON agent_message_processing
  FOR EACH ROW EXECUTE FUNCTION app.manager_processing_update_guard();

DO $$ DECLARE tbl text; BEGIN
  FOREACH tbl IN ARRAY ARRAY['agent_conversations','agent_conversation_stores',
    'agent_conversation_contents','agent_conversation_messages','agent_message_processing',
    'agent_conversation_commands'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',tbl);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',tbl);
  END LOOP;
END $$;
CREATE POLICY conversation_read ON agent_conversations FOR SELECT TO app
  USING(app.manager_conversation_visible(tenant_id,conversation_id));
CREATE POLICY conversation_create ON agent_conversations FOR INSERT TO app
  WITH CHECK(tenant_id=app.current_tenant_id() AND owner_actor_id::text=app.current_actor_id()
    AND expires_at>now() AND app.manager_conversation_member(tenant_id,NULL));
CREATE POLICY conversation_update ON agent_conversations FOR UPDATE TO app
  USING(app.manager_conversation_visible(tenant_id,conversation_id))
  WITH CHECK(app.manager_conversation_visible(tenant_id,conversation_id));
CREATE POLICY conversation_scope_read ON agent_conversation_stores FOR SELECT TO app
  USING(app.manager_conversation_visible(tenant_id,conversation_id));
CREATE POLICY conversation_scope_insert ON agent_conversation_stores FOR INSERT TO app
  WITH CHECK(app.manager_conversation_owner(tenant_id,conversation_id)
    AND app.manager_conversation_member(tenant_id,store_id));
CREATE POLICY conversation_content ON agent_conversation_contents FOR ALL TO app
  USING(app.manager_conversation_visible(tenant_id,conversation_id)
    AND owner_actor_id::text=app.current_actor_id() AND expires_at>now())
  WITH CHECK(app.manager_conversation_visible(tenant_id,conversation_id)
    AND owner_actor_id::text=app.current_actor_id() AND expires_at>now());
DO $$ DECLARE tbl text; BEGIN
  FOREACH tbl IN ARRAY ARRAY['agent_conversation_messages','agent_message_processing',
    'agent_conversation_commands'] LOOP
    EXECUTE format('CREATE POLICY private_conversation ON %I FOR ALL TO app '
      'USING(app.manager_conversation_visible(tenant_id,conversation_id)) '
      'WITH CHECK(app.manager_conversation_visible(tenant_id,conversation_id))',tbl);
  END LOOP;
END $$;
REVOKE ALL ON FUNCTION app.manager_conversation_member(uuid,uuid),
  app.manager_conversation_owner(uuid,uuid), app.manager_conversation_visible(uuid,uuid),
  app.manager_conversation_scope_complete(), app.manager_content_retention(),
  app.manager_conversation_update_guard(), app.manager_processing_update_guard() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_conversation_member(uuid,uuid),
  app.manager_conversation_owner(uuid,uuid), app.manager_conversation_visible(uuid,uuid) TO app;
GRANT SELECT,INSERT ON agent_conversations,agent_conversation_stores,
  agent_conversation_contents,agent_conversation_messages,agent_conversation_commands TO app;
GRANT UPDATE(version,last_sequence,updated_at,status) ON agent_conversations TO app;
GRANT SELECT,INSERT,UPDATE ON agent_message_processing TO app;
COMMENT ON TABLE agent_conversation_contents IS
  'Private prepared content, including unconsumed preparations. Finite conversation TTL; '
  'K15 purge must include orphan preparations. Never use shared redacted_summaries.';

-- ==============================================================================
-- 원본: 0140_manager_message_retirement.sql
-- ==============================================================================
-- PLAN68 K02/K04: narrow metadata retirement; no private read or client privilege.
-- A worker login must be explicitly granted this NOLOGIN role by deployment.
-- No password, membership grant, app fallback, or sandbox authority is created.
DO $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='manager_message_maintenance') THEN
    CREATE ROLE manager_message_maintenance NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;
GRANT USAGE ON SCHEMA app TO manager_message_maintenance;

CREATE FUNCTION app.retire_manager_message(p_tenant uuid,p_message uuid)
RETURNS SETOF public.agent_message_processing
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
DECLARE
  conversation public.agent_conversations%ROWTYPE;
  processing public.agent_message_processing%ROWTYPE;
  retirement_reason text;
BEGIN
  -- Resolve metadata first, then lock memberships before conversation/job, matching
  -- canonical app-role authorization. Existing grants cannot change mid-retirement.
  SELECT c.* INTO conversation FROM public.agent_conversations c
    JOIN public.agent_message_processing p
      ON p.tenant_id=c.tenant_id AND p.conversation_id=c.conversation_id
    WHERE p.tenant_id=p_tenant AND p.message_id=p_message;
  IF NOT FOUND THEN RETURN; END IF;
  PERFORM m.id FROM public.tenant_memberships m
    WHERE m.tenant_id=p_tenant AND m.user_id=conversation.owner_actor_id::text
    ORDER BY m.id FOR SHARE;
  SELECT c.* INTO conversation FROM public.agent_conversations c
    WHERE c.tenant_id=p_tenant AND c.conversation_id=conversation.conversation_id FOR UPDATE;
  IF NOT FOUND THEN RETURN; END IF;
  SELECT p.* INTO processing FROM public.agent_message_processing p
    WHERE p.tenant_id=p_tenant AND p.message_id=p_message FOR UPDATE;
  IF NOT FOUND OR processing.status IN ('completed','failed') THEN RETURN; END IF;

  IF conversation.expires_at<=statement_timestamp() THEN
    retirement_reason := 'retention_expired';
  ELSE
    -- Mirror canonical active-membership scope: do not infer tenant authority
    -- from a users.role field or from the originator's historical role.
    IF (SELECT count(*) FROM public.agent_conversation_stores s
        WHERE s.tenant_id=p_tenant AND s.conversation_id=conversation.conversation_id)
        <>conversation.scope_count
      OR NOT EXISTS(SELECT 1 FROM public.tenant_memberships m
        WHERE m.tenant_id=p_tenant AND m.user_id=conversation.owner_actor_id::text
          AND m.role IN ('owner','hq_admin','store_manager') AND m.status='active'
          AND (m.role IN ('owner','hq_admin') OR NOT EXISTS(
            SELECT 1 FROM public.agent_conversation_stores s
            WHERE s.tenant_id=p_tenant AND s.conversation_id=conversation.conversation_id
              AND NOT EXISTS(SELECT 1 FROM public.tenant_memberships granted
                WHERE granted.tenant_id=p_tenant
                  AND granted.user_id=conversation.owner_actor_id::text
                  AND granted.role=m.role AND granted.status='active'
                  AND granted.store_id=s.store_id)))) THEN
      retirement_reason := 'access_revoked';
    ELSE RETURN;
    END IF;
  END IF;

  RETURN QUERY UPDATE public.agent_message_processing p
    SET status='failed',claim_generation=p.claim_generation+1,
      lease_owner=NULL,lease_until=NULL,result_message_id=NULL,error_code=retirement_reason
    WHERE p.tenant_id=p_tenant AND p.message_id=p_message RETURNING p.*;
END $$;
REVOKE ALL ON FUNCTION app.retire_manager_message(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.retire_manager_message(uuid,uuid) TO manager_message_maintenance;
COMMENT ON FUNCTION app.retire_manager_message(uuid,uuid) IS
  'Trusted worker metadata retirement after DB-verified revocation/expiry. '
  'No private content, current-job result, reason selection, or business authority.';

-- ==============================================================================
-- 원본: 0141_manager_events.sql
-- ==============================================================================
-- PLAN68 K02/K07: scoped immutable metadata, actual caller separate from origin.
CREATE OR REPLACE FUNCTION app.manager_repository_scope_allowed(p_tenant uuid,p_store uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
  SELECT COALESCE(p_tenant=app.current_tenant_id() AND CASE
    WHEN current_setting('app.manager_principal_kind',true)='human' THEN
      app.current_actor_role() IN ('owner','hq_admin','store_manager')
      AND EXISTS(SELECT 1 FROM public.tenant_memberships bound
        WHERE bound.tenant_id=p_tenant AND bound.user_id=app.current_actor_id()
          AND bound.id=NULLIF(current_setting('app.manager_membership_ref',true),'')::uuid
          AND bound.role=app.current_actor_role() AND bound.status='active')
      AND NOT EXISTS(SELECT 1 FROM public.proactive_service_principals p
        WHERE p.tenant_id=p_tenant AND p.principal_id::text=app.current_actor_id())
      AND (app.current_actor_role() IN ('owner','hq_admin') OR (p_store IS NOT NULL AND EXISTS(
        SELECT 1 FROM public.tenant_memberships granted
        WHERE granted.tenant_id=p_tenant AND granted.user_id=app.current_actor_id()
          AND granted.role=app.current_actor_role() AND granted.status='active'
          AND granted.store_id=p_store)))
    WHEN current_setting('app.manager_principal_kind',true)='service' THEN
      app.current_actor_role()='platform_service_account'
      AND EXISTS(SELECT 1 FROM public.proactive_service_principals p
        JOIN LATERAL (SELECT a.* FROM public.proactive_service_principal_audit a
          WHERE a.tenant_id=p.tenant_id ORDER BY a.revocation_epoch DESC LIMIT 1) audit ON TRUE
        WHERE p.tenant_id=p_tenant AND p.principal_id::text=app.current_actor_id() AND p.active
          AND p.credential_version=current_setting('app.manager_credential_version',true)
          AND p.revocation_epoch=NULLIF(current_setting('app.manager_revocation_epoch',true),'')::bigint
          AND audit.principal_id=p.principal_id AND audit.credential_version=p.credential_version
          AND audit.revocation_epoch=p.revocation_epoch AND audit.action IN ('provisioned','rotated')
          AND NOT EXISTS(SELECT 1 FROM public.tenant_memberships human
            WHERE human.tenant_id=p_tenant AND human.user_id=p.principal_id::text AND human.status='active'))
    ELSE false END
    AND (p_store IS NULL OR EXISTS(SELECT 1 FROM public.stores s WHERE s.tenant_id=p_tenant AND s.id=p_store)),false)
$$;
REVOKE ALL ON FUNCTION app.manager_repository_scope_allowed(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_repository_scope_allowed(uuid,uuid) TO app;

CREATE TABLE agent_manager_events (
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid,
  event_id uuid NOT NULL,
  source text NOT NULL CHECK(length(btrim(source)) BETWEEN 1 AND 512),
  source_event_id text NOT NULL CHECK(length(btrim(source_event_id)) BETWEEN 1 AND 512),
  event_type text NOT NULL CHECK(event_type IN (
    'responsibility.accepted','responsibility.revised','responsibility.stop_requested',
    'responsibility.stopped','responsibility.resumed','wakeup.scheduled','wakeup.claimed',
    'wakeup.run_linked','wakeup.attention_required','source.fact_changed','source.reply_received',
    'decision.accepted','decision.expired','decision.superseded','effect.outcome_unknown',
    'effect.reconciled','case.reassessment_requested','report.prepared','report.published',
    'report.delivery_changed','improvement.applied','improvement.revoked','voice.transcript_ready')),
  schema_version integer NOT NULL CHECK(schema_version>0),
  aggregate_ref text NOT NULL CHECK(length(btrim(aggregate_ref)) BETWEEN 1 AND 512),
  aggregate_version integer NOT NULL CHECK(aggregate_version>0),
  causation_id text NOT NULL CHECK(length(btrim(causation_id)) BETWEEN 1 AND 512),
  correlation_ref text NOT NULL CHECK(length(btrim(correlation_ref)) BETWEEN 1 AND 512),
  actor_kind text NOT NULL CHECK(actor_kind IN ('product_user','platform_service','agent','provider')),
  actor_ref text NOT NULL CHECK(length(btrim(actor_ref)) BETWEEN 1 AND 512),
  payload_ref text NOT NULL CHECK(length(btrim(payload_ref)) BETWEEN 1 AND 512),
  payload_hash text NOT NULL CHECK(payload_hash ~ '^[0-9a-f]{64}$'),
  evidence_refs text[] NOT NULL CHECK(array_position(evidence_refs,NULL) IS NULL),
  occurred_at timestamptz NOT NULL,
  observed_at timestamptz NOT NULL CHECK(observed_at>=occurred_at),
  policy_ref text CHECK(policy_ref IS NULL OR length(btrim(policy_ref)) BETWEEN 1 AND 512),
  recorded_by text NOT NULL DEFAULT app.current_actor_id(),
  recorded_by_kind text NOT NULL DEFAULT current_setting('app.manager_principal_kind',true)
    CHECK(recorded_by_kind IN ('human','service')),
  recorded_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  expires_at timestamptz NOT NULL CHECK(expires_at>recorded_at AND expires_at<=recorded_at+interval '31536000 seconds'),
  PRIMARY KEY(tenant_id,event_id),
  UNIQUE(tenant_id,source,source_event_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id)
);
CREATE OR REPLACE FUNCTION app.lock_manager_correlation(p_tenant uuid,p_store uuid,p_ref text)
RETURNS void LANGUAGE sql VOLATILE SECURITY INVOKER
SET search_path=pg_catalog AS $$
  SELECT pg_advisory_xact_lock(hashtextextended(
    'manager-correlation:'||p_tenant::text||':'||jsonb_build_array(p_store,p_ref)::text,0))
$$;
CREATE OR REPLACE FUNCTION app.fence_manager_source_publication()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,app AS $$
BEGIN
  PERFORM app.lock_manager_correlation(NEW.tenant_id,NEW.store_id,NEW.correlation_ref);
  RETURN NEW;
END $$;
CREATE TRIGGER manager_source_publication_fence BEFORE INSERT ON agent_manager_events
  FOR EACH ROW EXECUTE FUNCTION app.fence_manager_source_publication();
REVOKE ALL ON FUNCTION app.lock_manager_correlation(uuid,uuid,text),
  app.fence_manager_source_publication() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.lock_manager_correlation(uuid,uuid,text),
  app.fence_manager_source_publication() TO app;
CREATE OR REPLACE FUNCTION app.reject_manager_event_mutation()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER AS $$
BEGIN RAISE EXCEPTION 'manager event metadata is append-only' USING ERRCODE='42501'; END $$;
CREATE TRIGGER agent_manager_event_immutable BEFORE UPDATE OR DELETE ON agent_manager_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
ALTER TABLE agent_manager_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_events FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_event_read ON agent_manager_events FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id) AND expires_at>statement_timestamp());
CREATE POLICY manager_event_append ON agent_manager_events FOR INSERT TO app
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id)
    AND recorded_by=app.current_actor_id()
    AND recorded_by_kind=current_setting('app.manager_principal_kind',true)
    AND expires_at>statement_timestamp());
REVOKE ALL ON FUNCTION app.reject_manager_event_mutation() FROM PUBLIC;
REVOKE ALL ON agent_manager_events FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_events TO app;

-- ==============================================================================
-- 원본: 0142_manager_responsibility_drafts.sql
-- ==============================================================================
-- PLAN68 K02 incremental storage: proposed work and an irreversible stop barrier.
-- Acceptance/wakeup/control/completion owners must be wired before expanding
-- the state allowlist. These records do not claim an accepted responsibility.
CREATE OR REPLACE FUNCTION app.require_current_manager_policy(
  p_tenant uuid,p_store uuid,p_policy uuid,p_version integer,p_hash text
) RETURNS void LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
DECLARE bound delegation_policy_versions%ROWTYPE;
DECLARE current_policy delegation_policy_versions%ROWTYPE;
BEGIN
  SELECT * INTO bound FROM delegation_policy_versions
    WHERE tenant_id=p_tenant AND policy_id=p_policy AND version=p_version;
  IF NOT FOUND OR bound.scope_kind NOT IN ('TENANT','STORE')
     OR (bound.store_id IS NOT NULL AND bound.store_id IS DISTINCT FROM p_store) THEN
    RAISE EXCEPTION 'responsibility policy is missing or outside its scope' USING ERRCODE='40001';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(concat_ws(':',p_tenant::text,
    bound.scope_kind,coalesce(bound.store_id::text,'*'),'*'),0));
  SELECT * INTO current_policy FROM delegation_policy_versions
    WHERE tenant_id=p_tenant AND policy_id=p_policy AND effective_from<=statement_timestamp()
    ORDER BY version DESC LIMIT 1;
  IF NOT FOUND OR current_policy.version<>p_version OR current_policy.canonical_hash<>p_hash
     OR current_policy.expires_at<=statement_timestamp() THEN
    RAISE EXCEPTION 'responsibility policy version or hash is no longer current' USING ERRCODE='40001';
  END IF;
END $$;
REVOKE ALL ON FUNCTION app.require_current_manager_policy(uuid,uuid,uuid,integer,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_current_manager_policy(uuid,uuid,uuid,integer,text) TO app;

CREATE TABLE agent_responsibilities (
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid,
  responsibility_id uuid NOT NULL,
  state text NOT NULL CHECK(state IN ('PROPOSED','STOP_REQUESTED')),
  version integer NOT NULL CHECK(version>0),
  stop_epoch integer NOT NULL CHECK(stop_epoch>=0),
  policy_id uuid NOT NULL,
  policy_version integer NOT NULL CHECK(policy_version>0),
  policy_hash text NOT NULL CHECK(policy_hash ~ '^[0-9a-f]{64}$'),
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<32768),
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL CHECK(updated_at>=created_at),
  recorded_by text NOT NULL DEFAULT app.current_actor_id(),
  recorded_by_kind text NOT NULL DEFAULT current_setting('app.manager_principal_kind',true)
    CHECK(recorded_by_kind IN ('human','service')),
  recorded_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  expires_at timestamptz NOT NULL CHECK(expires_at>recorded_at
    AND expires_at<=recorded_at+interval '31536000 seconds'),
  PRIMARY KEY(tenant_id,responsibility_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,policy_id,policy_version)
    REFERENCES delegation_policy_versions(tenant_id,policy_id,version),
  CHECK((state='PROPOSED' AND version=1 AND stop_epoch=0)
    OR (state='STOP_REQUESTED' AND version=2 AND stop_epoch=1)),
  CHECK(COALESCE(payload->>'responsibility_id'=responsibility_id::text
    AND payload->'scope'->>'tenant_id'=tenant_id::text
    AND (payload->'scope'->>'store_id') IS NOT DISTINCT FROM store_id::text
    AND payload->>'state'=state AND (payload->>'version')::integer=version
    AND (payload->>'stop_epoch')::integer=stop_epoch
    AND payload->'policy'->>'policy_ref'='delegation-policy:'||policy_id::text
    AND (payload->'policy'->>'version')::integer=policy_version
    AND payload->'policy'->>'content_hash'=policy_hash
    AND (payload->>'created_at')::timestamptz=created_at
    AND (payload->>'updated_at')::timestamptz=updated_at,false)),
  CHECK(payload ?& ARRAY['acceptance_ref','wakeup_ref','control_ref','completion_ref']
    AND payload->>'acceptance_ref' IS NULL AND payload->>'wakeup_ref' IS NULL
    AND payload->>'control_ref' IS NULL AND payload->>'completion_ref' IS NULL)
);
CREATE INDEX agent_responsibility_state_idx
  ON agent_responsibilities(tenant_id,store_id,state,updated_at,responsibility_id);

CREATE OR REPLACE FUNCTION app.fence_manager_responsibility_update()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF (NEW.tenant_id,NEW.store_id,NEW.responsibility_id,NEW.policy_id,NEW.policy_version,
      NEW.policy_hash,NEW.created_at,NEW.recorded_by,NEW.recorded_by_kind,NEW.recorded_at,
      NEW.retention_policy_ref,NEW.expires_at) IS DISTINCT FROM
     (OLD.tenant_id,OLD.store_id,OLD.responsibility_id,OLD.policy_id,OLD.policy_version,
      OLD.policy_hash,OLD.created_at,OLD.recorded_by,OLD.recorded_by_kind,OLD.recorded_at,
      OLD.retention_policy_ref,OLD.expires_at)
     OR NEW.payload-ARRAY['state','version','stop_epoch','updated_at'] IS DISTINCT FROM
        OLD.payload-ARRAY['state','version','stop_epoch','updated_at'] THEN
    RAISE EXCEPTION 'responsibility identity, policy, payload and retention are immutable'
      USING ERRCODE='42501';
  END IF;
  IF OLD.state<>'PROPOSED' OR NEW.state<>'STOP_REQUESTED'
     OR NEW.version<>OLD.version+1 OR NEW.stop_epoch<>OLD.stop_epoch+1
     OR NEW.updated_at<OLD.updated_at THEN
    RAISE EXCEPTION 'responsibility transition requires version/stop CAS'
      USING ERRCODE='40001';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_responsibility_update_fence BEFORE UPDATE ON agent_responsibilities
  FOR EACH ROW EXECUTE FUNCTION app.fence_manager_responsibility_update();
REVOKE ALL ON FUNCTION app.fence_manager_responsibility_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.fence_manager_responsibility_update() TO app;

CREATE TABLE agent_responsibility_commands (
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid,
  principal_kind text NOT NULL CHECK(principal_kind IN ('human','service')),
  principal_id text NOT NULL CHECK(length(btrim(principal_id)) BETWEEN 1 AND 512),
  operation text NOT NULL CHECK(operation IN ('create','transition')),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 512),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  responsibility_id uuid NOT NULL,
  result_version integer NOT NULL CHECK(result_version>0),
  event_id uuid NOT NULL,
  snapshot jsonb NOT NULL CHECK(jsonb_typeof(snapshot)='object' AND pg_column_size(snapshot)<32768),
  recorded_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  expires_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,principal_kind,principal_id,operation,idempotency_key),
  UNIQUE(tenant_id,responsibility_id,result_version),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,responsibility_id) REFERENCES agent_responsibilities(tenant_id,responsibility_id),
  FOREIGN KEY(tenant_id,event_id) REFERENCES agent_manager_events(tenant_id,event_id)
);
CREATE OR REPLACE FUNCTION app.validate_responsibility_command_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_responsibilities r JOIN agent_manager_events e
      ON e.tenant_id=r.tenant_id AND e.event_id=NEW.event_id
      WHERE r.tenant_id=NEW.tenant_id AND r.responsibility_id=NEW.responsibility_id
        AND r.store_id IS NOT DISTINCT FROM NEW.store_id
        AND e.store_id IS NOT DISTINCT FROM NEW.store_id
        AND r.version=NEW.result_version AND r.payload=NEW.snapshot
        AND r.expires_at=NEW.expires_at
        AND e.aggregate_ref='responsibility:'||r.responsibility_id::text
        AND e.aggregate_version=r.version) THEN
    RAISE EXCEPTION 'responsibility command scope/snapshot/audit differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_responsibility_command_binding BEFORE INSERT ON agent_responsibility_commands
  FOR EACH ROW EXECUTE FUNCTION app.validate_responsibility_command_binding();
CREATE TRIGGER manager_responsibility_command_immutable BEFORE UPDATE OR DELETE ON agent_responsibility_commands
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
REVOKE ALL ON FUNCTION app.validate_responsibility_command_binding() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_responsibility_command_binding() TO app;

-- The receipt is inserted after the snapshot by the adapter. A deferred
-- constraint couples both at COMMIT, including callers using raw app SQL.
CREATE OR REPLACE FUNCTION app.require_responsibility_command_audit()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF TG_OP='INSERT' THEN
    PERFORM app.require_current_manager_policy(
      NEW.tenant_id,NEW.store_id,NEW.policy_id,NEW.policy_version,NEW.policy_hash);
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_responsibility_commands c JOIN agent_manager_events e
      ON e.tenant_id=c.tenant_id AND e.event_id=c.event_id
      WHERE c.tenant_id=NEW.tenant_id AND c.responsibility_id=NEW.responsibility_id
        AND c.result_version=NEW.version AND c.snapshot=NEW.payload
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.principal_id=app.current_actor_id()
        AND c.principal_kind=current_setting('app.manager_principal_kind',true)
        AND c.operation=CASE WHEN TG_OP='INSERT' THEN 'create' ELSE 'transition' END
        AND e.store_id IS NOT DISTINCT FROM NEW.store_id
        AND e.aggregate_ref='responsibility:'||NEW.responsibility_id::text
        AND e.aggregate_version=NEW.version
        AND e.payload_ref='responsibility:'||NEW.responsibility_id::text||':v'||NEW.version::text
        AND e.policy_ref='delegation-policy:'||NEW.policy_id::text
        AND e.occurred_at=NEW.updated_at
        AND e.event_type=CASE WHEN NEW.state='PROPOSED' THEN 'responsibility.revised'
                             ELSE 'responsibility.stop_requested' END
        AND e.actor_ref=c.principal_id
        AND e.actor_kind=CASE WHEN c.principal_kind='human' THEN 'product_user'
                             ELSE 'platform_service' END
        AND e.recorded_by=c.principal_id AND e.recorded_by_kind=c.principal_kind) THEN
    RAISE EXCEPTION 'responsibility change requires its atomic command and audit'
      USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER manager_responsibility_requires_audit
  AFTER INSERT OR UPDATE ON agent_responsibilities DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.require_responsibility_command_audit();
REVOKE ALL ON FUNCTION app.require_responsibility_command_audit() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_responsibility_command_audit() TO app;

ALTER TABLE agent_responsibilities ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_responsibilities FORCE ROW LEVEL SECURITY;
ALTER TABLE agent_responsibility_commands ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_responsibility_commands FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_responsibility_read ON agent_responsibilities FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id) AND expires_at>statement_timestamp());
CREATE POLICY manager_responsibility_create ON agent_responsibilities FOR INSERT TO app
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id)
    AND state='PROPOSED' AND version=1 AND stop_epoch=0
    AND recorded_by=app.current_actor_id()
    AND recorded_by_kind=current_setting('app.manager_principal_kind',true)
    AND updated_at<=statement_timestamp() AND expires_at>statement_timestamp());
CREATE POLICY manager_responsibility_stop ON agent_responsibilities FOR UPDATE TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id) AND expires_at>statement_timestamp())
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id)
    AND state='STOP_REQUESTED' AND updated_at<=statement_timestamp()
    AND expires_at>statement_timestamp());
CREATE POLICY manager_responsibility_command_read ON agent_responsibility_commands FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id) AND expires_at>statement_timestamp()
    AND principal_id=app.current_actor_id()
    AND principal_kind=current_setting('app.manager_principal_kind',true));
CREATE POLICY manager_responsibility_command_create ON agent_responsibility_commands FOR INSERT TO app
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id)
    AND principal_id=app.current_actor_id()
    AND principal_kind=current_setting('app.manager_principal_kind',true)
    AND expires_at>statement_timestamp());
REVOKE ALL ON agent_responsibilities,agent_responsibility_commands FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT,UPDATE ON agent_responsibilities TO app;
GRANT SELECT,INSERT ON agent_responsibility_commands TO app;

-- ==============================================================================
-- 원본: 0143_manager_decisions.sql
-- ==============================================================================
-- PLAN68 K02: immutable producer-bound decisions; no tool execution/approval authority.
-- Private intent-draft ownership lands with K04; it is not replaced by a generic ref registry.
CREATE TABLE agent_action_decisions (
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid,
  decision_id uuid NOT NULL,
  subject_kind text NOT NULL CHECK(subject_kind IN ('case','responsibility')),
  subject_id uuid NOT NULL,
  case_id uuid GENERATED ALWAYS AS (CASE WHEN subject_kind='case' THEN subject_id END) STORED,
  responsibility_id uuid GENERATED ALWAYS AS (CASE WHEN subject_kind='responsibility' THEN subject_id END) STORED,
  subject_version integer NOT NULL CHECK(subject_version>0),
  decision_version integer NOT NULL CHECK(decision_version>0),
  stop_epoch integer NOT NULL CHECK(stop_epoch>=0),
  producer_run_id uuid NOT NULL,
  producer_run_version integer NOT NULL CHECK(producer_run_version>=0),
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<65536),
  payload_hash text NOT NULL CHECK(payload_hash ~ '^[0-9a-f]{64}$'),
  event_id uuid NOT NULL,
  recorded_by text NOT NULL DEFAULT app.current_actor_id(),
  recorded_by_kind text NOT NULL DEFAULT current_setting('app.manager_principal_kind',true),
  recorded_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  expires_at timestamptz NOT NULL CHECK(expires_at>recorded_at AND expires_at<=recorded_at+interval '31536000 seconds'),
  PRIMARY KEY(tenant_id,decision_id),
  UNIQUE(tenant_id,subject_kind,subject_id,decision_version),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,responsibility_id) REFERENCES agent_responsibilities(tenant_id,responsibility_id),
  FOREIGN KEY(tenant_id,producer_run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,event_id) REFERENCES agent_manager_events(tenant_id,event_id),
  CHECK(COALESCE(payload->>'decision_id'=decision_id::text
    AND payload->'scope'->>'tenant_id'=tenant_id::text
    AND (payload->'scope'->>'store_id') IS NOT DISTINCT FROM store_id::text
    AND payload->>'subject_kind'=subject_kind AND payload->>'subject_id'=subject_id::text
    AND (payload->>'subject_version')::integer=subject_version
    AND (payload->>'decision_version')::integer=decision_version
    AND (payload->>'stop_epoch')::integer=stop_epoch
    AND payload->>'producer_run_id'=producer_run_id::text
    AND (payload->>'producer_run_version')::integer=producer_run_version,false))
);
CREATE TABLE agent_action_heads (
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid,
  subject_kind text NOT NULL CHECK(subject_kind IN ('case','responsibility')),
  subject_id uuid NOT NULL,
  decision_id uuid NOT NULL,
  head_version integer NOT NULL CHECK(head_version>0),
  subject_version integer NOT NULL CHECK(subject_version>0),
  stop_epoch integer NOT NULL CHECK(stop_epoch>=0),
  updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  PRIMARY KEY(tenant_id,subject_kind,subject_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,decision_id) REFERENCES agent_action_decisions(tenant_id,decision_id)
);
CREATE TABLE agent_decision_selections (
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid,
  source text NOT NULL CHECK(length(btrim(source)) BETWEEN 1 AND 512),
  source_event_id text NOT NULL CHECK(length(btrim(source_event_id)) BETWEEN 1 AND 512),
  decision_id uuid NOT NULL,
  head_version integer NOT NULL CHECK(head_version>0),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  event_id uuid NOT NULL,
  principal_id text NOT NULL DEFAULT app.current_actor_id(),
  principal_kind text NOT NULL DEFAULT current_setting('app.manager_principal_kind',true),
  recorded_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  PRIMARY KEY(tenant_id,source,source_event_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,decision_id) REFERENCES agent_action_decisions(tenant_id,decision_id),
  FOREIGN KEY(tenant_id,event_id) REFERENCES agent_manager_events(tenant_id,event_id)
);
-- 통합: app.validate_manager_decision_binding()는 원본 0143, 0144, 0146에서 차례로 정의되었다. 아래는 최종 정의(원본 0146)다.
CREATE OR REPLACE FUNCTION app.validate_manager_decision_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE scoped boolean;
BEGIN
  IF NEW.subject_kind='intent_draft' THEN
    SELECT app.manager_intent_visible(i.tenant_id,i.intent_id)
      AND (r.payload->'payload'->'scope'->>'store_id') IS NOT DISTINCT FROM NEW.store_id::text
      AND NEW.payload->'policy'=r.payload->'payload'->'policy'
      AND NEW.payload->>'compiled_authorization_digest'=r.payload->'payload'->>'compiled_authorization_digest'
      AND NEW.payload->'basis'=r.payload->'payload'->'basis'
      AND COALESCE(NEW.payload->>'business_capability_ref',NEW.payload->>'capability_ref')=r.payload->'payload'->>'capability_ref'
      INTO scoped FROM agent_intent_drafts i JOIN agent_intent_revisions r
        ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id AND r.draft_version=NEW.subject_version
      WHERE i.tenant_id=NEW.tenant_id AND i.intent_id=NEW.subject_id;
  ELSIF NEW.subject_kind='case' THEN
    SELECT c.store_id IS NOT DISTINCT FROM NEW.store_id INTO scoped FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id;
  ELSE
    SELECT r.store_id IS NOT DISTINCT FROM NEW.store_id INTO scoped FROM agent_responsibilities r
      WHERE r.tenant_id=NEW.tenant_id AND r.responsibility_id=NEW.subject_id;
  END IF;
  IF scoped IS DISTINCT FROM true OR NOT EXISTS(
    SELECT 1 FROM graph_runs g JOIN agent_manager_events e ON e.tenant_id=g.tenant_id AND e.event_id=NEW.event_id
    WHERE g.tenant_id=NEW.tenant_id AND g.run_id=NEW.producer_run_id
      AND g.store_id IS NOT DISTINCT FROM NEW.store_id AND g.snapshot_schema_version=4
      AND g.run_version=NEW.producer_run_version
      AND g.runtime_identity->'authority_context'->>'manager_subject_kind'=NEW.subject_kind
      AND g.runtime_identity->'authority_context'->>'manager_subject_id'=NEW.subject_id::text
      AND (NEW.subject_kind<>'intent_draft' OR g.runtime_identity->>'actor_id'=app.current_actor_id())
      AND (NEW.subject_kind<>'intent_draft' OR EXISTS(SELECT 1 FROM agent_intent_revisions r
        WHERE r.tenant_id=NEW.tenant_id AND r.intent_id=NEW.subject_id AND r.draft_version=NEW.subject_version
          AND r.preview_hash=g.runtime_identity->'authority_context'->>'manager_draft_preview_hash'))
      AND e.store_id IS NOT DISTINCT FROM NEW.store_id AND e.event_type='decision.accepted'
      AND e.aggregate_ref='decision:'||NEW.decision_id::text AND e.aggregate_version=NEW.decision_version
      AND e.payload_ref='decision:'||NEW.decision_id::text AND e.payload_hash=NEW.payload_hash
      AND e.policy_ref=NEW.payload->'policy'->>'policy_ref' AND e.occurred_at=(NEW.payload->>'created_at')::timestamptz
      AND e.actor_ref=app.current_actor_id() AND e.recorded_by=app.current_actor_id()
      AND e.actor_kind=CASE WHEN current_setting('app.manager_principal_kind',true)='human' THEN 'product_user' ELSE 'platform_service' END
      AND e.recorded_by_kind=current_setting('app.manager_principal_kind',true)) THEN
    RAISE EXCEPTION 'decision subject/producer/audit binding differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_decision_binding BEFORE INSERT ON agent_action_decisions
  FOR EACH ROW EXECUTE FUNCTION app.validate_manager_decision_binding();
CREATE TRIGGER manager_decision_immutable BEFORE UPDATE OR DELETE ON agent_action_decisions
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
CREATE TRIGGER manager_selection_immutable BEFORE UPDATE OR DELETE ON agent_decision_selections
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

CREATE OR REPLACE FUNCTION app.fence_manager_decision_head()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF TG_OP='UPDATE' AND ((NEW.tenant_id,NEW.store_id,NEW.subject_kind,NEW.subject_id)
      IS DISTINCT FROM (OLD.tenant_id,OLD.store_id,OLD.subject_kind,OLD.subject_id)
      OR NEW.head_version<>OLD.head_version+1) THEN
    RAISE EXCEPTION 'decision head identity/version differs' USING ERRCODE='40001';
  END IF;
  IF TG_OP='INSERT' AND NEW.head_version<>1 THEN
    RAISE EXCEPTION 'initial decision head version must be one' USING ERRCODE='40001';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_action_decisions d WHERE d.tenant_id=NEW.tenant_id
      AND d.decision_id=NEW.decision_id AND d.subject_kind=NEW.subject_kind
      AND d.subject_id=NEW.subject_id AND d.store_id IS NOT DISTINCT FROM NEW.store_id
      AND d.subject_version=NEW.subject_version AND d.stop_epoch=NEW.stop_epoch) THEN
    RAISE EXCEPTION 'decision head subject binding differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_decision_head_fence BEFORE INSERT OR UPDATE ON agent_action_heads
  FOR EACH ROW EXECUTE FUNCTION app.fence_manager_decision_head();
CREATE OR REPLACE FUNCTION app.require_manager_head_selection()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_decision_selections s JOIN agent_manager_events e
      ON e.tenant_id=s.tenant_id AND e.event_id=s.event_id JOIN agent_action_decisions d
      ON d.tenant_id=s.tenant_id AND d.decision_id=s.decision_id
      WHERE s.tenant_id=NEW.tenant_id AND s.decision_id=NEW.decision_id
        AND s.head_version=NEW.head_version AND s.store_id IS NOT DISTINCT FROM NEW.store_id
        AND s.principal_id=app.current_actor_id()
        AND s.principal_kind=current_setting('app.manager_principal_kind',true)
        AND e.aggregate_ref='decision:'||NEW.decision_id::text AND e.payload_hash=d.payload_hash
        AND e.store_id IS NOT DISTINCT FROM NEW.store_id
        AND e.event_type='decision.accepted' AND e.recorded_by=s.principal_id) THEN
    RAISE EXCEPTION 'decision head requires its atomic selection and audit' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER manager_head_selection_required AFTER INSERT OR UPDATE ON agent_action_heads
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_manager_head_selection();

ALTER TABLE agent_action_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_action_decisions FORCE ROW LEVEL SECURITY;
ALTER TABLE agent_action_heads ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_action_heads FORCE ROW LEVEL SECURITY;
ALTER TABLE agent_decision_selections ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_decision_selections FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_decision_read ON agent_action_decisions FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id) AND expires_at>statement_timestamp());
CREATE POLICY manager_decision_create ON agent_action_decisions FOR INSERT TO app
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id) AND expires_at>statement_timestamp()
    AND recorded_by=app.current_actor_id()
    AND recorded_by_kind=current_setting('app.manager_principal_kind',true));
CREATE POLICY manager_head_scope ON agent_action_heads FOR ALL TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY manager_selection_read ON agent_decision_selections FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY manager_selection_create ON agent_decision_selections FOR INSERT TO app
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id)
    AND principal_id=app.current_actor_id()
    AND principal_kind=current_setting('app.manager_principal_kind',true));
REVOKE ALL ON agent_action_decisions,agent_action_heads,agent_decision_selections FROM PUBLIC,app,authenticated;
GRANT SELECT ON agent_action_decisions,agent_decision_selections,agent_action_heads TO app;
REVOKE ALL ON FUNCTION app.validate_manager_decision_binding(),app.fence_manager_decision_head(),
  app.require_manager_head_selection() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_manager_decision_binding(),app.fence_manager_decision_head(),
  app.require_manager_head_selection() TO app;

-- Operator-provisioned tenant keys. Never seed a default; app cannot inspect or provision them.
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;
CREATE TABLE manager_decision_signing_keys (
  tenant_id uuid PRIMARY KEY REFERENCES tenants,
  key_material bytea NOT NULL CHECK(octet_length(key_material)>=32)
);
REVOKE ALL ON manager_decision_signing_keys FROM PUBLIC,app,authenticated;
CREATE OR REPLACE FUNCTION app.fence_manager_decision_key_change()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE tenant uuid;
BEGIN
  IF TG_OP='UPDATE' AND NEW.tenant_id IS DISTINCT FROM OLD.tenant_id THEN
    RAISE EXCEPTION 'decision validation key tenant is immutable' USING ERRCODE='23514';
  END IF;
  tenant := CASE WHEN TG_OP='DELETE' THEN OLD.tenant_id ELSE NEW.tenant_id END;
  PERFORM pg_advisory_xact_lock(hashtextextended(tenant::text||':manager-decision-key',0));
  IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
CREATE TRIGGER manager_decision_key_change_fence BEFORE INSERT OR UPDATE OR DELETE
  ON manager_decision_signing_keys FOR EACH ROW EXECUTE FUNCTION app.fence_manager_decision_key_change();
REVOKE ALL ON FUNCTION app.fence_manager_decision_key_change() FROM PUBLIC,app,authenticated;

-- The DB defines exact proof bytes. Entire body, caller binding and current transaction are signed.
-- A proof attests repository validation; it is NOT approval/tool/effect authority.
CREATE OR REPLACE FUNCTION app.manager_decision_envelope(p_operation text,p_body jsonb)
RETURNS text LANGUAGE sql VOLATILE SECURITY INVOKER
SET search_path=pg_catalog,app AS $$
  SELECT jsonb_build_object('schema',1,'operation',p_operation,'body',p_body,
    'transaction',txid_current()::text,'tenant',app.current_tenant_id(),
    'principal',app.current_actor_id(),'role',app.current_actor_role(),
    'principal_kind',current_setting('app.manager_principal_kind',true),
    'membership',current_setting('app.manager_membership_ref',true),
    'credential',current_setting('app.manager_credential_version',true),
    'revocation_epoch',current_setting('app.manager_revocation_epoch',true))::text
$$;
CREATE OR REPLACE FUNCTION app.require_manager_decision_proof(p_operation text,p_body jsonb,p_proof text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
DECLARE secret bytea; t uuid; s uuid;
BEGIN
  t := (p_body->'payload'->'scope'->>'tenant_id')::uuid;
  s := (p_body->'payload'->'scope'->>'store_id')::uuid;
  IF jsonb_typeof(p_body) IS DISTINCT FROM 'object'
      OR (session_user<>'app' AND current_setting('role',true)<>'app')
      OR NOT app.manager_repository_scope_allowed(t,s) THEN
    RAISE EXCEPTION 'decision proof scope/caller unavailable' USING ERRCODE='42501';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(t::text||':manager-decision-key',0));
  SELECT key_material INTO secret FROM manager_decision_signing_keys WHERE tenant_id=t;
  IF secret IS NULL OR p_proof IS NULL OR p_proof !~ '^[0-9a-f]{64}$'
      OR public.hmac(convert_to(app.manager_decision_envelope(p_operation,p_body),'UTF8'),secret,'sha256')
        IS DISTINCT FROM decode(p_proof,'hex') THEN
    RAISE EXCEPTION 'current transaction decision validation proof required' USING ERRCODE='42501';
  END IF;
END $$;
CREATE OR REPLACE FUNCTION app.append_manager_decision(p_body jsonb,p_proof text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
DECLARE p jsonb := p_body->'payload'; result jsonb; duration integer;
BEGIN
  PERFORM app.require_manager_decision_proof('append',p_body,p_proof);
  duration := (p_body->>'retention_seconds')::integer;
  IF duration IS NULL OR duration NOT BETWEEN 1 AND 31536000 THEN
    RAISE EXCEPTION 'explicit bounded decision retention required' USING ERRCODE='23514';
  END IF;
  INSERT INTO agent_action_decisions(tenant_id,store_id,decision_id,subject_kind,subject_id,
    subject_version,decision_version,stop_epoch,producer_run_id,producer_run_version,
    payload,payload_hash,event_id,retention_policy_ref,expires_at)
  VALUES ((p->'scope'->>'tenant_id')::uuid,(p->'scope'->>'store_id')::uuid,
    (p->>'decision_id')::uuid,p->>'subject_kind',(p->>'subject_id')::uuid,
    (p->>'subject_version')::integer,(p->>'decision_version')::integer,(p->>'stop_epoch')::integer,
    (p->>'producer_run_id')::uuid,(p->>'producer_run_version')::integer,p,p_body->>'payload_hash',
    (p_body->>'event_id')::uuid,p_body->>'retention_policy_ref',
    statement_timestamp()+duration*interval '1 second') RETURNING payload INTO result;
  RETURN result;
END $$;
CREATE OR REPLACE FUNCTION app.select_manager_decision(p_body jsonb,p_proof text)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
DECLARE p jsonb := p_body->'payload'; d agent_action_decisions; h agent_action_heads;
  t uuid := (p->'scope'->>'tenant_id')::uuid; s uuid := (p->'scope'->>'store_id')::uuid;
  version integer;
BEGIN
  PERFORM app.require_manager_decision_proof('select',p_body,p_proof);
  SELECT * INTO d FROM agent_action_decisions WHERE tenant_id=t AND decision_id=(p->>'decision_id')::uuid;
  IF d.payload IS DISTINCT FROM p OR d.payload_hash IS DISTINCT FROM p_body->>'payload_hash'
      OR d.expires_at<=statement_timestamp() THEN
    RAISE EXCEPTION 'selection decision unavailable' USING ERRCODE='40001';
  END IF;
  SELECT * INTO h FROM agent_action_heads WHERE tenant_id=t AND subject_kind=d.subject_kind
    AND subject_id=d.subject_id FOR UPDATE;
  IF (p_body->>'expected_head_version')::integer IS DISTINCT FROM COALESCE(h.head_version,0)
      OR (p_body->>'expected_subject_version')::integer IS DISTINCT FROM d.subject_version
      OR (p_body->>'expected_stop_epoch')::integer IS DISTINCT FROM d.stop_epoch THEN
    RAISE EXCEPTION 'decision selection CAS differs' USING ERRCODE='40001';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_manager_events e WHERE e.tenant_id=t
      AND e.event_id=(p_body->>'event_id')::uuid AND e.store_id IS NOT DISTINCT FROM s
      AND e.event_type='decision.accepted' AND e.aggregate_ref='decision:'||d.decision_id::text
      AND e.aggregate_version=d.decision_version AND e.payload_ref='decision:'||d.decision_id::text
      AND e.payload_hash=d.payload_hash AND e.policy_ref=p->'policy'->>'policy_ref'
      AND e.occurred_at=(p->>'created_at')::timestamptz
      AND e.source=p_body->>'source' AND e.source_event_id=p_body->>'source_event_id'
      AND e.actor_ref=app.current_actor_id() AND e.recorded_by=app.current_actor_id()
      AND e.actor_kind=CASE WHEN current_setting('app.manager_principal_kind',true)='human'
        THEN 'product_user' ELSE 'platform_service' END
      AND e.recorded_by_kind=current_setting('app.manager_principal_kind',true)) THEN
    RAISE EXCEPTION 'selection audit binding differs' USING ERRCODE='23503';
  END IF;
  version := COALESCE(h.head_version,0)+1;
  -- BEFORE INSERT runs even for an UPSERT that would UPDATE. Keep the strict
  -- initial-version fence and use the correct operation on the locked head.
  IF h.head_version IS NULL THEN
    INSERT INTO agent_action_heads(tenant_id,store_id,subject_kind,subject_id,decision_id,
      head_version,subject_version,stop_epoch)
    VALUES(t,s,d.subject_kind,d.subject_id,d.decision_id,version,d.subject_version,d.stop_epoch);
  ELSE
    UPDATE agent_action_heads SET decision_id=d.decision_id,head_version=version,
      subject_version=d.subject_version,stop_epoch=d.stop_epoch,updated_at=statement_timestamp()
    WHERE tenant_id=t AND subject_kind=d.subject_kind AND subject_id=d.subject_id
      AND head_version=h.head_version;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'locked decision head changed' USING ERRCODE='40001';
    END IF;
  END IF;
  INSERT INTO agent_decision_selections(tenant_id,store_id,source,source_event_id,
    decision_id,head_version,request_hash,event_id)
  VALUES(t,s,p_body->>'source',p_body->>'source_event_id',d.decision_id,version,
    p_body->>'request_hash',(p_body->>'event_id')::uuid);
  RETURN version;
END $$;

-- Latest source generation is resolved before expiry: an expired latest fact must never revive an old fact.
-- Only scoped identifier/version/time metadata is returned; expired payloads remain private.
CREATE OR REPLACE FUNCTION app.manager_current_source_basis(p_tenant uuid,p_store uuid,p_ref text)
RETURNS TABLE(event_id uuid,aggregate_version integer,observed_at timestamptz,expires_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT app.manager_repository_scope_allowed(p_tenant,p_store) THEN
    RAISE EXCEPTION 'current source scope unavailable' USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT latest.event_id,latest.aggregate_version,latest.observed_at,latest.expires_at
    FROM (SELECT DISTINCT ON (e.source,e.aggregate_ref) e.* FROM agent_manager_events e
      WHERE e.tenant_id=p_tenant AND e.store_id IS NOT DISTINCT FROM p_store AND e.correlation_ref=p_ref
        AND e.event_type IN ('source.fact_changed','source.reply_received')
      ORDER BY e.source,e.aggregate_ref,e.aggregate_version DESC,e.observed_at DESC,e.event_id DESC) latest;
END $$;
REVOKE ALL ON FUNCTION app.manager_decision_envelope(text,jsonb),
  app.require_manager_decision_proof(text,jsonb,text),app.append_manager_decision(jsonb,text),
  app.select_manager_decision(jsonb,text),app.manager_current_source_basis(uuid,uuid,text) FROM PUBLIC,app,authenticated;
GRANT EXECUTE ON FUNCTION app.manager_decision_envelope(text,jsonb),
  app.append_manager_decision(jsonb,text),app.select_manager_decision(jsonb,text),
  app.manager_current_source_basis(uuid,uuid,text) TO app;

-- Dedicated non-login function owner. It inherits scoped app reads, never the reverse.
-- Explicit writer policies preserve FORCE RLS even when the migration owner is not a superuser.
DO $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='manager_decision_writer') THEN
    CREATE ROLE manager_decision_writer NOLOGIN NOSUPERUSER NOBYPASSRLS;
  ELSIF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='manager_decision_writer'
      AND (rolcanlogin OR rolsuper OR rolbypassrls)) THEN
    RAISE EXCEPTION 'manager decision writer must be a non-login scoped role';
  END IF;
END $$;
GRANT app TO manager_decision_writer;
GRANT manager_decision_writer TO CURRENT_USER;
GRANT USAGE,CREATE ON SCHEMA app TO manager_decision_writer;
GRANT USAGE ON SCHEMA public TO manager_decision_writer;
GRANT INSERT ON agent_action_decisions,agent_decision_selections TO manager_decision_writer;
GRANT INSERT,UPDATE ON agent_action_heads TO manager_decision_writer;
REVOKE UPDATE ON manager_decision_signing_keys FROM manager_decision_writer;
GRANT SELECT ON manager_decision_signing_keys TO manager_decision_writer;
CREATE POLICY manager_decision_writer_create ON agent_action_decisions FOR INSERT TO manager_decision_writer
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id)
    AND recorded_by=app.current_actor_id()
    AND recorded_by_kind=current_setting('app.manager_principal_kind',true));
CREATE POLICY manager_head_writer ON agent_action_heads FOR ALL TO manager_decision_writer
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY manager_selection_writer_create ON agent_decision_selections FOR INSERT TO manager_decision_writer
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id)
    AND principal_id=app.current_actor_id()
    AND principal_kind=current_setting('app.manager_principal_kind',true));
CREATE POLICY manager_source_basis_writer_read ON agent_manager_events FOR SELECT TO manager_decision_writer
  USING(app.manager_repository_scope_allowed(tenant_id,store_id));
ALTER FUNCTION app.require_manager_decision_proof(text,jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.append_manager_decision(jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.select_manager_decision(jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.manager_current_source_basis(uuid,uuid,text) OWNER TO manager_decision_writer;
REVOKE CREATE ON SCHEMA app FROM manager_decision_writer;
