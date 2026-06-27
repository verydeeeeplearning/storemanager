-- PLAN_38 9B sec-okf-rls — KP Knowledge Plane RLS (kp-db: PG16+AGE+pgvector). 0002_rls 미러.
-- okf_embeddings(pgvector)에 물리 RLS를 걸어 어댑터 우회 직접 쿼리에도 테넌트 격리를 강제한다.
-- 읽기 role = kp_app(NOBYPASSRLS) + 트랜잭션 로컬 set_config('app.tenant_id', ...). GUC 미설정 시
-- 0행(fail-closed). 전역(tenant='')은 GUC가 설정된 테넌트에게만 read 허용(미설정 시 전역도 0행).
--
-- ⚠️ AGE 정점 한계(문서화 위험): Apache AGE의 Concept 정점은 AGE 내부 테이블에 저장돼 per-tenant
-- 물리 RLS를 걸 수 없다. 정점 격리는 어댑터 Cypher의 `WHERE n.tenant IN (scope,'')` 필터에 의존한다
-- (앱-레벨). 따라서 KP 격리는 **2겹**이다: (1) okf_embeddings 물리 RLS(검색 후보 cid 필터),
-- (2) Cypher tenant 필터(hydrate). 검색 경로는 (1)→(2)라 임베딩 RLS가 cross-tenant cid 후보를
-- 먼저 차단한다. kp_app가 AGE 내부 테이블을 직접 쿼리하면 정점은 보이므로, kp_app에 AGE 그래프
-- 스키마 직접 SELECT를 최소화하고 검색은 어댑터 경유만 한다(직접 그래프 쿼리 금지 규약).
--
-- ⚠️ 보안 경고(0002_rls와 동일): 아래 평문 'kp_app' 비밀번호는 **로컬/CI 부트스트랩 전용**이다.
-- set_config는 권한 게이트가 아니라 kp_app 자격을 쥔 자는 SET app.tenant_id='<임의>'로 전 테넌트를
-- 읽을 수 있다. **운영 필수(PLAN_34 사인오프)**: (1) 강한 랜덤 비밀번호를 Secret Manager에서
-- `ALTER ROLE kp_app PASSWORD :env_pw`(SCRAM-SHA-256), (2) kp-db를 in-VPC로(인터넷 직접 노출 금지),
-- (3) 평문 리터럴은 prod 마이그레이션 경로에서 제거.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kp_app') THEN
    -- LOCAL/CI ONLY — prod는 위 주석대로 강한 시크릿으로 ALTER ROLE 필수.
    CREATE ROLE kp_app LOGIN PASSWORD 'kp_app' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO kp_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON okf_embeddings TO kp_app;
-- AGE Cypher 실행을 위한 최소 권한(ag_catalog 함수).
GRANT USAGE ON SCHEMA ag_catalog TO kp_app;
GRANT SELECT ON ALL TABLES IN SCHEMA ag_catalog TO kp_app;
-- okf 그래프 스키마 read 권한 — 어댑터 search/view/related가 kp_app로 cypher('okf', MATCH …)를
-- 실행한다(없으면 'permission denied for schema okf'로 prod 기능 파손). ALTER DEFAULT는 후속
-- label 테이블에도 적용. ⚠️ AGE 정점엔 물리 RLS 불가 → kp_app가 **어댑터 우회 raw 그래프 쿼리**
-- (cypher('okf', MATCH (n) RETURN n))를 직접 던지면 전 테넌트 정점이 보인다. 정점 격리는 어댑터의
-- in-query WHERE(layer-2)에만 의존하므로 **kp_app는 어댑터의 파라미터화 쿼리만 실행한다(raw 그래프
-- 직접 쿼리 금지 규약)**. search 경로는 임베딩 RLS(layer-1)가 cid 후보를 선차단한다(2겹 방어).
GRANT USAGE ON SCHEMA okf TO kp_app;
GRANT SELECT ON ALL TABLES IN SCHEMA okf TO kp_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA okf GRANT SELECT ON TABLES TO kp_app;

-- kp_app은 non-superuser라 `LOAD 'age'`(C 라이브러리 로드, superuser 전용)를 못 한다. age를 kp_app
-- 세션 시작 시 사전 로드하도록 ALTER ROLE로 session_preload_libraries를 superuser가 설정한다 →
-- kp_app도 LOAD 없이 cypher() 실행 가능(어댑터 _prep은 InsufficientPrivilege를 무시).
ALTER ROLE kp_app SET session_preload_libraries = 'age';

-- okf_embeddings FORCE RLS — 테이블 소유자(superuser writer)도 정책을 우회하지 않게(FORCE).
ALTER TABLE okf_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE okf_embeddings FORCE ROW LEVEL SECURITY;

-- 멱등: 재적용 시 정책 재생성.
DROP POLICY IF EXISTS kp_emb_tenant_isolation ON okf_embeddings;
CREATE POLICY kp_emb_tenant_isolation ON okf_embeddings
  FOR ALL
  USING (
    -- fail-closed: GUC 미설정(NULL) 또는 빈값('')이면 0행(전역도 노출 안 함). 설정된 테넌트는
    -- 자기 행 + 전역(tenant='') read.
    current_setting('app.tenant_id', true) IS NOT NULL
    AND current_setting('app.tenant_id', true) <> ''
    AND (tenant = current_setting('app.tenant_id', true) OR tenant = '')
  )
  WITH CHECK (
    -- kp_app는 자기 테넌트 행만 write. 전역(tenant='') write는 service-role writer(RLS 우회).
    current_setting('app.tenant_id', true) IS NOT NULL
    AND current_setting('app.tenant_id', true) <> ''
    AND tenant = current_setting('app.tenant_id', true)
  );
