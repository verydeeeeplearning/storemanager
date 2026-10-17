-- PLAN_70 Phase 7.8 + 사용자 결정 D2-10: 설정 행은 점주(owner, hq_admin)의 세션만 만들고 바꾼다.
-- 0218의 tick 기본 인수(adoption)는 걷어 내고, 켜는 순간의 근거·동의 확인, 시각 범위, 비용 한도
-- 범위, 시각 변경의 적용일, 켠 날의 시작일을 DB가 다시 확인한다. 하루 증거(day witness)는
-- 시각 변경과 시작일을 따른다.

-- 점검 시각은 05:00~11:30의 30분 단위, 월 비용 한도는 1~300000원이다. 값은 도메인 상수
-- (MORNING_CHECK_FIRST_MINUTE 등)와 같고 시험이 대조한다.
CREATE OR REPLACE FUNCTION app.morning_setting_values_ok(p_minute integer,p_budget bigint)
RETURNS boolean LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
  SELECT (p_minute IS NULL OR (p_minute BETWEEN 300 AND 690 AND p_minute % 30 = 0))
    AND (p_budget IS NULL OR p_budget BETWEEN 1 AND 300000)
$$;

DROP TRIGGER morning_setting_adoption ON agent_manager_morning_settings;
DROP FUNCTION app.require_morning_setting();
DROP POLICY morning_setting_adopt ON agent_manager_morning_settings;

-- 첫 저장: 점주 또는 본사 관리자의 세션이 만든다. 켠 채로 만들면 근거·동의 확인이 함께 있어야 한다.
CREATE OR REPLACE FUNCTION app.require_morning_setting_owner()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE today date:=(timezone('Asia/Seoul',clock_timestamp()))::date;
BEGIN
  IF app.current_actor_id() IS NULL OR NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_role() NOT IN ('owner','hq_admin')
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.version<>1 OR NEW.epoch<>(CASE WHEN NEW.state='on' THEN 1 ELSE 0 END)
    OR NEW.changed_by::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.changed_by_role IS DISTINCT FROM app.current_actor_role()
    OR NEW.change_idempotency_key IS NULL
    OR NEW.created_at>clock_timestamp() OR NEW.changed_at>clock_timestamp()
    OR NEW.previous_check_minute IS NOT NULL
    OR NOT app.morning_setting_values_ok(NEW.check_minute,NEW.monthly_budget_krw) THEN
    RAISE EXCEPTION 'morning check setting is first saved by an owner or head office session'
      USING ERRCODE='42501';
  END IF;
  IF NEW.state='on' THEN
    IF NOT EXISTS(SELECT 1 FROM stores s WHERE s.tenant_id=NEW.tenant_id AND s.id=NEW.store_id
        AND s.onboarding_state='STORE_ACTIVE')
      OR NEW.basis_confirmed_by::text IS DISTINCT FROM app.current_actor_id()
      OR NEW.basis_confirmed_role IS DISTINCT FROM app.current_actor_role()
      OR NEW.basis_confirmed_at IS NULL OR NEW.basis_confirmed_at>clock_timestamp()
      OR NEW.active_from IS NULL OR NEW.active_from NOT BETWEEN today AND today+1 THEN
      RAISE EXCEPTION 'morning check is turned on with its basis and consent confirmed for an active store'
        USING ERRCODE='42501';
    END IF;
  ELSIF NEW.basis_confirmed_by IS NOT NULL OR NEW.active_from IS NOT NULL
    OR NEW.check_minute_effective_from IS NOT NULL THEN
    RAISE EXCEPTION 'an off morning check has nothing confirmed and no start day'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER morning_setting_owner_create BEFORE INSERT ON agent_manager_morning_settings
  FOR EACH ROW EXECUTE FUNCTION app.require_morning_setting_owner();
CREATE POLICY morning_setting_owner_create ON agent_manager_morning_settings FOR INSERT TO app
  WITH CHECK(app.current_actor_id() IS NOT NULL
    AND app.manager_repository_scope_allowed(tenant_id,store_id));

-- 변경: version은 매번 하나씩, epoch는 켜짐과 꺼짐이 바뀔 때만 하나씩 오른다. 켜는 변경은 근거·동의
-- 확인을 새로 담고, 켠 채로 시각을 바꾸면 적용일은 내일(또는 자정 경계에서 오늘)이다.
CREATE OR REPLACE FUNCTION app.guard_morning_setting_update()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE today date:=(timezone('Asia/Seoul',clock_timestamp()))::date; flip boolean;
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'morning check settings are kept' USING ERRCODE='42501';
  END IF;
  flip:=NEW.state<>OLD.state;
  IF NEW.version<>OLD.version+1 OR NEW.epoch<>OLD.epoch+(CASE WHEN flip THEN 1 ELSE 0 END)
    OR NEW.changed_at<OLD.changed_at OR NEW.changed_at>clock_timestamp()
    OR NEW.changed_by::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.changed_by_role IS DISTINCT FROM app.current_actor_role()
    OR app.current_actor_role() NOT IN ('owner','hq_admin')
    OR NEW.change_idempotency_key IS NULL
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR (to_jsonb(NEW)-ARRAY['state','version','epoch','changed_at','changed_by','changed_by_role',
        'change_idempotency_key','check_minute','previous_check_minute','check_minute_effective_from',
        'monthly_budget_krw','active_from','basis_confirmed_by','basis_confirmed_at',
        'basis_confirmed_role','basis_ref'])
       IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','version','epoch','changed_at','changed_by',
        'changed_by_role','change_idempotency_key','check_minute','previous_check_minute',
        'check_minute_effective_from','monthly_budget_krw','active_from','basis_confirmed_by',
        'basis_confirmed_at','basis_confirmed_role','basis_ref'])
    OR NOT app.morning_setting_values_ok(
      CASE WHEN NEW.check_minute IS DISTINCT FROM OLD.check_minute THEN NEW.check_minute END,
      CASE WHEN NEW.monthly_budget_krw IS DISTINCT FROM OLD.monthly_budget_krw
        THEN NEW.monthly_budget_krw END) THEN
    RAISE EXCEPTION 'a morning check changes once per compare-and-set by an owner or head office'
      USING ERRCODE='42501';
  END IF;
  IF flip AND NEW.state='on' THEN
    IF NOT EXISTS(SELECT 1 FROM stores s WHERE s.tenant_id=NEW.tenant_id AND s.id=NEW.store_id
        AND s.onboarding_state='STORE_ACTIVE')
      OR NEW.basis_confirmed_by::text IS DISTINCT FROM app.current_actor_id()
      OR NEW.basis_confirmed_role IS DISTINCT FROM app.current_actor_role()
      OR NEW.basis_confirmed_at IS NULL OR NEW.basis_confirmed_at>clock_timestamp()
      -- 다시 켤 때는 지난 변경 뒤에 새로 확인해야 한다. 꺼 두기 전의 확인을 재사용할 수 없다.
      OR NEW.basis_confirmed_at<=OLD.changed_at
      OR NEW.active_from IS NULL OR NEW.active_from NOT BETWEEN today AND today+1
      OR NEW.previous_check_minute IS NOT NULL THEN
      RAISE EXCEPTION 'morning check is turned on with its basis and consent confirmed for an active store'
        USING ERRCODE='42501';
    END IF;
  ELSIF flip THEN
    IF NEW.active_from IS NOT NULL OR NEW.previous_check_minute IS NOT NULL
      OR (NEW.basis_confirmed_by,NEW.basis_confirmed_at,NEW.basis_confirmed_role,NEW.basis_ref)
         IS DISTINCT FROM
         (OLD.basis_confirmed_by,OLD.basis_confirmed_at,OLD.basis_confirmed_role,OLD.basis_ref) THEN
      RAISE EXCEPTION 'turning a morning check off keeps the last confirmation and clears its start day'
        USING ERRCODE='42501';
    END IF;
  ELSE
    IF (NEW.check_minute IS NOT DISTINCT FROM OLD.check_minute
        AND NEW.monthly_budget_krw IS NOT DISTINCT FROM OLD.monthly_budget_krw)
      OR (NEW.active_from,NEW.basis_confirmed_by,NEW.basis_confirmed_at,NEW.basis_confirmed_role,
          NEW.basis_ref)
         IS DISTINCT FROM
         (OLD.active_from,OLD.basis_confirmed_by,OLD.basis_confirmed_at,OLD.basis_confirmed_role,
          OLD.basis_ref) THEN
      RAISE EXCEPTION 'saving a morning check without turning it on or off changes only its values'
        USING ERRCODE='42501';
    END IF;
    IF NEW.state='on' AND NEW.check_minute IS DISTINCT FROM OLD.check_minute
      AND (NEW.check_minute_effective_from IS NULL
        OR NEW.check_minute_effective_from NOT BETWEEN today AND today+1) THEN
      RAISE EXCEPTION 'a new check time of a running morning check applies from the next day'
        USING ERRCODE='42501';
    END IF;
    IF NEW.state='off' AND (NEW.previous_check_minute IS NOT NULL
        OR NEW.check_minute_effective_from IS NOT NULL) THEN
      RAISE EXCEPTION 'an off morning check applies a new check time at once'
        USING ERRCODE='42501';
    END IF;
  END IF;
  RETURN NEW;
END $$;

-- 하루 증거: 시각은 그 날짜에 적용되는 시각이고, 켠 첫날 전에는 만들 수 없다.
CREATE OR REPLACE FUNCTION app.require_morning_day()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE setting agent_manager_morning_settings; spend bigint; expected_slot timestamptz;
  applied_minute integer;
BEGIN
  SELECT * INTO setting FROM agent_manager_morning_settings
    WHERE tenant_id=NEW.tenant_id AND setting_id=NEW.setting_id FOR SHARE;
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR setting.setting_id IS NULL OR setting.store_id<>NEW.store_id OR setting.state<>'on'
    OR setting.epoch<>NEW.epoch OR setting.monthly_budget_krw IS NULL
    OR NEW.cap_krw<>setting.monthly_budget_krw
    OR setting.active_from IS NULL OR NEW.business_date<setting.active_from
    OR NEW.created_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp() THEN
    RAISE EXCEPTION 'morning check day requires its current owner session and an on setting'
      USING ERRCODE='42501';
  END IF;
  applied_minute:=CASE WHEN setting.check_minute_effective_from IS NOT NULL
      AND NEW.business_date<setting.check_minute_effective_from
    THEN setting.previous_check_minute ELSE setting.check_minute END;
  IF applied_minute IS NULL THEN
    RAISE EXCEPTION 'morning check day needs the check time in force on that day'
      USING ERRCODE='42501';
  END IF;
  expected_slot:=(NEW.business_date::timestamp+make_interval(mins=>applied_minute))
    AT TIME ZONE 'Asia/Seoul';
  IF NEW.business_date IS DISTINCT FROM (timezone('Asia/Seoul',clock_timestamp()))::date
    OR NEW.slot_at IS DISTINCT FROM expected_slot OR expected_slot>clock_timestamp() THEN
    RAISE EXCEPTION 'morning check day must be the database Korean today at its set time'
      USING ERRCODE='42501';
  END IF;
  spend:=app.morning_check_store_spend(NEW.tenant_id,NEW.store_id);
  IF NEW.outcome='opened' THEN
    IF NEW.spent_krw>=NEW.cap_krw OR spend>=NEW.cap_krw THEN
      RAISE EXCEPTION 'morning check opened although the store spend reached its limit'
        USING ERRCODE='42501';
    END IF;
  ELSIF NEW.spent_krw<NEW.cap_krw OR spend<NEW.cap_krw THEN
    RAISE EXCEPTION 'morning check recorded as over the limit while the store spend is below it'
      USING ERRCODE='42501';
  END IF;
  IF NEW.outcome='opened' AND NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.child_case_id AND c.store_id=NEW.store_id
        AND c.owner_kind='agent' AND c.source_type='manager_morning_check'
        AND c.source_ref='morning-check:'||NEW.setting_id::text||':'||NEW.business_date::text
        AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring')) THEN
    RAISE EXCEPTION 'morning check day needs its exact agent-owned child Case' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

REVOKE ALL ON FUNCTION app.morning_setting_values_ok(integer,bigint),
  app.require_morning_setting_owner() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.morning_setting_values_ok(integer,bigint),
  app.require_morning_setting_owner() TO app;

COMMENT ON TABLE agent_manager_morning_settings IS
  'PLAN70 Phase7.8 + D2-10 morning check: one setting per store, off by default, set by an owner or head office with a confirmed basis and consent.';
