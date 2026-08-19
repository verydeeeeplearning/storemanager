-- 리더 롤에서 **LightRAG 데이터 테이블 접근을 걷어낸다** (PLAN_52 Phase 6).
--
-- 🔴 실측 2026-08-19 (kp-db 직접 조회):
--
--     okf_embeddings        rls=true   ← 우리가 만든 것
--     okf_source_audit      rls=true   ← 우리가 만든 것
--     lightrag_doc_full     rls=false  ← 문서 **원문 전체**가 여기 산다
--     lightrag_* 11개 전부  rls=false
--
--   그리고 `kp_app`(`rolbypassrls=f`, RLS 를 우회 못 하는 리더)이 **그 11개 전부에
--   SELECT** 를 갖고 있었다. RLS 가 없는 테이블에서 NOBYPASSRLS 는 아무것도 막지 않는다.
--   우리가 만든 테이블 둘을 잠그고, 문서 원문이 실제로 사는 열한 개를 열어 둔 셈이다.
--
-- 🔒 **의도한 적 없는 노출이다.** `0002` 의 `GRANT SELECT ON ALL TABLES IN SCHEMA
--    ag_catalog` 은 AGE Cypher 를 쓰려던 것인데, LightRAG 가 (kp-db 의 search_path 가
--    `ag_catalog` 우선이라) 자기 테이블을 같은 스키마에 만들면서 함께 쓸려 들어갔다.
--    결정이 아니라 **부수효과**였다.
--
-- ⚠️ **RLS 대신 GRANT 회수를 고른 이유.** lightrag 테이블은 라이브러리 소유다. 거기에
--    `FORCE ROW LEVEL SECURITY` 를 걸면 LightRAG 자신의 쓰기가 정책을 통과해야 하는데,
--    LightRAG 는 `app.tenant_id` 같은 우리 세션 변수를 설정하지 않는다. 즉 쓰기 롤이
--    BYPASSRLS 인 배포에서만 우연히 동작하고, 아닌 배포에서는 **인입이 통째로 죽는다.**
--    회수는 그 위험이 없으면서 노출을 똑같이 0 으로 만든다.
--
-- 🔒 어댑터는 이 테이블들을 **읽지 않는다**(실측: `age_adapter` 는 `ag_graph`·
--    `okf_embeddings`·`cypher()` 만 쓴다). 그래서 회수가 읽기 경로를 깨지 않는다.
--
-- ⚠️ 앞으로 LightRAG 가 만드는 새 테이블은 자동으로 안 새어 나온다 — `ag_catalog` 에는
--    `ALTER DEFAULT PRIVILEGES` 가 걸려 있지 않고, `ON ALL TABLES` 는 실행 시점 스냅샷이다.
DO $$
DECLARE
  target regclass;
BEGIN
  FOR target IN
    SELECT c.oid::regclass
    FROM pg_class AS c
    JOIN pg_namespace AS n ON n.oid = c.relnamespace
    WHERE n.nspname = 'ag_catalog'
      AND c.relkind IN ('r', 'p', 'v', 'm')
      AND c.relname LIKE 'lightrag\_%'
  LOOP
    EXECUTE format('REVOKE ALL ON %s FROM kp_app', target);
  END LOOP;
END
$$;
