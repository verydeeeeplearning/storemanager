-- PLAN_61 Phase 4.6 완결: 자율 run 이 결속을 얼리려면 **선언의 모양**을 읽어야 한다.
--
-- 🔴 왜 SECURITY DEFINER 인가
--
-- `operation_templates_read` 는 `app.f02_has_store_role(store_id, …)` 를 요구한다 —
-- 즉 **매장 역할이 있는 사람**만 선언을 읽는다. 그것은 옳다: 선언은 저작 콘텐츠다.
-- 그런데 자율 run 을 만드는 주체는 platform service account 라 어떤 매장 역할도 없고,
-- 그래서 app 역할로는 이 표가 언제나 0행이다. 0행은 오류가 아니라 **"선언이 없다"** 로
-- 읽혀 자동화가 조용히 결속 없이 돈다.
--
-- 🔒 정의자 권한을 여는 폭을 최소로 자른다
--
--   ① 테넌트는 **인자가 아니라 GUC** 에서 온다. 호출자가 남의 tenant_id 를 넘겨도
--      읽히지 않는다 — 인자로 받으면 이 함수가 곧 cross-tenant 판독기가 된다.
--   ② 돌려주는 것은 **모양 셋**뿐이다(trigger_kind · anchor · 의존 있음/없음).
--      항목 라벨·기준 문장·증빙 종류는 나가지 않는다.
--   ③ `STABLE` 읽기 전용. 쓰기 경로는 없다.
--
-- ⚠️ 이 함수가 `NULL` 대신 0행을 돌려주는 것이 계약이다. 부르는 쪽(run factory)이
--    그것을 **거절**로 옮긴다 — 없는 선언을 가리키는 자동화는 run 을 만들지 않는다.

CREATE OR REPLACE FUNCTION app.f61_declaration_shape(
  p_template_id uuid,
  p_version integer
)
RETURNS TABLE (trigger_kind text, anchor text, has_dependencies boolean)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
  SELECT
    declaration.trigger_kind,
    declaration.anchor,
    EXISTS (
      SELECT 1
      FROM operation_template_items item
      WHERE item.tenant_id = declaration.tenant_id
        AND item.template_id = declaration.template_id
        AND item.template_version = declaration.version
        AND cardinality(item.depends_on) > 0
    )
  FROM operation_templates declaration
  WHERE declaration.tenant_id = app.current_tenant_id()
    AND declaration.template_id = p_template_id
    AND declaration.version = p_version;
$$;

REVOKE ALL ON FUNCTION app.f61_declaration_shape(uuid, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.f61_declaration_shape(uuid, integer) TO app;
