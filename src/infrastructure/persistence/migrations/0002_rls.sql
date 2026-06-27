-- PLAN_01 Phase 2 · SPEC §7.2 — RLS 정책 (C5 Phase 1 확정).
-- backend-mediated path: 전용 non-superuser `app` role + 트랜잭션 로컬 set_config('app.tenant_id', ...).
-- RLS는 current_setting('app.tenant_id', true)로 강제 — GUC 미설정 시 NULL → 0행(fail-closed).
-- service_role(여기선 superuser postgres)은 RLS를 우회하므로 worker는 명시 scope 주입 + audit 필수.

-- 전용 애플리케이션 role: 로그인 가능, superuser 아님, RLS 우회 불가(MUST).
-- ⚠️ 보안 경고(감사 rls-sql-1, 최우선): 아래 평문 'app' 비밀번호는 **로컬/CI 부트스트랩 전용**이다.
-- RLS 격리 모델은 'app role이 NOBYPASSRLS + 신뢰된 백엔드만 트랜잭션마다 GUC app.tenant_id를
-- 설정'한다는 가정에 의존하는데, app 자격증명을 쥔 자는 SET app.tenant_id='<임의 테넌트>'로
-- 모든 테넌트 데이터를 read/write할 수 있다(set_config는 권한 게이트가 아님). 따라서 추측 가능한
-- 'app/app'으로 prod DB가 인터넷 노출되면 전 테넌트 경계가 붕괴한다.
-- **운영 필수(PLAN_34 배포 사인오프)**: (1) 배포 시 강한 랜덤 비밀번호를 Secret Manager에서
-- `ALTER ROLE app PASSWORD :env_pw`로 주입(SCRAM-SHA-256), (2) Supabase Network Restrictions로
-- app role 직접 인터넷 접속 차단(in-VPC/허용 IP만), (3) 평문 리터럴은 prod 마이그레이션 경로에서 제거.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app') THEN
    -- LOCAL/CI ONLY — prod는 위 주석대로 강한 시크릿으로 ALTER ROLE 필수.
    CREATE ROLE app LOGIN PASSWORD 'app' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app;

-- 테넌트 소유 테이블(tenant_id NOT NULL): USING + WITH CHECK 양쪽으로 동일 테넌트 강제.
DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'stores','users','manual_checks','shifts','sales','telemetry','autonomy_state',
    'labor_calcs','grant_applications','reviews','review_replies','campaigns',
    'orders','forecasts','locations','sessions','messages','audit_log'
  ]
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($f$
      CREATE POLICY tenant_isolation ON %I
        FOR ALL
        USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
    $f$, t);
  END LOOP;
END
$$;

-- tenants 루트 테이블: 자기 테넌트(id)만.
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenants FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_self ON tenants
  FOR ALL
  USING      (id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (id = current_setting('app.tenant_id', true)::uuid);

-- 전역(platform) 행 허용 테이블(tenant_id NULL = 전역): 자기 테넌트 행은 read/write,
-- 전역(NULL) 행은 **읽기 전용**(감사 rls-sql-2). 과거 `FOR ALL USING(... OR NULL)`은 DELETE에
-- WITH CHECK가 적용되지 않아 임의 테넌트가 전역 행을 DELETE하거나(UPDATE로) 탈취할 수 있었다.
-- 명령별로 분리: SELECT는 자기+전역, INSERT/UPDATE/DELETE는 자기 테넌트(GUC)만. 전역 행의
-- 적재/수정/삭제는 RLS를 우회하는 service_role(admin) 경로로만 한다.
DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['pending_writes','grants_catalog']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($f$
      CREATE POLICY tenant_or_global_read ON %I
        FOR SELECT
        USING (tenant_id = current_setting('app.tenant_id', true)::uuid OR tenant_id IS NULL)
    $f$, t);
    EXECUTE format($f$
      CREATE POLICY tenant_insert ON %I
        FOR INSERT
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
    $f$, t);
    EXECUTE format($f$
      CREATE POLICY tenant_update ON %I
        FOR UPDATE
        USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
    $f$, t);
    EXECUTE format($f$
      CREATE POLICY tenant_delete ON %I
        FOR DELETE
        USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
    $f$, t);
  END LOOP;
END
$$;
