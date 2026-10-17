-- PLAN_70 Phase 7.8 (A2): the default morning check is a store setting and a daily witness.
-- It is not a human acceptance: no accepted snapshot, no signed command and no responsibility
-- parent is created or borrowed, so the 'only a human-accepted responsibility repeats' rule of
-- the native responsibility tables stays exactly as installed (0192).
--
-- Lock order for every writer: setting -> child Case -> day witness -> wake -> binding -> run.
CREATE TABLE agent_manager_morning_settings (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  setting_id uuid NOT NULL,
  store_id uuid NOT NULL,
  state text NOT NULL CHECK(state IN ('on','off')),
  version integer NOT NULL CHECK(version>=1),
  epoch integer NOT NULL CHECK(epoch>=0),
  check_minute integer NOT NULL CHECK(check_minute BETWEEN 0 AND 1439),
  monthly_budget_krw bigint NOT NULL CHECK(monthly_budget_krw>=0),
  policy_ref text NOT NULL CHECK(length(btrim(policy_ref)) BETWEEN 1 AND 200),
  created_at timestamptz NOT NULL,
  changed_at timestamptz NOT NULL,
  changed_by uuid,
  change_idempotency_key text CHECK(change_idempotency_key IS NULL
    OR length(btrim(change_idempotency_key)) BETWEEN 1 AND 200),
  PRIMARY KEY(tenant_id,setting_id),
  UNIQUE(tenant_id,store_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,changed_by) REFERENCES users(tenant_id,id),
  CHECK(changed_at>=created_at),
  CHECK((version=1)=(changed_by IS NULL AND change_idempotency_key IS NULL))
);

CREATE TABLE agent_manager_morning_days (
  tenant_id uuid NOT NULL,
  day_id uuid NOT NULL,
  setting_id uuid NOT NULL,
  store_id uuid NOT NULL,
  epoch integer NOT NULL CHECK(epoch>=0),
  business_date date NOT NULL,
  slot_at timestamptz NOT NULL,
  outcome text NOT NULL CHECK(outcome IN ('opened','budget_exhausted')),
  child_case_id uuid,
  acting_for_actor_id uuid NOT NULL,
  acting_for_role text NOT NULL CHECK(acting_for_role IN ('owner','hq_admin')),
  spent_krw bigint NOT NULL CHECK(spent_krw>=0),
  cap_krw bigint NOT NULL CHECK(cap_krw>=0),
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  PRIMARY KEY(tenant_id,day_id),
  -- One check per store and Korean day, whatever the epoch: turning it off and on never reopens a day.
  UNIQUE(tenant_id,store_id,business_date),
  UNIQUE(tenant_id,child_case_id),
  FOREIGN KEY(tenant_id,setting_id) REFERENCES agent_manager_morning_settings(tenant_id,setting_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,child_case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,acting_for_actor_id) REFERENCES users(tenant_id,id),
  CHECK((outcome='opened')=(child_case_id IS NOT NULL)),
  CHECK((outcome='opened')=(spent_krw<cap_krw)),
  CHECK(business_date=(timezone('Asia/Seoul',slot_at))::date)
);
CREATE INDEX morning_day_store ON agent_manager_morning_days(tenant_id,store_id,business_date DESC);

-- The default setting is created by the tick's tenant worker only, and always starts on.
CREATE OR REPLACE FUNCTION app.require_morning_setting()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF app.current_actor_id() IS NOT NULL OR NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.state<>'on' OR NEW.version<>1 OR NEW.epoch<>0
    OR NEW.created_at>clock_timestamp()
    OR NOT EXISTS(SELECT 1 FROM stores s WHERE s.tenant_id=NEW.tenant_id AND s.id=NEW.store_id
      AND s.onboarding_state='STORE_ACTIVE') THEN
    RAISE EXCEPTION 'morning check default is adopted by the tenant worker for an active store'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER morning_setting_adoption BEFORE INSERT ON agent_manager_morning_settings
  FOR EACH ROW EXECUTE FUNCTION app.require_morning_setting();

-- Only the owner/head-office compare-and-set may change a setting: state flips, version and
-- epoch move by one together, and nothing else in the row changes.
CREATE OR REPLACE FUNCTION app.guard_morning_setting_update()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'morning check settings are kept' USING ERRCODE='42501';
  END IF;
  IF NEW.state=OLD.state OR NEW.version<>OLD.version+1 OR NEW.epoch<>OLD.epoch+1
    OR NEW.changed_at<OLD.changed_at OR NEW.changed_at>clock_timestamp()
    OR NEW.changed_by::text IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() NOT IN ('owner','hq_admin')
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR (to_jsonb(NEW)-ARRAY['state','version','epoch','changed_at','changed_by',
        'change_idempotency_key'])
       IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','version','epoch','changed_at','changed_by',
        'change_idempotency_key']) THEN
    RAISE EXCEPTION 'a morning check changes once per compare-and-set by an owner or head office'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER morning_setting_guard BEFORE UPDATE OR DELETE ON agent_manager_morning_settings
  FOR EACH ROW EXECUTE FUNCTION app.guard_morning_setting_update();

-- A day witness records the database's own Korean today at the set time, the exact spend that was
-- compared with the store's limit, and (when opened) the one child Case. It is the only way a
-- check opens, and it never changes after it is written.
CREATE OR REPLACE FUNCTION app.require_morning_day()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE setting agent_manager_morning_settings; spend bigint; expected_slot timestamptz;
BEGIN
  SELECT * INTO setting FROM agent_manager_morning_settings
    WHERE tenant_id=NEW.tenant_id AND setting_id=NEW.setting_id FOR SHARE;
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR setting.setting_id IS NULL OR setting.store_id<>NEW.store_id OR setting.state<>'on'
    OR setting.epoch<>NEW.epoch OR NEW.cap_krw<>setting.monthly_budget_krw
    OR NEW.created_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp() THEN
    RAISE EXCEPTION 'morning check day requires its current owner session and an on setting'
      USING ERRCODE='42501';
  END IF;
  expected_slot:=(NEW.business_date::timestamp+make_interval(mins=>setting.check_minute))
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
CREATE TRIGGER morning_day_binding BEFORE INSERT ON agent_manager_morning_days
  FOR EACH ROW EXECUTE FUNCTION app.require_morning_day();
CREATE TRIGGER morning_day_immutable BEFORE UPDATE OR DELETE ON agent_manager_morning_days
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

ALTER TABLE agent_manager_morning_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_morning_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY morning_setting_read ON agent_manager_morning_settings FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id)
    OR (app.current_actor_id() IS NULL AND tenant_id=app.current_tenant_id()));
CREATE POLICY morning_setting_adopt ON agent_manager_morning_settings FOR INSERT TO app
  WITH CHECK(app.current_actor_id() IS NULL AND tenant_id=app.current_tenant_id());
CREATE POLICY morning_setting_change ON agent_manager_morning_settings FOR UPDATE TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
ALTER TABLE agent_manager_morning_days ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_morning_days FORCE ROW LEVEL SECURITY;
CREATE POLICY morning_day_read ON agent_manager_morning_days FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id)
    OR (app.current_actor_id() IS NULL AND tenant_id=app.current_tenant_id()));
CREATE POLICY morning_day_write ON agent_manager_morning_days FOR INSERT TO app
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
REVOKE ALL ON agent_manager_morning_settings,agent_manager_morning_days FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT,UPDATE ON agent_manager_morning_settings TO app;
GRANT SELECT,INSERT ON agent_manager_morning_days TO app;
REVOKE ALL ON FUNCTION app.require_morning_setting(),app.guard_morning_setting_update(),
  app.require_morning_day() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_morning_setting(),app.guard_morning_setting_update(),
  app.require_morning_day() TO app;
COMMENT ON TABLE agent_manager_morning_settings IS
  'PLAN70 Phase7.8 default morning check: one setting per store, on by product default, off by owner or head office.';
COMMENT ON TABLE agent_manager_morning_days IS
  'PLAN70 Phase7.8 immutable daily witness: one per store and Korean day, opened or stopped by the store model-cost limit.';
