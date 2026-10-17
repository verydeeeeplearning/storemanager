-- PLAN_68 R68-16 / PLAN_71 F061: 파기한 매니저 자료가 백업 복원이나 재삽입으로 되살아나지 않게 한다.
--
-- 0117/0120의 복원 차단은 `id`, `track_id`, `run_id` 열이 있는 표만 다룬다. 매니저 자료는 식별 열이
-- 표마다 다르고(conversation_id, note_id, output_id), agent_store는 (namespace, key)로 식별한다.
-- 그래서 같은 판정 방식(완료된 파기 효과와 묘비가 모두 있을 때만 차단)을 새 함수로 옮긴다.
--
-- 1) INSERT 차단: 파기한 식별자와 같은 행의 재삽입을 restrict_violation으로 거절한다.
-- 2) SELECT 차단: 트리거를 건너뛰는 데이터 복원으로 들어온 행도 app 역할에는 보이지 않게 한다.
--    권한 있는 대사(reconcile_purge)가 그 행을 다시 지운다.
--
-- 이 migration은 표 구조와 기존 정책을 바꾸지 않고, 트리거와 제한 정책만 추가한다.

CREATE OR REPLACE FUNCTION app.reject_purged_manager_restore()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE
  candidate_kind text;
  candidate_ref text;
  namespace_parts text[];
BEGIN
  IF NEW.tenant_id IS NULL THEN RETURN NEW; END IF;
  -- NEW는 표마다 열이 다른 다형 레코드이므로 JSON 투영으로 읽는다.
  IF TG_TABLE_NAME='agent_conversations' THEN
    candidate_kind:='manager_conversation'; candidate_ref:=to_jsonb(NEW)->>'conversation_id';
  ELSIF TG_TABLE_NAME='agent_manager_case_notes' THEN
    candidate_kind:='manager_case_note'; candidate_ref:=to_jsonb(NEW)->>'note_id';
  ELSIF TG_TABLE_NAME='agent_manager_operational_outputs' THEN
    candidate_kind:='manager_operational_output'; candidate_ref:=to_jsonb(NEW)->>'output_id';
  ELSIF TG_TABLE_NAME='agent_store' THEN
    namespace_parts:=ARRAY(SELECT jsonb_array_elements_text(to_jsonb(NEW)->'namespace'));
    candidate_kind:=CASE
      WHEN namespace_parts[1] IN ('manager_memory','manager_memory_receipts') THEN 'manager_memory'
      WHEN namespace_parts[1]='store' THEN 'agent_workspace' END;
    candidate_ref:='agent_store/'||array_to_string(namespace_parts,'/')||'/'||(to_jsonb(NEW)->>'key');
  ELSIF TG_TABLE_NAME='pending_writes' THEN
    IF to_jsonb(NEW)->>'kind'='product_proposal' AND to_jsonb(NEW)->>'target'='manager_memory' THEN
      candidate_kind:='manager_memory'; candidate_ref:='pending_writes/'||(to_jsonb(NEW)->>'id');
    END IF;
  END IF;
  IF candidate_kind IS NOT NULL AND EXISTS(
    SELECT 1 FROM public.governance_purge_tombstones t
     WHERE t.tenant_id=NEW.tenant_id AND t.resource_kind=candidate_kind
       AND t.resource_ref=candidate_ref
       AND EXISTS(SELECT 1 FROM public.governance_purge_items i
         JOIN public.governance_purge_effects e ON e.item_id=i.item_id
        WHERE i.tenant_id=t.tenant_id AND i.resource_kind=t.resource_kind
          AND i.resource_ref=t.resource_ref AND i.scope_kind=t.scope_kind
          AND i.store_id IS NOT DISTINCT FROM t.store_id AND e.outcome='completed')) THEN
    RAISE EXCEPTION 'resource was previously purged; restore is blocked' USING ERRCODE='restrict_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER purged_resource_restore_fence BEFORE INSERT ON agent_conversations
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_manager_restore();
CREATE TRIGGER purged_resource_restore_fence BEFORE INSERT ON agent_manager_case_notes
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_manager_restore();
CREATE TRIGGER purged_resource_restore_fence BEFORE INSERT ON agent_manager_operational_outputs
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_manager_restore();
CREATE TRIGGER purged_resource_restore_fence BEFORE INSERT OR UPDATE ON agent_store
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_manager_restore();
-- pending_writes에는 0120의 id 기반 차단이 이미 있다. 매니저 기억 제안은 종류가 달라 별도 트리거를 둔다.
CREATE TRIGGER purged_manager_proposal_fence BEFORE INSERT ON pending_writes
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_manager_restore();

-- 데이터 복원이 트리거를 건너뛴 경우에도 파기가 확인된 행은 app 역할에 보이지 않는다.
DO $$
DECLARE spec record;
BEGIN
  FOR spec IN SELECT * FROM (VALUES
    ('agent_conversations','manager_conversation','conversation_id'),
    ('agent_conversation_stores','manager_conversation','conversation_id'),
    ('agent_conversation_contents','manager_conversation','conversation_id'),
    ('agent_conversation_messages','manager_conversation','conversation_id'),
    ('agent_message_processing','manager_conversation','conversation_id'),
    ('agent_conversation_commands','manager_conversation','conversation_id'),
    ('agent_manager_case_notes','manager_case_note','note_id'),
    ('agent_manager_operational_outputs','manager_operational_output','output_id')
  ) AS v(tbl,kind,col) LOOP
    EXECUTE format(
      'CREATE POLICY verified_purge_read_fence ON public.%I AS RESTRICTIVE FOR SELECT TO app '
      'USING(NOT EXISTS(SELECT 1 FROM public.governance_purge_items i '
      'JOIN public.governance_purge_effects e ON e.item_id=i.item_id '
      'WHERE i.tenant_id=%I.tenant_id AND i.resource_kind=%L '
      'AND i.resource_ref=%I.%I::text AND e.outcome=''completed''))',
      spec.tbl, spec.tbl, spec.kind, spec.tbl, spec.col);
  END LOOP;
END $$;

CREATE POLICY verified_purge_read_fence ON agent_store AS RESTRICTIVE FOR SELECT TO app
  USING(namespace[1] NOT IN ('manager_memory','manager_memory_receipts','store')
    OR NOT EXISTS(SELECT 1 FROM public.governance_purge_items i
      JOIN public.governance_purge_effects e ON e.item_id=i.item_id
      WHERE i.tenant_id=agent_store.tenant_id
        AND i.resource_kind=CASE WHEN agent_store.namespace[1]='store'
          THEN 'agent_workspace' ELSE 'manager_memory' END
        AND i.resource_ref='agent_store/'||array_to_string(agent_store.namespace,'/')
          ||'/'||agent_store.key
        AND e.outcome='completed'));

CREATE POLICY verified_purge_read_fence ON pending_writes AS RESTRICTIVE FOR SELECT TO app
  USING(NOT (kind='product_proposal' AND target='manager_memory' AND EXISTS(
    SELECT 1 FROM public.governance_purge_items i
      JOIN public.governance_purge_effects e ON e.item_id=i.item_id
     WHERE i.tenant_id=pending_writes.tenant_id AND i.resource_kind='manager_memory'
       AND i.resource_ref='pending_writes/'||pending_writes.id::text
       AND e.outcome='completed')));
