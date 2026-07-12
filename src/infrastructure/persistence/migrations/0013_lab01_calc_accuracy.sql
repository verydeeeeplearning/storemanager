-- PLAN_36 LAB-01 계산정확도 — 0008 additive 보강(0008 편집 금지, 신규 파일).
-- (1) labor_rate_set: 장기요양보험 요율·최저임금 시급 컬럼(nullable — 사람 승인 후 적재, 부재 시 계산 fail-closed).
-- (2) holiday_calendar: 공휴일/근로자의날 캘린더. 전역(tenant_id NULL) 법정 캘린더 + tenant override.
--     RLS 정책은 0008 labor_rate_set을 미러한다: 전역(NULL) read-only, tenant 행만 write(명령별 분리).

ALTER TABLE labor_rate_set ADD COLUMN long_term_care_rate numeric NULL;  -- 장기요양보험 근로자부담(gross 대비)
ALTER TABLE labor_rate_set ADD COLUMN minimum_wage_hourly int NULL;      -- 최저임금 시급(원)
ALTER TABLE labor_rate_set ADD COLUMN annual_leave_min_attendance_rate numeric NULL;
ALTER TABLE labor_rate_set ADD COLUMN severance_min_service_days int NULL;

CREATE TABLE payment_obligations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  staff_id text NOT NULL,
  iso_year int NOT NULL,
  iso_week int NOT NULL,
  obligation_kind text NOT NULL,
  idempotency_key text NOT NULL,
  status text NOT NULL,
  delivery_results jsonb NOT NULL DEFAULT '[]'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key)
);

ALTER TABLE payment_obligations ENABLE ROW LEVEL SECURITY;
ALTER TABLE payment_obligations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON payment_obligations
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON payment_obligations TO app;

CREATE TABLE holiday_calendar (
  id uuid PRIMARY KEY,
  tenant_id uuid NULL,                       -- NULL = 전역 법정 캘린더(platform 관리)
  calendar_date date NOT NULL,
  kind text NOT NULL DEFAULT 'public',       -- public(관공서 공휴일) | laborers_day(근로자의날)
  label text
);

-- holiday_calendar: 자기 테넌트 행은 read/write, 전역(NULL=법정 공휴일/근로자의날) 행은 읽기 전용.
-- 전역 캘린더의 적재/수정/삭제는 service_role(admin) 경로로만 — 임의 테넌트가 전역 캘린더를
-- 오염/탈취해 전 플랫폼 급여계산을 깨뜨리지 못하게 명령별 정책으로 분리(0008 labor_rate_set 미러).
ALTER TABLE holiday_calendar ENABLE ROW LEVEL SECURITY;
ALTER TABLE holiday_calendar FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_or_global_read ON holiday_calendar
  FOR SELECT
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid OR tenant_id IS NULL);
CREATE POLICY tenant_insert ON holiday_calendar
  FOR INSERT
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
CREATE POLICY tenant_update ON holiday_calendar
  FOR UPDATE
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
CREATE POLICY tenant_delete ON holiday_calendar
  FOR DELETE
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON holiday_calendar TO app;
