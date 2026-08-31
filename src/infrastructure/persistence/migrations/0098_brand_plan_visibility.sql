-- PLAN_61 Phase 1.3: 점장이 브랜드 선언을 읽는다 (상속의 전제).
--
-- 0097 이 store_id 를 nullable 로 열었지만 RLS 가 상속을 막고 있었다. 정책 술어가
--
--   app.f02_has_store_role(store_id, ARRAY['owner','hq_admin','store_manager','auditor'])
--
-- 인데, 그 함수 안이 이렇게 갈린다:
--
--   AND ( app.current_actor_role() IN ('owner','hq_admin')   -- NULL 이어도 통과
--         OR membership.store_id = p_store_id )              -- NULL 이면 NULL(=거짓)
--
-- ⇒ owner·hq_admin 만 브랜드 선언을 읽고 store_manager·auditor 는 못 읽었다.
--    그런데 본사 표준을 **실행하는 사람이 점장**이다. 상속이 성립하지 않는다.
--
-- 🔒 이 한 줄이 넓히는 범위를 측정했다. 이 함수를 쓰는 정책은 7개 표에 있는데
--    store_id 가 nullable 인 것은 0097 이 연 둘뿐이다:
--
--      operation_templates       NULLABLE   ← 넓어진다 (의도)
--      operation_template_items  NULLABLE   ← 넓어진다 (의도)
--      operation_sessions        NOT NULL
--      operation_session_items   NOT NULL
--      operation_item_evidence   NOT NULL
--      operation_session_audit_events   NOT NULL
--      operation_notification_previews  NOT NULL
--
--    나머지 다섯은 p_store_id IS NULL 분기를 **탈 수 없다** — 격리가 한 비트도 안 넓어진다.
--    test/security/test_work_plan_isolation.py 가 그 경계를 침투로 지킨다
--    (cross-tenant · 다른 매장 점장 · GUC 미설정).

CREATE OR REPLACE FUNCTION app.f02_has_store_role(p_store_id uuid, p_roles text[])
RETURNS boolean
LANGUAGE sql
STABLE
SET search_path TO 'pg_catalog', 'public', 'app'
AS $function$
  SELECT app.current_actor_role() = ANY(p_roles)
    AND EXISTS (
      SELECT 1
      FROM tenant_memberships membership
      WHERE membership.tenant_id = app.current_tenant_id()
        AND membership.user_id = app.current_actor_id()
        AND membership.role = app.current_actor_role()
        AND membership.status = 'active'
        AND (
          app.current_actor_role() IN ('owner','hq_admin')
          -- 브랜드 층위(store_id IS NULL): 이 테넌트의 활성 멤버면 읽는다.
          -- 매장을 특정하지 않은 선언이므로 매장 소속으로 가릴 것이 없다.
          OR p_store_id IS NULL
          OR membership.store_id = p_store_id
        )
    )
$function$;
