-- PLAN_01 Phase 2 · SPEC §7.2 — RLS 정책 (C5 Phase 1 확정).
-- backend-mediated path: 전용 non-superuser `app` role + 트랜잭션 로컬 set_config('app.tenant_id', ...).
-- RLS는 current_setting('app.tenant_id', true)로 강제 — GUC 미설정 시 NULL → 0행(fail-closed).
-- service_role(여기선 superuser postgres)은 RLS를 우회하므로 worker는 명시 scope 주입 + audit 필수.

-- 전용 애플리케이션 role: 로그인 가능, superuser 아님, RLS 우회 불가(MUST).
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app') THEN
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

-- 전역(platform) 행 허용 테이블(tenant_id NULL = 전역): 자기 테넌트 OR 전역.
DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['pending_writes','grants_catalog']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($f$
      CREATE POLICY tenant_or_global ON %I
        FOR ALL
        USING      (tenant_id = current_setting('app.tenant_id', true)::uuid OR tenant_id IS NULL)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
    $f$, t);
  END LOOP;
END
$$;
