-- PLAN_05 PEO-01 Phase 2·4 — staff(직원 등록) + shifts/audit 정합.
-- fake가 가렸던 실 스키마 갭을 메운다: register_staff는 staff 테이블에, confirm_schedule은
-- shifts(staff_id/break/status/shift_id)·audit_log에 적재한다.

-- 직원 등록(개인정보보호법 동의 게이트) — 테넌트 소유, 본인 동의 증빙 보관.
CREATE TABLE staff (
  id                uuid PRIMARY KEY,
  tenant_id         uuid NOT NULL REFERENCES tenants,
  staff_id          text NOT NULL,
  name              text,
  role              text,
  employment_status text,
  self_consent_ref  text,
  is_minor          boolean DEFAULT false,
  created_at        timestamptz DEFAULT now(),
  UNIQUE (tenant_id, staff_id)           -- 테넌트 내 직원ID 유일(중복 등록 차단)
);

ALTER TABLE staff ENABLE ROW LEVEL SECURITY;
ALTER TABLE staff FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON staff
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON staff TO app;

-- shifts: 확정 스케줄 commit 컬럼(0001은 user_id/role만 보유 — PEO-01 commit 필드 보강).
ALTER TABLE shifts
  ADD COLUMN IF NOT EXISTS shift_id      text,
  ADD COLUMN IF NOT EXISTS staff_id      text,
  ADD COLUMN IF NOT EXISTS break_minutes int DEFAULT 0,
  ADD COLUMN IF NOT EXISTS status        text;

-- audit_log.ts: use case가 now()를 호출하지 않도록 DB 기본값으로 채운다(naive datetime 주입 금지).
ALTER TABLE audit_log ALTER COLUMN ts SET DEFAULT now();
