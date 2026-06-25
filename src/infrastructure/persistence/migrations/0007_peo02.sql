-- PLAN_35 PEO-02 출퇴근·근태 State Plane — work_sessions(실제 근무) + attendance_records(분류 기록).
-- 전부 tenant 소유 + (tenant_id, store_id) 복합 FK. RLS(USING+WITH CHECK) + app GRANT.
-- 신규 테이블이라 RLS는 0002 배열이 아니라 본 마이그레이션에서 자체 정의(0002는 먼저 실행됨).

CREATE TABLE work_sessions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  session_id text,
  staff_id text,
  work_date date,
  planned_start timestamptz,
  planned_end timestamptz,
  actual_in timestamptz,
  actual_out timestamptz,
  break_minutes int DEFAULT 0,
  sick_leave boolean DEFAULT false,
  early_leave_reason text,
  photos jsonb DEFAULT '[]',
  source text,
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE attendance_records (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  work_date date,
  staff_id text,
  status text,
  late_minutes int DEFAULT 0,
  early_minutes int DEFAULT 0,
  worked_hours numeric,
  planned_hours numeric,
  early_leave_reason text,
  rule_ref text,
  UNIQUE (tenant_id, staff_id, work_date),   -- 직원·일자당 근태기록 1건
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['work_sessions','attendance_records']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($f$
      CREATE POLICY tenant_isolation ON %I
        FOR ALL
        USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
    $f$, t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO app', t);
  END LOOP;
END
$$;
