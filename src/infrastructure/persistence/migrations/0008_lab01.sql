-- PLAN_36 LAB-01 노무 State Plane — labor_rate_set(법정값 RULE-DATA, 전역) + payslips(급여명세서).
-- labor_rate_set: 국가 법정값이라 전역(tenant_id NULL 허용, grants_catalog 패턴). 사람 승인 후 적재.
-- payslips: tenant 소유(store_id NULL=직원 단위 가능, users 패턴). 신규 테이블이라 RLS 자체 정의.

CREATE TABLE labor_rate_set (
  id uuid PRIMARY KEY,
  tenant_id uuid NULL,                       -- NULL = 전역 법정값(platform 관리)
  effective_from text NOT NULL,
  pension_rate numeric NOT NULL,
  health_rate numeric NOT NULL,
  employment_rate numeric NOT NULL,
  overtime_premium numeric NOT NULL DEFAULT 0.5,
  night_premium numeric NOT NULL DEFAULT 0.5,
  holiday_premium numeric NOT NULL DEFAULT 0.5,
  weekly_holiday_threshold_hours numeric NOT NULL DEFAULT 15,
  daily_regular_hours numeric NOT NULL DEFAULT 8
);

CREATE TABLE payslips (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NULL,
  staff_id text,
  month text,
  items text,                                -- JSON(text) — PayItem→금액
  deductions text,                           -- JSON(text) — 공제 항목→금액
  gross int,
  net int,
  rule_ref text,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

-- labor_rate_set: 자기 테넌트 행은 read/write, 전역(NULL=법정 요율/주휴 임계) 행은 읽기 전용
-- (감사 rls-sql-2). 전역 법정값의 적재/수정/삭제는 service_role(admin) 경로로만 — 임의 테넌트가
-- 전역 요율을 DELETE/탈취해 전 플랫폼 급여계산을 깨뜨리지 못하게 명령별 정책으로 분리.
ALTER TABLE labor_rate_set ENABLE ROW LEVEL SECURITY;
ALTER TABLE labor_rate_set FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_or_global_read ON labor_rate_set
  FOR SELECT
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid OR tenant_id IS NULL);
CREATE POLICY tenant_insert ON labor_rate_set
  FOR INSERT
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
CREATE POLICY tenant_update ON labor_rate_set
  FOR UPDATE
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
CREATE POLICY tenant_delete ON labor_rate_set
  FOR DELETE
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON labor_rate_set TO app;

-- payslips: tenant 격리
ALTER TABLE payslips ENABLE ROW LEVEL SECURITY;
ALTER TABLE payslips FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON payslips
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON payslips TO app;
