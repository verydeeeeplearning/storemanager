-- PLAN68 M1 intent 처리 경로: intent 초안, 확정, 업무 capability 구분, 해석, 업무 근거, 계획 결과, 입력 보존 기간, 검토 근거, 처리 heartbeat, 메시지 run 요청
-- 2026-10-04 통합: 배포한 적 없는 원본 migration 0144~0153을 실행 순서 그대로 한 파일로 통합했다.
-- 여러 번 정의된 함수는 첫 정의 위치에 최종 정의만 유지했다. 이 함수들은 모두 plpgsql이며
-- 본문을 호출 시점에 해석하므로, 뒤 구역의 테이블을 참조해도 생성 시점에 오류가 발생하지 않는다.
-- 통합 전후 스키마는 pg_dump --schema-only와 카탈로그 비교로 같음을 확인했다.
-- 원본을 이미 적용한 DB에는 이 파일을 적용할 수 없으므로, DB를 초기화한 뒤 적용해야 한다.
-- 원본 파일 대응표: docs/release/plan68/merge-consolidation-plan-20261004.md '원본 대응' 절

-- ==============================================================================
-- 원본: 0144_manager_intent_drafts.sql
-- ==============================================================================
-- PLAN68 K04: private interpretation publication only; no accepted work or dispatch.
CREATE TABLE agent_intent_drafts (
  tenant_id uuid NOT NULL,
  intent_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  source_message_id uuid NOT NULL,
  item_index integer NOT NULL CHECK(item_index BETWEEN 0 AND 19),
  source_claim_generation integer NOT NULL CHECK(source_claim_generation>0),
  current_version integer NOT NULL CHECK(current_version>0),
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  PRIMARY KEY(tenant_id,intent_id),
  UNIQUE(tenant_id,source_message_id,item_index),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id) REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,conversation_id,source_message_id) REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id)
);
CREATE TABLE agent_intent_revisions (
  tenant_id uuid NOT NULL,
  intent_id uuid NOT NULL,
  draft_version integer NOT NULL CHECK(draft_version>0),
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<65536),
  preview_hash text NOT NULL CHECK(preview_hash ~ '^[0-9a-f]{64}$'),
  PRIMARY KEY(tenant_id,intent_id,draft_version),
  FOREIGN KEY(tenant_id,intent_id) REFERENCES agent_intent_drafts,
  CHECK(COALESCE(payload->>'intent_id'=intent_id::text
    AND (payload->>'version')::integer=draft_version
    AND payload->'payload'->'scope'->>'tenant_id'=tenant_id::text,false))
);
ALTER TABLE agent_intent_drafts ADD CONSTRAINT intent_current_revision_fk
  FOREIGN KEY(tenant_id,intent_id,current_version) REFERENCES agent_intent_revisions
  DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE agent_intent_publications (
  tenant_id uuid NOT NULL,
  source_message_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  result_message_id uuid NOT NULL,
  claim_generation integer NOT NULL CHECK(claim_generation>0),
  processor_owner text NOT NULL CHECK(length(btrim(processor_owner)) BETWEEN 1 AND 512),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  published_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  PRIMARY KEY(tenant_id,source_message_id),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id) REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,conversation_id,source_message_id) REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id),
  FOREIGN KEY(tenant_id,conversation_id,result_message_id) REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id)
);
CREATE TABLE agent_intent_publication_items (
  tenant_id uuid NOT NULL,
  source_message_id uuid NOT NULL,
  item_index integer NOT NULL,
  intent_id uuid NOT NULL,
  initial_decision_id uuid NOT NULL,
  PRIMARY KEY(tenant_id,source_message_id,item_index),
  UNIQUE(tenant_id,intent_id),
  FOREIGN KEY(tenant_id,source_message_id) REFERENCES agent_intent_publications,
  FOREIGN KEY(tenant_id,intent_id) REFERENCES agent_intent_drafts,
  FOREIGN KEY(tenant_id,initial_decision_id) REFERENCES agent_action_decisions(tenant_id,decision_id)
);
CREATE OR REPLACE FUNCTION app.manager_intent_visible(p_tenant uuid,p_intent uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
  SELECT EXISTS(SELECT 1 FROM agent_intent_drafts i WHERE i.tenant_id=p_tenant AND i.intent_id=p_intent
    AND i.owner_actor_id::text=app.current_actor_id() AND i.expires_at>statement_timestamp()
    AND app.manager_conversation_visible(i.tenant_id,i.conversation_id))
$$;
REVOKE ALL ON FUNCTION app.manager_intent_visible(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_intent_visible(uuid,uuid) TO app;
CREATE OR REPLACE FUNCTION app.require_initial_intent_claim()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.current_version<>1 OR NOT EXISTS(SELECT 1 FROM agent_message_processing p
      JOIN agent_conversation_messages m ON m.tenant_id=p.tenant_id AND m.message_id=p.message_id
      JOIN agent_conversations c ON c.tenant_id=m.tenant_id AND c.conversation_id=m.conversation_id
      WHERE p.tenant_id=NEW.tenant_id AND p.message_id=NEW.source_message_id AND p.status='processing'
        AND p.claim_generation=NEW.source_claim_generation AND p.lease_until>statement_timestamp()
        AND m.role='user' AND m.conversation_id=NEW.conversation_id AND c.owner_actor_id=NEW.owner_actor_id
        AND NEW.expires_at<=c.expires_at AND c.status='active') THEN
    RAISE EXCEPTION 'intent publication requires a live private processing claim' USING ERRCODE='40001';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER initial_intent_claim BEFORE INSERT ON agent_intent_drafts
  FOR EACH ROW EXECUTE FUNCTION app.require_initial_intent_claim();
CREATE OR REPLACE FUNCTION app.require_intent_revision_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_intent_drafts i
      JOIN agent_conversation_messages m ON m.tenant_id=i.tenant_id AND m.message_id=i.source_message_id
      JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id
      WHERE i.tenant_id=NEW.tenant_id AND i.intent_id=NEW.intent_id
        AND NEW.payload->>'conversation_id'=i.conversation_id::text
        AND NEW.payload->>'owner_actor_id'=i.owner_actor_id::text
        AND NEW.payload->>'source_message_id'=i.source_message_id::text
        AND (NEW.payload->>'item_index')::integer=i.item_index
        AND (NEW.payload->>'source_claim_generation')::integer=i.source_claim_generation
        AND (NEW.payload->>'created_at')::timestamptz=i.created_at
        AND (NEW.payload->>'expires_at')::timestamptz=i.expires_at
        AND i.expires_at<=c.expires_at AND i.created_at>=m.created_at AND i.created_at<=statement_timestamp()
        AND NEW.payload->'payload'->>'objective_ref'='private-conversation:'||c.content_id::text
        AND NEW.payload->'payload'->>'kind' IN ('question','task','responsibility','change','stop')
        AND ((NEW.payload->'payload'->'scope'->>'store_id') IS NULL OR EXISTS(
          SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=i.tenant_id
          AND s.conversation_id=i.conversation_id AND s.store_id::text=NEW.payload->'payload'->'scope'->>'store_id'))
      ) THEN
    RAISE EXCEPTION 'intent revision/private source binding differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER intent_revision_binding BEFORE INSERT ON agent_intent_revisions
  FOR EACH ROW EXECUTE FUNCTION app.require_intent_revision_binding();
CREATE OR REPLACE FUNCTION app.require_atomic_intent_publication()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_intent_publication_items item
      JOIN agent_intent_publications b ON b.tenant_id=item.tenant_id AND b.source_message_id=item.source_message_id
      JOIN agent_message_processing p ON p.tenant_id=b.tenant_id AND p.message_id=b.source_message_id
      JOIN agent_action_decisions d ON d.tenant_id=item.tenant_id AND d.decision_id=item.initial_decision_id
      WHERE item.tenant_id=NEW.tenant_id AND item.intent_id=NEW.intent_id
        AND item.source_message_id=NEW.source_message_id AND item.item_index=NEW.item_index
        AND b.conversation_id=NEW.conversation_id AND b.owner_actor_id=NEW.owner_actor_id
        AND b.claim_generation=NEW.source_claim_generation AND p.claim_generation=b.claim_generation
        AND p.status='completed' AND p.result_message_id=b.result_message_id
        AND d.subject_kind='intent_draft' AND d.subject_id=NEW.intent_id AND d.subject_version=1) THEN
    RAISE EXCEPTION 'intent draft requires atomic result/decision/publication' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER atomic_intent_publication AFTER INSERT ON agent_intent_drafts
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_atomic_intent_publication();
CREATE OR REPLACE FUNCTION app.require_intent_publication_integrity()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE item_count integer; first_index integer; last_index integer;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_intent_publications b
      JOIN agent_message_processing p ON p.tenant_id=b.tenant_id AND p.message_id=b.source_message_id
      JOIN agent_conversation_messages source ON source.tenant_id=b.tenant_id AND source.message_id=b.source_message_id
      JOIN agent_conversation_messages result ON result.tenant_id=b.tenant_id AND result.message_id=b.result_message_id
      WHERE b.tenant_id=NEW.tenant_id AND b.source_message_id=NEW.source_message_id
        AND source.role='user' AND result.role='assistant'
        AND source.conversation_id=b.conversation_id AND result.conversation_id=b.conversation_id
        AND result.created_at>=source.created_at AND b.published_at>=result.created_at
        AND p.status='completed' AND p.claim_generation=b.claim_generation
        AND p.result_message_id=b.result_message_id) THEN
    RAISE EXCEPTION 'publication requires its completed user/assistant claim result' USING ERRCODE='23503';
  END IF;
  SELECT count(*),min(item_index),max(item_index) INTO item_count,first_index,last_index
    FROM agent_intent_publication_items WHERE tenant_id=NEW.tenant_id AND source_message_id=NEW.source_message_id;
  IF item_count NOT BETWEEN 1 AND 20 OR first_index<>0 OR last_index<>item_count-1 OR EXISTS(
      SELECT 1 FROM agent_intent_publication_items item
      LEFT JOIN agent_intent_drafts i ON i.tenant_id=item.tenant_id AND i.intent_id=item.intent_id
      LEFT JOIN agent_intent_revisions r ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id AND r.draft_version=i.current_version
      LEFT JOIN agent_action_decisions d ON d.tenant_id=item.tenant_id AND d.decision_id=item.initial_decision_id
      JOIN agent_intent_publications b ON b.tenant_id=item.tenant_id AND b.source_message_id=item.source_message_id
      WHERE item.tenant_id=NEW.tenant_id AND item.source_message_id=NEW.source_message_id AND (
        i.intent_id IS NULL OR r.intent_id IS NULL OR d.decision_id IS NULL
        OR i.source_message_id IS DISTINCT FROM b.source_message_id OR i.item_index<>item.item_index
        OR i.conversation_id IS DISTINCT FROM b.conversation_id OR i.owner_actor_id IS DISTINCT FROM b.owner_actor_id
        OR i.source_claim_generation<>b.claim_generation OR d.subject_kind<>'intent_draft'
        OR d.subject_id IS DISTINCT FROM i.intent_id OR d.subject_version<>i.current_version)) THEN
    RAISE EXCEPTION 'publication requires all exact draft/initial decision item links' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER intent_publication_integrity AFTER INSERT ON agent_intent_publications
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_intent_publication_integrity();
CREATE CONSTRAINT TRIGGER intent_publication_item_integrity AFTER INSERT ON agent_intent_publication_items
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_intent_publication_integrity();

DO $$ DECLARE table_name text; BEGIN
  FOREACH table_name IN ARRAY ARRAY['agent_intent_drafts','agent_intent_revisions','agent_intent_publications','agent_intent_publication_items'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',table_name);
    EXECUTE format('CREATE TRIGGER intent_metadata_immutable BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation()',table_name);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,app,authenticated',table_name);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO app',table_name);
  END LOOP;
END $$;
CREATE POLICY private_intent_owner ON agent_intent_drafts FOR ALL TO app
  USING(app.manager_intent_visible(tenant_id,intent_id))
  WITH CHECK(owner_actor_id::text=app.current_actor_id() AND app.manager_conversation_visible(tenant_id,conversation_id));
CREATE POLICY private_intent_revision ON agent_intent_revisions FOR ALL TO app
  USING(app.manager_intent_visible(tenant_id,intent_id)) WITH CHECK(app.manager_intent_visible(tenant_id,intent_id));
CREATE POLICY private_intent_publication ON agent_intent_publications FOR ALL TO app
  USING(owner_actor_id::text=app.current_actor_id() AND app.manager_conversation_visible(tenant_id,conversation_id))
  WITH CHECK(owner_actor_id::text=app.current_actor_id() AND app.manager_conversation_visible(tenant_id,conversation_id));
CREATE POLICY private_intent_publication_item ON agent_intent_publication_items FOR ALL TO app
  USING(app.manager_intent_visible(tenant_id,intent_id)) WITH CHECK(app.manager_intent_visible(tenant_id,intent_id));

-- Real draft subject; never broaden dispatch selection to these private proposals.
ALTER TABLE agent_action_decisions DROP CONSTRAINT agent_action_decisions_subject_kind_check;
ALTER TABLE agent_action_decisions ADD CONSTRAINT agent_action_decisions_subject_kind_check
  CHECK(subject_kind IN ('case','responsibility','intent_draft'));
ALTER TABLE agent_action_decisions ADD COLUMN intent_id uuid GENERATED ALWAYS AS
  (CASE WHEN subject_kind='intent_draft' THEN subject_id END) STORED;
ALTER TABLE agent_action_decisions ADD CONSTRAINT decision_intent_revision_fk
  FOREIGN KEY(tenant_id,intent_id,subject_version) REFERENCES agent_intent_revisions(tenant_id,intent_id,draft_version);
-- These policies constrain app and inherited writer reads/creates to the private owner.
CREATE POLICY private_intent_decision_read ON agent_action_decisions AS RESTRICTIVE FOR SELECT TO app
  USING(subject_kind<>'intent_draft' OR app.manager_intent_visible(tenant_id,subject_id));
CREATE POLICY private_intent_decision_create ON agent_action_decisions AS RESTRICTIVE FOR INSERT TO manager_decision_writer
  WITH CHECK(subject_kind<>'intent_draft' OR app.manager_intent_visible(tenant_id,subject_id));
-- 통합: 원본 0144의 app.validate_manager_decision_binding() 재정의는 원본 0146 정의로 대체되므로 제거했다. 최종 정의는 0139_manager_conversation_foundation.sql의 원본 0143 구역에 있다.
REVOKE ALL ON FUNCTION app.require_initial_intent_claim(),app.require_atomic_intent_publication(),
  app.require_intent_revision_binding(),app.require_intent_publication_integrity() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_initial_intent_claim(),app.require_atomic_intent_publication(),
  app.require_intent_revision_binding(),app.require_intent_publication_integrity() TO app;

-- ==============================================================================
-- 원본: 0145_manager_intent_acceptance.sql
-- ==============================================================================
-- PLAN68 K04: human confirm authority and independent operational work snapshots.
CREATE TABLE agent_intent_commands (
  tenant_id uuid NOT NULL REFERENCES tenants,
  command_receipt_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  signing_store_id uuid,
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  response jsonb NOT NULL CHECK(jsonb_typeof(response)='object' AND pg_column_size(response)<65536),
  created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,command_receipt_id),
  UNIQUE(tenant_id,actor_id,idempotency_key),
  FOREIGN KEY(tenant_id,actor_id) REFERENCES users(tenant_id,id),
  FOREIGN KEY(tenant_id,signing_store_id) REFERENCES stores(tenant_id,id)
);
CREATE TABLE agent_accepted_intent_snapshots (
  tenant_id uuid NOT NULL REFERENCES tenants,
  snapshot_id uuid NOT NULL,
  store_id uuid NOT NULL,
  accepted_by uuid NOT NULL,
  command_receipt_id uuid NOT NULL,
  intent_id uuid NOT NULL,
  draft_version integer NOT NULL CHECK(draft_version>0),
  item_index integer NOT NULL CHECK(item_index BETWEEN 0 AND 19),
  source_message_tombstone_id uuid NOT NULL,
  review_hash text NOT NULL CHECK(review_hash ~ '^[0-9a-f]{64}$'),
  initial_decision_id uuid NOT NULL,
  producer_run_id uuid NOT NULL,
  producer_run_version integer NOT NULL CHECK(producer_run_version>=0),
  case_id uuid NOT NULL,
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<65536),
  accepted_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>accepted_at AND expires_at<=accepted_at+interval '31536000 seconds'),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  PRIMARY KEY(tenant_id,snapshot_id),
  UNIQUE(tenant_id,intent_id,draft_version),
  UNIQUE(tenant_id,case_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,accepted_by) REFERENCES users(tenant_id,id),
  FOREIGN KEY(tenant_id,command_receipt_id) REFERENCES agent_intent_commands DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,producer_run_id) REFERENCES graph_runs(tenant_id,run_id),
  CHECK(COALESCE(payload->>'snapshot_id'=snapshot_id::text
    AND payload->'scope'->>'tenant_id'=tenant_id::text AND payload->'scope'->>'store_id'=store_id::text
    AND payload->>'accepted_by'=accepted_by::text AND payload->>'command_receipt_id'=command_receipt_id::text
    AND payload->>'intent_id'=intent_id::text AND (payload->>'draft_version')::integer=draft_version
    AND (payload->>'item_index')::integer=item_index
    AND payload->>'source_message_tombstone_id'=source_message_tombstone_id::text
    AND payload->>'review_hash'=review_hash AND payload->>'initial_decision_id'=initial_decision_id::text
    AND payload->>'producer_run_id'=producer_run_id::text AND (payload->>'producer_run_version')::integer=producer_run_version
    AND payload->>'case_id'=case_id::text AND (payload->>'accepted_at')::timestamptz=accepted_at
    AND (payload->>'expires_at')::timestamptz=expires_at AND payload->>'retention_policy_ref'=retention_policy_ref,false))
);
-- Source IDs are tombstones/provenance, not FKs to expiring private content/drafts.
CREATE TABLE agent_accepted_intent_links (
  tenant_id uuid NOT NULL,
  command_receipt_id uuid NOT NULL,
  outcome_index integer NOT NULL CHECK(outcome_index BETWEEN 0 AND 19),
  snapshot_id uuid NOT NULL,
  case_id uuid NOT NULL,
  decision_id uuid NOT NULL,
  PRIMARY KEY(tenant_id,command_receipt_id,outcome_index),
  FOREIGN KEY(tenant_id,command_receipt_id) REFERENCES agent_intent_commands DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY(tenant_id,snapshot_id) REFERENCES agent_accepted_intent_snapshots,
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,decision_id) REFERENCES agent_action_decisions(tenant_id,decision_id)
);
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['agent_intent_commands','agent_accepted_intent_snapshots','agent_accepted_intent_links'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
    EXECUTE format('CREATE TRIGGER accepted_intent_immutable BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation()',t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,app,authenticated',t);
    EXECUTE format('GRANT SELECT ON %I TO app',t);
  END LOOP;
END $$;
GRANT INSERT ON agent_intent_commands,agent_accepted_intent_snapshots TO manager_decision_writer;
GRANT INSERT ON agent_accepted_intent_links TO app;
CREATE POLICY intent_command_owner ON agent_intent_commands FOR SELECT TO app
  USING(actor_id::text=app.current_actor_id() AND app.manager_conversation_member(tenant_id,signing_store_id));
CREATE POLICY accepted_goal_owner_service ON agent_accepted_intent_snapshots FOR SELECT TO app
  USING(expires_at>statement_timestamp() AND app.manager_repository_scope_allowed(tenant_id,store_id)
    AND (accepted_by::text=app.current_actor_id() OR current_setting('app.manager_principal_kind',true)='service'));
CREATE POLICY accepted_link_owner ON agent_accepted_intent_links FOR ALL TO app
  USING(EXISTS(SELECT 1 FROM agent_intent_commands c WHERE c.tenant_id=agent_accepted_intent_links.tenant_id
    AND c.command_receipt_id=agent_accepted_intent_links.command_receipt_id))
  WITH CHECK(EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s WHERE s.tenant_id=agent_accepted_intent_links.tenant_id
    AND s.snapshot_id=agent_accepted_intent_links.snapshot_id AND s.case_id=agent_accepted_intent_links.case_id));
CREATE POLICY accepted_goal_writer ON agent_accepted_intent_snapshots FOR ALL TO manager_decision_writer
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id) AND accepted_by::text=app.current_actor_id());
CREATE POLICY intent_command_writer ON agent_intent_commands FOR ALL TO manager_decision_writer
  USING(actor_id::text=app.current_actor_id()) WITH CHECK(actor_id::text=app.current_actor_id());

CREATE OR REPLACE FUNCTION app.manager_acceptance_owner_lookup(p_tenant uuid,p_intent uuid,p_version integer)
RETURNS TABLE(snapshot_id uuid,store_id uuid) LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$ BEGIN
  RETURN QUERY SELECT s.snapshot_id,s.store_id FROM agent_accepted_intent_snapshots s
    WHERE s.tenant_id=p_tenant AND s.intent_id=p_intent AND s.draft_version=p_version
      AND s.accepted_by::text=app.current_actor_id() AND s.expires_at>statement_timestamp()
      AND app.manager_conversation_member(s.tenant_id,s.store_id);
END $$;
CREATE OR REPLACE FUNCTION app.manager_intent_handoff_metadata(p_tenant uuid,p_snapshot uuid,p_case uuid)
RETURNS TABLE(snapshot_id uuid,store_id uuid,accepted_by uuid,intent_id uuid,draft_version integer,item_index integer,
  review_hash text,initial_decision_id uuid,producer_run_id uuid,producer_run_version integer,
  case_id uuid,accepted_at timestamptz,expires_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$ BEGIN
  RETURN QUERY SELECT s.snapshot_id,s.store_id,s.accepted_by,s.intent_id,s.draft_version,s.item_index,
    s.review_hash,s.initial_decision_id,s.producer_run_id,s.producer_run_version,s.case_id,s.accepted_at,s.expires_at
    FROM agent_accepted_intent_snapshots s WHERE s.tenant_id=p_tenant AND s.snapshot_id=p_snapshot AND s.case_id=p_case
      AND s.expires_at>statement_timestamp() AND app.manager_repository_scope_allowed(s.tenant_id,s.store_id)
      AND (s.accepted_by::text=app.current_actor_id() OR current_setting('app.manager_principal_kind',true)='service');
END $$;
CREATE OR REPLACE FUNCTION app.append_accepted_manager_intent(p_body jsonb,p_proof text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE p jsonb:=p_body->'payload'; initial agent_action_decisions;
BEGIN
  PERFORM app.require_manager_decision_proof('accept_intent',p_body,p_proof);
  IF current_setting('app.manager_principal_kind',true)<>'human' OR p->>'accepted_by'<>app.current_actor_id()
      OR NOT EXISTS(SELECT 1 FROM agent_intent_drafts i JOIN agent_intent_revisions r
        ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id AND r.draft_version=i.current_version
        WHERE i.tenant_id=(p->'scope'->>'tenant_id')::uuid AND i.intent_id=(p->>'intent_id')::uuid
          AND i.current_version=(p->>'draft_version')::integer AND r.preview_hash=p->>'review_hash'
          AND i.owner_actor_id::text=app.current_actor_id() AND i.item_index=(p->>'item_index')::integer
          AND i.source_message_id::text=p->>'source_message_tombstone_id'
          AND r.payload->'payload'=p->'reviewed_payload' AND r.payload->'payload'->>'kind'='task'
          AND r.payload->'payload'->'ambiguity_codes'='[]'::jsonb) THEN
    RAISE EXCEPTION 'human accepted goal requires exact current private review' USING ERRCODE='42501';
  END IF;
  SELECT * INTO initial FROM agent_action_decisions WHERE tenant_id=(p->'scope'->>'tenant_id')::uuid
    AND decision_id=(p->>'initial_decision_id')::uuid;
  IF initial.subject_kind IS DISTINCT FROM 'intent_draft' OR initial.subject_id::text IS DISTINCT FROM p->>'intent_id'
      OR initial.subject_version IS DISTINCT FROM (p->>'draft_version')::integer
      OR initial.producer_run_id::text IS DISTINCT FROM p->>'producer_run_id'
      OR initial.producer_run_version IS DISTINCT FROM (p->>'producer_run_version')::integer
      OR initial.store_id::text IS DISTINCT FROM p->'scope'->>'store_id' THEN
    RAISE EXCEPTION 'accepted initial decision provenance differs' USING ERRCODE='23503';
  END IF;
  INSERT INTO agent_accepted_intent_snapshots(tenant_id,snapshot_id,store_id,accepted_by,command_receipt_id,intent_id,
    draft_version,item_index,source_message_tombstone_id,review_hash,initial_decision_id,producer_run_id,
    producer_run_version,case_id,payload,accepted_at,expires_at,retention_policy_ref)
  VALUES((p->'scope'->>'tenant_id')::uuid,(p->>'snapshot_id')::uuid,(p->'scope'->>'store_id')::uuid,
    (p->>'accepted_by')::uuid,(p->>'command_receipt_id')::uuid,(p->>'intent_id')::uuid,(p->>'draft_version')::integer,
    (p->>'item_index')::integer,(p->>'source_message_tombstone_id')::uuid,p->>'review_hash',(p->>'initial_decision_id')::uuid,
    (p->>'producer_run_id')::uuid,(p->>'producer_run_version')::integer,(p->>'case_id')::uuid,p,
    (p->>'accepted_at')::timestamptz,(p->>'expires_at')::timestamptz,p->>'retention_policy_ref');
  RETURN p;
END $$;
CREATE OR REPLACE FUNCTION app.append_manager_intent_command(p_body jsonb,p_proof text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE r jsonb:=p_body->'response'; BEGIN
  PERFORM app.require_manager_decision_proof('confirm_command',p_body,p_proof);
  IF current_setting('app.manager_principal_kind',true)<>'human' OR r->>'actor_id'<>app.current_actor_id()
      OR r->>'tenant_id' IS DISTINCT FROM p_body->'payload'->'scope'->>'tenant_id' THEN
    RAISE EXCEPTION 'confirm command requires actual human caller' USING ERRCODE='42501';
  END IF;
  INSERT INTO agent_intent_commands(tenant_id,command_receipt_id,actor_id,signing_store_id,idempotency_key,request_hash,response,created_at)
  VALUES((r->>'tenant_id')::uuid,(r->>'command_receipt_id')::uuid,(r->>'actor_id')::uuid,
    (p_body->'payload'->'scope'->>'store_id')::uuid,r->>'idempotency_key',r->>'request_hash',r,(r->>'created_at')::timestamptz);
  RETURN r;
END $$;

ALTER TABLE agent_action_decisions ADD COLUMN producer_handoff_ref uuid GENERATED ALWAYS AS
  (NULLIF(payload->>'producer_handoff_ref','')::uuid) STORED;
ALTER TABLE agent_action_decisions ADD CONSTRAINT accepted_decision_handoff_fk
  FOREIGN KEY(tenant_id,producer_handoff_ref) REFERENCES agent_accepted_intent_snapshots;
DROP TRIGGER manager_decision_binding ON agent_action_decisions;
CREATE TRIGGER manager_decision_binding BEFORE INSERT ON agent_action_decisions
  FOR EACH ROW WHEN((NEW.payload->>'producer_handoff_ref') IS NULL) EXECUTE FUNCTION app.validate_manager_decision_binding();
-- 통합: app.validate_accepted_decision_handoff()는 원본 0145, 0151에서 차례로 정의되었다. 아래는 최종 정의(원본 0151)다.
CREATE OR REPLACE FUNCTION app.validate_accepted_decision_handoff()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s JOIN graph_runs g
      ON g.tenant_id=s.tenant_id AND g.run_id=s.producer_run_id
      JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id
      JOIN agent_manager_events e ON e.tenant_id=NEW.tenant_id AND e.event_id=NEW.event_id
      WHERE s.tenant_id=NEW.tenant_id AND s.snapshot_id=(NEW.payload->>'producer_handoff_ref')::uuid
        AND NEW.subject_kind='case' AND NEW.subject_id=s.case_id AND NEW.store_id=s.store_id
        AND NEW.producer_run_id=s.producer_run_id AND NEW.producer_run_version=s.producer_run_version
        AND NEW.payload->>'supersedes_decision_id'=s.initial_decision_id::text
        AND g.snapshot_schema_version=4 AND (
          (g.capability<>'mgr01' AND g.run_version=s.producer_run_version) OR
          (g.capability='mgr01' AND g.stop_requested_at IS NULL AND (
            (g.status IN ('planning','running') AND g.run_version=s.producer_run_version
              AND g.lease_owner IS NOT NULL AND g.lease_expires_at>clock_timestamp()) OR
            (g.status='completed' AND g.termination_reason='completed'
              AND g.lease_owner IS NULL AND g.lease_expires_at IS NULL
              AND g.run_version>=s.producer_run_version))))
        AND g.runtime_identity->'authority_context'->>'manager_subject_kind'='intent_draft'
        AND g.runtime_identity->'authority_context'->>'manager_subject_id'=s.intent_id::text
        AND g.runtime_identity->'authority_context'->>'manager_draft_preview_hash'=s.review_hash
        AND g.runtime_identity->>'actor_id'=s.accepted_by::text
        AND c.source_type='manager_intent' AND c.goal_ref='accepted-intent:'||s.snapshot_id::text
        AND NEW.payload->'policy'=s.payload->'reviewed_payload'->'policy'
        AND NEW.payload->>'compiled_authorization_digest'=s.payload->'reviewed_payload'->>'compiled_authorization_digest'
        AND e.store_id=NEW.store_id AND e.event_type='decision.accepted'
        AND e.aggregate_ref='decision:'||NEW.decision_id::text AND e.aggregate_version=NEW.decision_version
        AND e.payload_ref='decision:'||NEW.decision_id::text AND e.payload_hash=NEW.payload_hash
        AND e.policy_ref=NEW.payload->'policy'->>'policy_ref' AND e.occurred_at=(NEW.payload->>'created_at')::timestamptz
        AND e.actor_ref=app.current_actor_id() AND e.recorded_by=app.current_actor_id()
        AND e.recorded_by_kind=current_setting('app.manager_principal_kind',true)
        AND e.actor_kind=CASE WHEN current_setting('app.manager_principal_kind',true)='human' THEN 'product_user' ELSE 'platform_service' END) THEN
    RAISE EXCEPTION 'accepted producer handoff/audit differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER accepted_decision_handoff BEFORE INSERT ON agent_action_decisions
  FOR EACH ROW WHEN((NEW.payload->>'producer_handoff_ref') IS NOT NULL) EXECUTE FUNCTION app.validate_accepted_decision_handoff();
CREATE OR REPLACE FUNCTION app.require_accepted_intent_bundle()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE cmd uuid; receipt agent_intent_commands; outcome jsonb; idx integer; BEGIN
  cmd:=NEW.command_receipt_id;
  SELECT * INTO receipt FROM agent_intent_commands r
    WHERE r.tenant_id=NEW.tenant_id AND r.command_receipt_id=cmd;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'accepted work requires its command receipt' USING ERRCODE='23503';
  END IF;
  IF NOT COALESCE(receipt.response->>'command_receipt_id'=cmd::text
      AND receipt.response->>'tenant_id'=receipt.tenant_id::text
      AND receipt.response->>'actor_id'=receipt.actor_id::text
      AND receipt.response->>'idempotency_key'=receipt.idempotency_key
      AND receipt.response->>'request_hash'=receipt.request_hash
      AND (receipt.response->>'created_at')::timestamptz=receipt.created_at
      AND jsonb_typeof(receipt.response->'outcomes')='array',false)
      OR jsonb_array_length(receipt.response->'outcomes') NOT BETWEEN 1 AND 20 THEN
    RAISE EXCEPTION 'command response differs from its canonical receipt' USING ERRCODE='23503';
  END IF;
  FOR outcome,idx IN SELECT item.value,(item.ordinality-1)::integer
      FROM jsonb_array_elements(receipt.response->'outcomes') WITH ORDINALITY item LOOP
    IF outcome->>'status'='accepted' THEN
      IF NOT EXISTS(SELECT 1 FROM agent_accepted_intent_links l
          JOIN agent_accepted_intent_snapshots s ON s.tenant_id=l.tenant_id AND s.snapshot_id=l.snapshot_id
          LEFT JOIN agent_action_decisions d ON d.tenant_id=l.tenant_id AND d.decision_id=l.decision_id
          LEFT JOIN agent_action_heads h ON h.tenant_id=d.tenant_id AND h.subject_kind=d.subject_kind AND h.subject_id=d.subject_id
          WHERE l.tenant_id=receipt.tenant_id AND l.command_receipt_id=cmd AND l.outcome_index=idx
            AND l.snapshot_id::text=outcome->>'snapshot_id' AND l.case_id::text=outcome->>'case_id'
            AND l.decision_id::text=outcome->>'decision_id' AND s.case_id=l.case_id
            AND s.accepted_by=receipt.actor_id AND s.intent_id::text=outcome->>'intent_id'
            AND s.draft_version=(outcome->>'draft_version')::integer
            AND s.accepted_at=(outcome->>'accepted_at')::timestamptz
            AND outcome->>'reason_code' IS NULL
            AND ((s.command_receipt_id=cmd AND d.subject_kind='case' AND d.subject_id=l.case_id
                AND d.producer_handoff_ref=s.snapshot_id AND h.decision_id=d.decision_id)
              OR (s.command_receipt_id<>cmd AND EXISTS(SELECT 1 FROM agent_accepted_intent_links original
                WHERE original.tenant_id=s.tenant_id AND original.command_receipt_id=s.command_receipt_id
                  AND original.snapshot_id=s.snapshot_id AND original.case_id=s.case_id
                  AND original.decision_id=l.decision_id)))) THEN
        RAISE EXCEPTION 'accepted response requires its exact work link and provenance' USING ERRCODE='23503';
      END IF;
    ELSIF outcome->>'status' IN ('needs_review','unsupported') THEN
      IF outcome->>'snapshot_id' IS NOT NULL OR outcome->>'case_id' IS NOT NULL
          OR outcome->>'decision_id' IS NOT NULL OR outcome->>'accepted_at' IS NOT NULL
          OR NULLIF(btrim(outcome->>'reason_code'),'') IS NULL
          OR EXISTS(SELECT 1 FROM agent_accepted_intent_links l WHERE l.tenant_id=receipt.tenant_id
            AND l.command_receipt_id=cmd AND l.outcome_index=idx) THEN
        RAISE EXCEPTION 'nonaccepted response cannot claim work' USING ERRCODE='23503';
      END IF;
    ELSE
      RAISE EXCEPTION 'command outcome status is unsupported' USING ERRCODE='23503';
    END IF;
  END LOOP;
  IF EXISTS(SELECT 1 FROM agent_accepted_intent_links l WHERE l.tenant_id=receipt.tenant_id
        AND l.command_receipt_id=cmd AND l.outcome_index>=jsonb_array_length(receipt.response->'outcomes'))
      OR (SELECT count(DISTINCT value->>'intent_id') FROM jsonb_array_elements(receipt.response->'outcomes'))
        <>jsonb_array_length(receipt.response->'outcomes')
      OR EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s WHERE s.tenant_id=NEW.tenant_id AND s.command_receipt_id=cmd
        AND NOT EXISTS(SELECT 1 FROM agent_accepted_intent_links l WHERE l.tenant_id=s.tenant_id
          AND l.snapshot_id=s.snapshot_id AND l.command_receipt_id=cmd)) THEN
    RAISE EXCEPTION 'accepted work requires atomic receipt/snapshot/Case/selected decision' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER accepted_command_bundle AFTER INSERT ON agent_intent_commands
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_accepted_intent_bundle();
CREATE CONSTRAINT TRIGGER accepted_snapshot_bundle AFTER INSERT ON agent_accepted_intent_snapshots
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_accepted_intent_bundle();
CREATE CONSTRAINT TRIGGER accepted_link_bundle AFTER INSERT ON agent_accepted_intent_links
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_accepted_intent_bundle();
CREATE OR REPLACE FUNCTION app.require_manager_intent_case_snapshot()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s
      WHERE s.tenant_id=NEW.tenant_id AND s.case_id=NEW.case_id AND s.store_id=NEW.store_id
        AND NEW.source_ref='accepted-intent:'||s.snapshot_id::text
        AND NEW.goal_ref=NEW.source_ref
        AND NEW.feature_id=s.payload->'reviewed_payload'->>'feature_id'
        AND NEW.primary_capability_id=s.payload->'reviewed_payload'->>'capability_ref') THEN
    RAISE EXCEPTION 'intent Case requires its exact accepted operational snapshot' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER accepted_case_snapshot AFTER INSERT ON manager_cases
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.source_type='manager_intent')
  EXECUTE FUNCTION app.require_manager_intent_case_snapshot();
REVOKE ALL ON FUNCTION app.append_accepted_manager_intent(jsonb,text),app.append_manager_intent_command(jsonb,text),
  app.manager_acceptance_owner_lookup(uuid,uuid,integer),app.manager_intent_handoff_metadata(uuid,uuid,uuid),
  app.validate_accepted_decision_handoff(),app.require_accepted_intent_bundle(),
  app.require_manager_intent_case_snapshot() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.append_accepted_manager_intent(jsonb,text),app.append_manager_intent_command(jsonb,text),
  app.manager_acceptance_owner_lookup(uuid,uuid,integer),app.manager_intent_handoff_metadata(uuid,uuid,uuid),
  app.validate_accepted_decision_handoff(),app.require_accepted_intent_bundle(),
  app.require_manager_intent_case_snapshot() TO app;
GRANT CREATE ON SCHEMA app TO manager_decision_writer;
ALTER FUNCTION app.append_accepted_manager_intent(jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.append_manager_intent_command(jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.manager_acceptance_owner_lookup(uuid,uuid,integer) OWNER TO manager_decision_writer;
ALTER FUNCTION app.manager_intent_handoff_metadata(uuid,uuid,uuid) OWNER TO manager_decision_writer;
REVOKE CREATE ON SCHEMA app FROM manager_decision_writer;

-- ==============================================================================
-- 원본: 0146_manager_business_capability.sql
-- ==============================================================================
-- PLAN68: manager runtime provenance is distinct from the business capability owner.
-- Existing non-manager payloads remain byte-compatible; no runtime admission or effects.
ALTER TABLE agent_action_decisions ADD CONSTRAINT manager_business_capability_shape CHECK(
  coalesce((payload->>'capability_ref'='mgr01' AND
    payload->>'business_capability_ref' IN ('peo01','mon02','mon03')) OR
    (payload->>'capability_ref'<>'mgr01' AND payload->>'business_capability_ref' IS NULL),false));

CREATE OR REPLACE FUNCTION app.validate_manager_business_capability_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
DECLARE feature text; business text; expected text; required_business text;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM graph_runs g WHERE g.tenant_id=NEW.tenant_id
      AND g.run_id=NEW.producer_run_id AND g.capability=NEW.payload->>'capability_ref') THEN
    RAISE EXCEPTION 'decision runtime capability differs from its producer' USING ERRCODE='23503';
  END IF;
  IF NEW.payload->>'capability_ref'<>'mgr01' THEN RETURN NEW; END IF;
  business:=NEW.payload->>'business_capability_ref';
  IF NEW.subject_kind='intent_draft' THEN
    SELECT r.payload->'payload'->>'feature_id',r.payload->'payload'->>'capability_ref'
      INTO feature,expected FROM agent_intent_revisions r WHERE r.tenant_id=NEW.tenant_id
      AND r.intent_id=NEW.subject_id AND r.draft_version=NEW.subject_version;
  ELSIF NEW.subject_kind='case' THEN
    SELECT c.feature_id,c.primary_capability_id INTO feature,expected FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id;
  ELSE
    RAISE EXCEPTION 'manager responsibility business binding is not assembled' USING ERRCODE='42501';
  END IF;
  required_business:=CASE feature WHEN 'F03' THEN 'peo01' WHEN 'F05' THEN 'mon02' WHEN 'F06' THEN 'mon03' END;
  IF business IS DISTINCT FROM expected OR business IS DISTINCT FROM required_business THEN
    RAISE EXCEPTION 'manager decision business owner differs from its subject' USING ERRCODE='23503';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM graph_runs g WHERE g.tenant_id=NEW.tenant_id
      AND g.run_id=NEW.producer_run_id
      AND g.runtime_identity->'authority_context'->>'manager_feature_id'=feature
      AND g.runtime_identity->'authority_context'->>'manager_stage'='plan'
      AND g.runtime_identity->'authority_context'->>'manager_instruction_ref'=
        (CASE feature WHEN 'F03' THEN 'manager.staffing.v1' WHEN 'F05' THEN 'manager.margin.v1'
          WHEN 'F06' THEN 'manager.grants.v1' END)
      AND g.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1') THEN
    RAISE EXCEPTION 'manager decision producer workload/profile differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_business_capability_binding BEFORE INSERT ON agent_action_decisions
  FOR EACH ROW EXECUTE FUNCTION app.validate_manager_business_capability_binding();

-- 통합: 원본 0146의 app.validate_manager_decision_binding() 재정의는 최종 정의이며, 0139_manager_conversation_foundation.sql의 원본 0143 구역으로 이동했다.

-- ==============================================================================
-- 원본: 0147_manager_interpretation_checkpoint.sql
-- ==============================================================================
-- Private stage checkpoint only. No accepted work, processing settlement or external effect.
CREATE TABLE agent_message_interpretations (
  tenant_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  message_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  claim_generation integer NOT NULL CHECK(claim_generation>0),
  input_sha256 text NOT NULL CHECK(input_sha256 ~ '^[0-9a-f]{64}$'),
  producer_run_id uuid NOT NULL,
  producer_run_version integer NOT NULL CHECK(producer_run_version>=0),
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<65536),
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  PRIMARY KEY(tenant_id,message_id,claim_generation),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id) REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,conversation_id,message_id) REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id),
  FOREIGN KEY(tenant_id,producer_run_id) REFERENCES graph_runs(tenant_id,run_id),
  CHECK(COALESCE(payload->'scope'->>'tenant_id'=tenant_id::text
    AND payload->>'conversation_id'=conversation_id::text
    AND payload->>'message_id'=message_id::text
    AND payload->>'owner_actor_id'=owner_actor_id::text
    AND (payload->>'claim_generation')::integer=claim_generation
    AND payload->>'input_sha256'=input_sha256
    AND payload->>'producer_run_id'=producer_run_id::text
    AND (payload->>'producer_run_version')::integer=producer_run_version
    AND (payload->>'created_at')::timestamptz=created_at
    AND (payload->>'expires_at')::timestamptz=expires_at
    AND jsonb_typeof(payload->'items')='array'
    AND jsonb_array_length(payload->'items') BETWEEN 1 AND 20,false))
);
-- 통합: app.require_manager_interpretation_claim()는 원본 0147, 0148, 0150에서 차례로 정의되었다. 아래는 최종 정의(원본 0150)다.
CREATE OR REPLACE FUNCTION app.require_manager_interpretation_claim()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  item jsonb;
  target text;
  prepared_at timestamptz;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_message_processing p
      JOIN agent_conversation_messages m ON m.tenant_id=p.tenant_id AND m.message_id=p.message_id
      JOIN agent_conversation_contents content ON content.tenant_id=m.tenant_id AND content.content_id=m.content_id
      JOIN agent_conversations c ON c.tenant_id=m.tenant_id AND c.conversation_id=m.conversation_id
      JOIN graph_runs r ON r.tenant_id=p.tenant_id AND r.run_id=NEW.producer_run_id
      WHERE p.tenant_id=NEW.tenant_id AND p.message_id=NEW.message_id
        AND p.status='processing' AND p.claim_generation=NEW.claim_generation
        AND p.lease_until>clock_timestamp() AND m.role='user'
        AND c.conversation_id=NEW.conversation_id AND c.owner_actor_id=NEW.owner_actor_id
        AND c.status='active' AND content.expires_at>clock_timestamp()
        AND NEW.created_at>=m.created_at AND NEW.created_at<=clock_timestamp()
        AND NEW.expires_at<=LEAST(c.expires_at,content.expires_at)
        AND r.capability='mgr01' AND r.status IN ('planning','running') AND r.snapshot_schema_version=4
        AND r.run_version=NEW.producer_run_version AND r.lease_owner IS NOT NULL
        AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
        AND r.runtime_identity->>'tenant_id'=NEW.tenant_id::text
        AND r.runtime_identity->>'run_id'=NEW.producer_run_id::text
        AND r.runtime_identity->>'actor_id'=NEW.owner_actor_id::text
        AND r.runtime_identity->>'caller_actor_id'=NEW.owner_actor_id::text
        AND r.runtime_identity->>'auth_type'='on_behalf_of'
        AND r.runtime_identity->>'actor_role' IN ('owner','hq_admin','store_manager')
        AND (r.runtime_identity->>'store_id') IS NOT DISTINCT FROM (NEW.payload->'scope'->>'store_id')
        AND r.runtime_identity->'authority_context'->>'manager_stage'='interpret'
        AND r.runtime_identity->'authority_context'->>'manager_instruction_ref'='manager.intake.v1'
        AND r.runtime_identity->'authority_context'->>'manager_feature_id' IS NULL
        AND r.runtime_identity->'authority_context'->>'manager_message_id'=NEW.message_id::text
        AND (r.runtime_identity->'authority_context'->>'manager_claim_generation')::integer=NEW.claim_generation
        AND r.runtime_identity->'authority_context'->>'manager_input_sha256'=NEW.input_sha256
        AND r.runtime_identity->'authority_context'->>'manager_processor_owner'=p.lease_owner
        AND (r.runtime_identity->'authority_context'->>'manager_input_expires_at')::timestamptz=NEW.expires_at
        AND ((NEW.payload->'scope'->>'store_id') IS NULL OR EXISTS(
          SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=NEW.tenant_id
            AND s.conversation_id=NEW.conversation_id
            AND s.store_id::text=NEW.payload->'scope'->>'store_id'))
        AND r.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1'
        AND r.policy_snapshot->>'trace_policy_ref'='metrics-only-v1'
        AND r.policy_snapshot->>'delegation_policy_ref'='delegation-policy:not-a-delegated-run'
        AND r.policy_snapshot->'allowed_tools'='{}'::jsonb
        AND r.policy_snapshot->'allowed_a0_actions'='[]'::jsonb) THEN
    RAISE EXCEPTION 'classification requires live private source and interpretation producer' USING ERRCODE='40001';
  END IF;
  SELECT (r.runtime_identity->'authority_context'->>'manager_input_prepared_at')::timestamptz
    INTO prepared_at FROM graph_runs r WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.producer_run_id;
  FOR item IN SELECT jsonb_array_elements(NEW.payload->'items') LOOP
    IF NOT COALESCE(jsonb_typeof(item)='object'
        AND item-ARRAY['kind','workload','work_summary','target_refs','ambiguity_codes','due_at','business_date']='{}'::jsonb
        AND item->>'kind' IN ('question','task','responsibility','change','stop')
        AND item->>'workload' IN ('staffing','margin','grants','unsupported')
        AND jsonb_typeof(item->'work_summary')='string'
        AND octet_length(item->>'work_summary') BETWEEN 1 AND 2000
        AND btrim(item->>'work_summary')<>''
        AND jsonb_typeof(item->'target_refs')='array'
        AND jsonb_array_length(item->'target_refs')<=100
        AND jsonb_typeof(item->'ambiguity_codes')='array'
        AND jsonb_array_length(item->'ambiguity_codes')<=20
        AND (NOT item ? 'business_date' OR item->'business_date'='null'::jsonb OR (jsonb_typeof(item->'business_date')='string' AND item->>'business_date' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND (item->>'business_date')::date IS NOT NULL))
        AND (item->'due_at'='null'::jsonb OR (jsonb_typeof(item->'due_at')='string'
          AND item->>'due_at' ~ '(Z|[+-][0-9]{2}:[0-9]{2})$'
          AND (item->>'due_at')::timestamptz>prepared_at)),false) THEN
      RAISE EXCEPTION 'classification item requires bounded typed fields' USING ERRCODE='23503';
    END IF;
    IF EXISTS(SELECT 1 FROM jsonb_array_elements(item->'ambiguity_codes') code
        WHERE jsonb_typeof(code)<>'string' OR code#>>'{}' !~ '^[a-z][a-z0-9_.]{0,63}$')
      OR (SELECT count(DISTINCT code) FROM jsonb_array_elements(item->'ambiguity_codes') code)
        <>jsonb_array_length(item->'ambiguity_codes')
      OR (SELECT count(DISTINCT ref) FROM jsonb_array_elements(item->'target_refs') ref)
        <>jsonb_array_length(item->'target_refs') THEN
      RAISE EXCEPTION 'classification item references must be bounded and unique' USING ERRCODE='23503';
    END IF;
    -- Canonical interpretation inputs currently expose only these private store options.
    -- New menu/staff/case source options need an explicit forward contract change.
    FOR target IN SELECT jsonb_array_elements_text(item->'target_refs') LOOP
      IF NOT EXISTS(SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=NEW.tenant_id
          AND s.conversation_id=NEW.conversation_id AND target='store:'||s.store_id::text
          AND ((NEW.payload->'scope'->>'store_id') IS NULL
            OR s.store_id::text=NEW.payload->'scope'->>'store_id')) THEN
        RAISE EXCEPTION 'classification item target differs from its prepared private scope' USING ERRCODE='23503';
      END IF;
    END LOOP;
  END LOOP;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_interpretation_claim BEFORE INSERT ON agent_message_interpretations
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_interpretation_claim();
ALTER TABLE agent_message_interpretations ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_message_interpretations FORCE ROW LEVEL SECURITY;
CREATE POLICY private_interpretation_read ON agent_message_interpretations FOR SELECT TO app
  USING(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
CREATE POLICY private_interpretation_insert ON agent_message_interpretations FOR INSERT TO app
  WITH CHECK(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
REVOKE ALL ON FUNCTION app.require_manager_interpretation_claim() FROM PUBLIC;
GRANT SELECT,INSERT ON agent_message_interpretations TO app;
COMMENT ON TABLE agent_message_interpretations IS
  'Immutable private typed classification only; source generation and finite expiry. '
  'Does not settle processing, create business authority or prove completed work. K15 purge includes it.';

-- ==============================================================================
-- 원본: 0148_manager_work_evidence.sql
-- ==============================================================================
-- Business date is an optional classification candidate, separate from due_at.
-- Preserve all0147 source, run, private profile and target guards.
-- 통합: 원본 0148의 app.require_manager_interpretation_claim() 재정의는 원본 0150 정의로 대체되므로 제거했다. 최종 정의는 이 파일의 원본 0147 구역에 있다.
CREATE TABLE agent_manager_work_evidence (
  tenant_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  message_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  claim_generation integer NOT NULL CHECK(claim_generation>0),
  item_index integer NOT NULL CHECK(item_index BETWEEN 0 AND 19),
  evidence_id uuid NOT NULL,
  evidence_version integer NOT NULL CHECK(evidence_version>0),
  source_sha256 text NOT NULL CHECK(source_sha256 ~ '^[0-9a-f]{64}$'),
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<65536),
  observed_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>observed_at),
  PRIMARY KEY(tenant_id,evidence_id),
  UNIQUE(tenant_id,message_id,claim_generation,item_index,evidence_version),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id) REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,message_id,claim_generation) REFERENCES agent_message_interpretations(tenant_id,message_id,claim_generation),
  CHECK(COALESCE(payload->'scope'->>'tenant_id'=tenant_id::text
    AND payload->>'evidence_id'=evidence_id::text
    AND payload->>'conversation_id'=conversation_id::text
    AND payload->>'message_id'=message_id::text
    AND payload->>'owner_actor_id'=owner_actor_id::text
    AND (payload->>'claim_generation')::integer=claim_generation
    AND (payload->>'item_index')::integer=item_index
    AND (payload->>'version')::integer=evidence_version
    AND payload->>'source_sha256'=source_sha256
    AND (payload->>'observed_at')::timestamptz=observed_at
    AND (payload->>'expires_at')::timestamptz=expires_at,false))
);
CREATE OR REPLACE FUNCTION app.require_manager_work_evidence_source()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  item jsonb;
  classification agent_message_interpretations%ROWTYPE;
  projection jsonb;
  expected_feature text;
  expected_business text;
BEGIN
  SELECT i.* INTO classification FROM agent_message_interpretations i
    JOIN agent_message_processing p ON p.tenant_id=i.tenant_id AND p.message_id=i.message_id
    WHERE i.tenant_id=NEW.tenant_id AND i.message_id=NEW.message_id
      AND i.claim_generation=NEW.claim_generation AND i.owner_actor_id=NEW.owner_actor_id
      AND i.conversation_id=NEW.conversation_id AND i.input_sha256=NEW.payload->>'input_sha256'
      AND NEW.expires_at=i.expires_at AND p.status='processing'
      AND p.claim_generation=i.claim_generation AND p.lease_until>clock_timestamp()
      AND i.expires_at>clock_timestamp();
  IF NOT FOUND THEN
    RAISE EXCEPTION 'work evidence requires its live private classification claim' USING ERRCODE='40001';
  END IF;
  item := classification.payload->'items'->NEW.item_index;
  expected_feature := CASE item->>'workload' WHEN 'staffing' THEN 'F03' WHEN 'margin' THEN 'F05' WHEN 'grants' THEN 'F06' END;
  expected_business := CASE expected_feature WHEN 'F03' THEN 'peo01' WHEN 'F05' THEN 'mon02' WHEN 'F06' THEN 'mon03' END;
  projection := (NEW.payload->>'projection_json')::jsonb;
  IF NOT COALESCE(item->>'kind' IN ('question','task') AND expected_feature IS NOT NULL
      AND NEW.payload->>'feature_id'=expected_feature
      AND (NEW.payload->>'business_date') IS NOT DISTINCT FROM (item->>'business_date')
      AND projection->>'schema_version'='manager-work-context.v1'
      AND projection->>'feature_id'=expected_feature
      AND projection->>'business_capability_ref'=expected_business
      AND projection->>'coverage' IN ('unknown','stale','partial','complete')
      AND jsonb_typeof(projection->'data')='object'
      AND jsonb_typeof(projection->'missing_inputs')='array'
      AND NEW.observed_at>=classification.created_at AND NEW.observed_at<=clock_timestamp()
      AND ((NEW.payload->'scope'->>'store_id') IS NULL OR (
        jsonb_array_length(item->'target_refs')=1
        AND jsonb_array_length(item->'ambiguity_codes')=0
        AND item->'target_refs'->>0='store:'||(NEW.payload->'scope'->>'store_id')
        AND EXISTS(SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=NEW.tenant_id
          AND s.conversation_id=NEW.conversation_id AND s.store_id::text=NEW.payload->'scope'->>'store_id'))),false) THEN
    RAISE EXCEPTION 'work evidence classification, source or target binding differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_work_evidence_source BEFORE INSERT ON agent_manager_work_evidence
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_work_evidence_source();
ALTER TABLE agent_manager_work_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_work_evidence FORCE ROW LEVEL SECURITY;
CREATE POLICY private_work_evidence_read ON agent_manager_work_evidence FOR SELECT TO app
  USING(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
CREATE POLICY private_work_evidence_insert ON agent_manager_work_evidence FOR INSERT TO app
  WITH CHECK(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
REVOKE ALL ON FUNCTION app.require_manager_work_evidence_source() FROM PUBLIC;
GRANT SELECT,INSERT ON agent_manager_work_evidence TO app;
COMMENT ON TABLE agent_manager_work_evidence IS
  'Private immutable read observations, versioned by source content; source-change event, '
  'Decision/acceptance/dispatch authority are separate. K15 purge includes it.';

-- ==============================================================================
-- 원본: 0149_manager_plan_results.sql
-- ==============================================================================
-- Private proposed plan only: never a business Decision, accepted task or external effect.
CREATE TABLE agent_manager_plan_results (
  tenant_id uuid NOT NULL,
  run_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  message_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  claim_generation integer NOT NULL CHECK(claim_generation>0),
  input_sha256 text NOT NULL CHECK(input_sha256 ~ '^[0-9a-f]{64}$'),
  preview_hash text NOT NULL CHECK(preview_hash ~ '^[0-9a-f]{64}$'),
  producer_run_version integer NOT NULL CHECK(producer_run_version>=0),
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<32768),
  created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  PRIMARY KEY(tenant_id,run_id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id) REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,conversation_id,message_id) REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id)
);
CREATE OR REPLACE FUNCTION app.require_manager_plan_result_claim()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  authority jsonb;
  policy jsonb;
  ref text;
  feature text;
  expected_result text;
  prepared_at timestamptz;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM graph_runs r JOIN agent_message_processing p
      ON p.tenant_id=r.tenant_id AND p.message_id=NEW.message_id
      WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id
        AND r.capability='mgr01' AND r.status IN ('planning','running')
        AND r.run_version=NEW.producer_run_version AND r.lease_owner IS NOT NULL
        AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
        AND p.conversation_id=NEW.conversation_id AND p.status='processing'
        AND p.claim_generation=NEW.claim_generation AND p.lease_until>clock_timestamp()
        AND r.runtime_identity->>'actor_id'=NEW.owner_actor_id::text
        AND r.runtime_identity->>'auth_type'='on_behalf_of'
        AND r.runtime_identity->'authority_context'->>'manager_stage'='plan'
        AND r.runtime_identity->'authority_context'->>'manager_message_id'=NEW.message_id::text
        AND r.runtime_identity->'authority_context'->>'manager_processor_owner'=p.lease_owner
        AND (r.runtime_identity->'authority_context'->>'manager_claim_generation')::integer=NEW.claim_generation
        AND r.runtime_identity->'authority_context'->>'manager_input_sha256'=NEW.input_sha256
        AND r.runtime_identity->'authority_context'->>'manager_draft_preview_hash'=NEW.preview_hash
        AND (r.runtime_identity->'authority_context'->>'manager_input_expires_at')::timestamptz=NEW.expires_at
        AND r.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1'
        AND r.policy_snapshot->>'trace_policy_ref'='metrics-only-v1') THEN
    RAISE EXCEPTION 'private plan result requires live producer and message claim' USING ERRCODE='40001';
  END IF;
  SELECT r.runtime_identity->'authority_context',r.policy_snapshot INTO authority,policy
    FROM graph_runs r WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id;
  feature:=authority->>'manager_feature_id';
  SELECT e.observed_at INTO prepared_at
    FROM agent_manager_work_evidence e
    WHERE e.tenant_id=NEW.tenant_id AND e.evidence_id::text=authority->>'manager_evidence_id'
      AND e.message_id=NEW.message_id AND e.owner_actor_id=NEW.owner_actor_id;
  IF NOT COALESCE(
      NEW.payload ?& ARRAY['action_kind','basis_refs','tool_name','arguments','expected_result_ref',
        'reason_code','confidence_basis','missing_inputs','wait_condition','next_check_at']
      AND NEW.payload-ARRAY['action_kind','basis_refs','tool_name','arguments','expected_result_ref',
        'reason_code','confidence_basis','missing_inputs','wait_condition','next_check_at']='{}'::jsonb
      AND jsonb_typeof(NEW.payload->'missing_inputs')='array'
      AND jsonb_typeof(NEW.payload->'basis_refs')='array',false) THEN
    RAISE EXCEPTION 'private plan candidate requires exact typed envelope' USING ERRCODE='23503';
  END IF;
  expected_result:=CASE feature WHEN 'F03' THEN 'result:staffing_assessment'
    WHEN 'F05' THEN 'result:margin_assessment' WHEN 'F06' THEN 'result:grant_assessment' END;
  IF NOT COALESCE(expected_result IS NOT NULL
      AND NEW.payload->>'expected_result_ref'=expected_result
      AND NEW.payload->>'action_kind' IN ('read','compute','request_missing_input','propose_action','wait','recheck','escalate','completion_candidate')
      AND jsonb_typeof(NEW.payload->'basis_refs')='array'
      AND jsonb_array_length(NEW.payload->'basis_refs') BETWEEN 1 AND 100
      AND NEW.payload->'arguments'='{}'::jsonb
      AND NEW.payload->>'reason_code' IN ('need_evidence','missing_input','await_event','review_needed','evidence_complete','unsupported','conflict','human_decision','recheck_due')
      AND NEW.payload->>'confidence_basis' IN ('observed','partial','missing'),false) THEN
    RAISE EXCEPTION 'private plan candidate violates its bounded source/options' USING ERRCODE='23503';
  END IF;
  IF (SELECT count(DISTINCT refs.value)
      FROM jsonb_array_elements(NEW.payload->'basis_refs') AS refs(value))
      <>jsonb_array_length(NEW.payload->'basis_refs')
    OR (SELECT count(DISTINCT inputs.value)
      FROM jsonb_array_elements(NEW.payload->'missing_inputs') AS inputs(value))
      <>jsonb_array_length(NEW.payload->'missing_inputs')
    OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.payload->'missing_inputs') AS inputs(value)
      WHERE jsonb_typeof(inputs.value)<>'string' OR inputs.value#>>'{}' NOT IN
        ('input:cost_coverage','input:sales_coverage','input:staff_response','input:date',
         'input:target','input:grant_source','input:human_decision'))
    OR (NEW.payload->>'action_kind'='request_missing_input'
      AND jsonb_array_length(NEW.payload->'missing_inputs')=0) THEN
    RAISE EXCEPTION 'private plan candidate references must be bounded and unique' USING ERRCODE='23503';
  END IF;
  IF NOT COALESCE(
      (NEW.payload->>'action_kind'='wait' AND jsonb_typeof(NEW.payload->'wait_condition')='string'
        AND NEW.payload->>'wait_condition' IN ('new_evidence','human_reply'))
      OR (NEW.payload->>'action_kind'<>'wait' AND NEW.payload->'wait_condition'='null'::jsonb),false) THEN
    RAISE EXCEPTION 'private plan wait requires its bounded condition' USING ERRCODE='23503';
  END IF;
  IF NEW.payload->>'action_kind'='recheck' THEN
    IF NOT COALESCE(jsonb_typeof(NEW.payload->'next_check_at')='string'
      AND NEW.payload->>'next_check_at' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?(Z|[+-][0-9]{2}:[0-9]{2})$'
      AND prepared_at IS NOT NULL,false) THEN
      RAISE EXCEPTION 'private plan recheck requires an aware time' USING ERRCODE='23503';
    END IF;
    IF (NEW.payload->>'next_check_at')::timestamptz<=prepared_at THEN
      RAISE EXCEPTION 'private plan recheck must follow its prepared evidence' USING ERRCODE='23503';
    END IF;
  ELSIF NEW.payload->'next_check_at' IS DISTINCT FROM 'null'::jsonb THEN
    RAISE EXCEPTION 'only recheck can carry a next check time' USING ERRCODE='23503';
  END IF;
  FOR ref IN SELECT jsonb_array_elements_text(NEW.payload->'basis_refs') LOOP
    IF NOT COALESCE(ref='manager-message:'||NEW.message_id::text
      OR ref='manager-work-evidence:'||(authority->>'manager_evidence_id'),false) THEN
      RAISE EXCEPTION 'private plan candidate invented basis' USING ERRCODE='23503';
    END IF;
  END LOOP;
  IF NEW.payload->>'action_kind' IN ('read','compute') THEN
    IF NOT COALESCE(jsonb_typeof(NEW.payload->'tool_name')='string'
      AND (policy->'allowed_tools'->>(NEW.payload->>'tool_name'))=
      CASE NEW.payload->>'action_kind' WHEN 'read' THEN 'R0' ELSE 'R2' END
      AND ((feature='F03' AND NEW.payload->>'tool_name'='manager_schedule_context')
        OR (feature='F05' AND NEW.payload->>'tool_name' IN ('manager_margin_evidence','manager_margin_compute'))
        OR (feature='F06' AND NEW.payload->>'tool_name'='manager_grant_context')),false) THEN
      RAISE EXCEPTION 'private plan candidate exceeds frozen tools' USING ERRCODE='23503';
    END IF;
  ELSIF NEW.payload->'tool_name' IS DISTINCT FROM 'null'::jsonb THEN
    RAISE EXCEPTION 'non-tool private plan candidate carries tool' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_plan_result_claim BEFORE INSERT ON agent_manager_plan_results
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_plan_result_claim();
ALTER TABLE agent_manager_plan_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_plan_results FORCE ROW LEVEL SECURITY;
CREATE POLICY private_plan_result_read ON agent_manager_plan_results FOR SELECT TO app
  USING(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
CREATE POLICY private_plan_result_insert ON agent_manager_plan_results FOR INSERT TO app
  WITH CHECK(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
GRANT SELECT,INSERT ON agent_manager_plan_results TO app;
REVOKE ALL ON FUNCTION app.require_manager_plan_result_claim() FROM PUBLIC;
COMMENT ON TABLE agent_manager_plan_results IS 'Private immutable plan candidates; no message settlement/Decision/work/effect. K15 purge includes this table.';

-- ==============================================================================
-- 원본: 0150_manager_input_retention.sql
-- ==============================================================================
-- Separate retained input/review lifetime from the processing lease.
-- Keep current processing/run leases mandatory at every classification INSERT.
-- 통합: 원본 0150의 app.require_manager_interpretation_claim() 재정의는 최종 정의이며, 이 파일의 원본 0147 구역으로 이동했다.

-- ==============================================================================
-- 원본: 0151_manager_completed_review_provenance.sql
-- ==============================================================================
-- Successful manager terminal version advance is readonly review provenance.
-- Preserve exact accepted snapshot/initial Decision/subject/policy/audit; no run admission.
-- 통합: 원본 0151의 app.validate_accepted_decision_handoff() 재정의는 최종 정의이며, 이 파일의 원본 0145 구역으로 이동했다.

-- ==============================================================================
-- 원본: 0152_manager_processing_heartbeat.sql
-- ==============================================================================
-- Explicit renewal of current message ownership; no new attempt or private data authority.
-- 통합: 원본 0152의 app.manager_processing_update_guard() 재정의는 최종 정의이며, 0139_manager_conversation_foundation.sql의 원본 0139 구역으로 이동했다.

-- ==============================================================================
-- 원본: 0153_manager_message_run_requests.sql
-- ==============================================================================
-- Metadata-only private interpretation delivery; never duplicate the prompt/body.
CREATE TABLE agent_manager_message_run_requests (
  tenant_id uuid NOT NULL,
  message_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  actor_role text NOT NULL CHECK(actor_role IN ('owner','hq_admin','store_manager')),
  processor_owner text NOT NULL CHECK(length(btrim(processor_owner)) BETWEEN 1 AND 200),
  claim_generation integer NOT NULL CHECK(claim_generation>0),
  store_id uuid,
  input_sha256 text NOT NULL CHECK(input_sha256 ~ '^[0-9a-f]{64}$'),
  prepared_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>prepared_at),
  run_id uuid,
  PRIMARY KEY(tenant_id,message_id,claim_generation),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id) REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,conversation_id,message_id) REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id)
);
CREATE OR REPLACE FUNCTION app.require_manager_message_run_request()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF TG_OP='UPDATE' AND (OLD.run_id IS NOT NULL OR NEW.run_id IS NULL
      OR (to_jsonb(NEW)-'run_id') IS DISTINCT FROM (to_jsonb(OLD)-'run_id')) THEN
    RAISE EXCEPTION 'frozen message run request/link is immutable' USING ERRCODE='23503';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_message_processing p
    JOIN agent_conversation_messages m ON m.tenant_id=p.tenant_id AND m.message_id=p.message_id
    JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id
    WHERE p.tenant_id=NEW.tenant_id AND p.message_id=NEW.message_id
      AND p.conversation_id=NEW.conversation_id AND p.status='processing'
      AND p.claim_generation=NEW.claim_generation AND p.lease_owner=NEW.processor_owner
      AND p.lease_until>clock_timestamp() AND m.role='user'
      AND NEW.owner_actor_id::text=app.current_actor_id() AND NEW.actor_role=app.current_actor_role()
      AND c.owner_actor_id=NEW.owner_actor_id AND NEW.prepared_at>=m.created_at
      AND NEW.prepared_at<=clock_timestamp() AND NEW.expires_at>clock_timestamp()
      AND NEW.expires_at<=c.expires_at AND app.manager_conversation_visible(NEW.tenant_id,NEW.conversation_id)) THEN
    RAISE EXCEPTION 'message run request requires current private claim/source' USING ERRCODE='40001';
  END IF;
  IF NEW.run_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM graph_runs g
    WHERE g.tenant_id=NEW.tenant_id AND g.run_id=NEW.run_id AND g.capability='mgr01'
      AND g.snapshot_schema_version=4 AND g.store_id IS NOT DISTINCT FROM NEW.store_id
      AND g.runtime_identity->>'actor_id'=NEW.owner_actor_id::text
      AND g.runtime_identity->>'caller_actor_id'=NEW.owner_actor_id::text
      AND g.runtime_identity->>'actor_role'=NEW.actor_role AND g.runtime_identity->>'auth_type'='on_behalf_of'
      AND g.runtime_identity->>'session_id'=NEW.conversation_id::text
      AND g.runtime_identity->'authority_context'->>'manager_stage'='interpret'
      AND g.runtime_identity->'authority_context'->>'manager_instruction_ref'='manager.intake.v1'
      AND g.runtime_identity->'authority_context'->>'manager_message_id'=NEW.message_id::text
      AND (g.runtime_identity->'authority_context'->>'manager_claim_generation')::integer=NEW.claim_generation
      AND g.runtime_identity->'authority_context'->>'manager_processor_owner'=NEW.processor_owner
      AND g.runtime_identity->'authority_context'->>'manager_input_sha256'=NEW.input_sha256
      AND (g.runtime_identity->'authority_context'->>'manager_input_prepared_at')::timestamptz=NEW.prepared_at
      AND (g.runtime_identity->'authority_context'->>'manager_input_expires_at')::timestamptz=NEW.expires_at
      AND g.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1'
      AND g.policy_snapshot->>'trace_policy_ref'='metrics-only-v1'
      AND g.policy_snapshot->>'delegation_policy_ref'='delegation-policy:not-a-delegated-run'
      AND g.policy_snapshot->'allowed_a0_actions'='[]'::jsonb
      AND g.policy_snapshot->'allowed_tools'='{}'::jsonb) THEN
    RAISE EXCEPTION 'message run link differs from its actual frozen producer' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_message_run_request BEFORE INSERT OR UPDATE ON agent_manager_message_run_requests
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_message_run_request();
ALTER TABLE agent_manager_message_run_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_message_run_requests FORCE ROW LEVEL SECURITY;
CREATE POLICY private_message_run_request ON agent_manager_message_run_requests FOR ALL TO app
  USING(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id))
  WITH CHECK(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
GRANT SELECT,INSERT,UPDATE ON agent_manager_message_run_requests TO app;
REVOKE ALL ON FUNCTION app.require_manager_message_run_request() FROM PUBLIC;
