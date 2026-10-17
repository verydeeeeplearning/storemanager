-- PLAN_70 Phase 7.8 + 사용자 결정 D2-10: 아침 점검의 켜기, 점검 시각, 매장 월 비용 한도는 점주가 정한다.
-- 0218의 설정 표는 매장마다 기본 켜짐 행을 tick이 만들고 비용 한도를 운영 환경 변수에서 받았다.
-- 이 변경은 그 두 가지를 걷어 낸다. 행은 점주가 저장할 때 처음 생기고, 시각과 한도는 비어 있을 수
-- 있으며, 켜진 행은 시각, 한도, 시작일, 근거·동의 확인(누가 언제)을 모두 가져야 한다.

ALTER TABLE agent_manager_morning_settings
  ADD COLUMN previous_check_minute integer
    CHECK(previous_check_minute IS NULL OR previous_check_minute BETWEEN 0 AND 1439),
  ADD COLUMN check_minute_effective_from date,
  ADD COLUMN active_from date,
  ADD COLUMN basis_confirmed_by uuid,
  ADD COLUMN basis_confirmed_at timestamptz,
  ADD COLUMN basis_confirmed_role text CHECK(basis_confirmed_role IN ('owner','hq_admin')),
  ADD COLUMN basis_ref text CHECK(basis_ref IS NULL OR length(btrim(basis_ref)) BETWEEN 1 AND 200),
  ADD COLUMN changed_by_role text CHECK(changed_by_role IN ('owner','hq_admin'));
ALTER TABLE agent_manager_morning_settings
  ADD FOREIGN KEY(tenant_id,basis_confirmed_by) REFERENCES users(tenant_id,id);

-- 시각과 한도는 점주가 입력하기 전에는 비어 있다.
ALTER TABLE agent_manager_morning_settings ALTER COLUMN check_minute DROP NOT NULL;
ALTER TABLE agent_manager_morning_settings ALTER COLUMN monthly_budget_krw DROP NOT NULL;

-- 0218의 '(version=1) = (changed_by 없음)' 제약은 시스템이 만든 첫 행을 전제로 했다.
DO $$
DECLARE old_check text;
BEGIN
  SELECT conname INTO old_check FROM pg_constraint
    WHERE conrelid='agent_manager_morning_settings'::regclass AND contype='c'
      AND pg_get_constraintdef(oid) LIKE '%version = 1%changed_by IS NULL%';
  IF old_check IS NULL THEN
    RAISE EXCEPTION 'the morning setting adoption check was not found';
  END IF;
  EXECUTE format('ALTER TABLE agent_manager_morning_settings DROP CONSTRAINT %I',old_check);
END $$;

-- 환경 변수 한도와 시스템 기본 켜짐으로 만들어진 기존 행은 점주의 결정이 아니므로 꺼짐으로 되돌린다.
-- 값(시각, 한도)은 점주가 다시 정하게 비운다. 이미 열린 점검 run은 설정이 꺼짐이므로 다음 도구
-- 호출에서 거절된다. 이 변경은 사람이 한 것이 아니므로 변경자는 비워 두고 감사 기록에 남긴다.
ALTER TABLE agent_manager_morning_settings DISABLE TRIGGER USER;
INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref)
  SELECT gen_random_uuid(),tenant_id,NULL,'manager.morning_check.reset_to_off',setting_id::text,
         clock_timestamp(),
         jsonb_build_object('previous_state',state,'previous_epoch',epoch,'migration','0252')::text
  FROM agent_manager_morning_settings;
UPDATE agent_manager_morning_settings
  SET epoch=CASE WHEN state='on' THEN epoch+1 ELSE epoch END,
      state='off', version=version+1, check_minute=NULL, monthly_budget_krw=NULL,
      changed_at=GREATEST(changed_at,clock_timestamp()), changed_by=NULL, changed_by_role=NULL,
      change_idempotency_key='migration:0252';
ALTER TABLE agent_manager_morning_settings ENABLE TRIGGER USER;

ALTER TABLE agent_manager_morning_settings
  ADD CONSTRAINT morning_setting_pending_time_pair
    CHECK((previous_check_minute IS NULL)=(check_minute_effective_from IS NULL)),
  ADD CONSTRAINT morning_setting_basis_together
    CHECK((basis_confirmed_by IS NULL)=(basis_confirmed_at IS NULL)
      AND (basis_confirmed_by IS NULL)=(basis_confirmed_role IS NULL)
      AND (basis_confirmed_by IS NULL)=(basis_ref IS NULL)),
  -- 시스템 안전 상한. 사용자가 입력한 값보다 우선하며 src/domain/entities/manager_morning_check.py의
  -- MORNING_BUDGET_SYSTEM_CEILING_KRW와 같은 값이다.
  ADD CONSTRAINT morning_setting_budget_ceiling
    CHECK(monthly_budget_krw IS NULL OR monthly_budget_krw<=300000),
  -- 켜진 행은 모든 것을 가진다. 각 항을 IS NOT NULL로 적어 NULL이 통과하지 못하게 한다.
  ADD CONSTRAINT morning_setting_on_complete
    CHECK(state='off' OR (
      check_minute IS NOT NULL
      AND (monthly_budget_krw IS NOT NULL AND monthly_budget_krw>0)
      AND active_from IS NOT NULL
      AND basis_confirmed_by IS NOT NULL AND basis_confirmed_at IS NOT NULL
      AND basis_confirmed_role IS NOT NULL AND basis_ref IS NOT NULL
      AND changed_by IS NOT NULL AND changed_by_role IS NOT NULL));

COMMENT ON COLUMN agent_manager_morning_settings.check_minute IS
  'D2-10 점주가 정한 점검 시각(한국 시간 분). 비어 있으면 아직 정하지 않았다.';
COMMENT ON COLUMN agent_manager_morning_settings.monthly_budget_krw IS
  'D2-10 점주가 정한 매장 월 비용 한도(원). 비어 있으면 켤 수 없다. 운영 환경 변수에 기대지 않는다.';
COMMENT ON COLUMN agent_manager_morning_settings.active_from IS
  '켠 뒤 점검이 열릴 수 있는 첫 한국 날짜. 켜는 날 시각이 지났으면 다음 날이다.';
COMMENT ON COLUMN agent_manager_morning_settings.basis_confirmed_by IS
  '이 매장에서 자동 아침 점검을 쓰는 근거와 동의를 확인한 사용자. 켤 때마다 다시 확인한다.';
