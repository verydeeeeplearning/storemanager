-- PLAN_70 Phase 7.8 (A2): a morning day is the fourth, exact source of an operational mgr01 run.
-- The accepted-snapshot, deadline and native-round branches keep their installed functions
-- untouched. A morning day gets its own wake kind, wake guard, binding guard and atomic bundle.
ALTER TABLE agent_manager_case_run_bindings ADD COLUMN morning_day_id uuid;
ALTER TABLE agent_manager_case_run_bindings ADD CONSTRAINT case_run_binding_morning_fk
  FOREIGN KEY(tenant_id,morning_day_id) REFERENCES agent_manager_morning_days(tenant_id,day_id);
ALTER TABLE agent_manager_case_run_bindings DROP CONSTRAINT case_run_binding_one_source;
ALTER TABLE agent_manager_case_run_bindings ADD CONSTRAINT case_run_binding_one_source
  CHECK(num_nonnulls(accepted_snapshot_id,grant_alert_id,round_id,morning_day_id)=1);
CREATE UNIQUE INDEX case_run_binding_morning_once
  ON agent_manager_case_run_bindings(tenant_id,morning_day_id) WHERE morning_day_id IS NOT NULL;

-- The wake kind list and the occurrence rule widen by exactly one kind.
DO $$
DECLARE kind_check text; occurrence_check text;
BEGIN
  SELECT conname INTO kind_check FROM pg_constraint
    WHERE conrelid='agent_manager_wakeups'::regclass AND contype='c'
      AND pg_get_constraintdef(oid) LIKE '%''message''::text%''source_receipt''::text%'
      AND pg_get_constraintdef(oid) NOT LIKE '%occurrence_key%';
  SELECT conname INTO occurrence_check FROM pg_constraint
    WHERE conrelid='agent_manager_wakeups'::regclass AND contype='c'
      AND pg_get_constraintdef(oid) LIKE '%''responsibility_round''::text%occurrence_key IS NOT NULL%';
  IF kind_check IS NULL OR occurrence_check IS NULL THEN
    RAISE EXCEPTION 'manager wake kind constraints were not found';
  END IF;
  EXECUTE format('ALTER TABLE agent_manager_wakeups DROP CONSTRAINT %I',kind_check);
  EXECUTE format('ALTER TABLE agent_manager_wakeups DROP CONSTRAINT %I',occurrence_check);
END $$;
ALTER TABLE agent_manager_wakeups ADD CONSTRAINT agent_manager_wakeups_kind_check
  CHECK(kind IN ('message','scheduled','source_receipt','responsibility_round','morning_check'));
ALTER TABLE agent_manager_wakeups ADD CONSTRAINT agent_manager_wakeups_occurrence_by_kind
  CHECK((kind IN ('scheduled','responsibility_round','morning_check'))=(occurrence_key IS NOT NULL));

-- Model spend of one store's morning checks in the current Korean month, from the shared
-- tenant-month admission ledger. The ledger keeps one tenant-wide cap; this is the per-store
-- reading of it for the morning check's own admission, never a second ledger.
CREATE OR REPLACE FUNCTION app.morning_check_store_spend(p_tenant uuid,p_store uuid)
RETURNS bigint LANGUAGE sql STABLE SECURITY INVOKER
SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT COALESCE(sum(r.reserved_cost_krw),0)::bigint
  FROM tenant_monthly_model_budget_reservations r
    JOIN agent_manager_case_run_bindings b ON b.tenant_id=r.tenant_id AND b.run_id=r.run_id
    JOIN agent_manager_morning_days d ON d.tenant_id=b.tenant_id AND d.day_id=b.morning_day_id
  WHERE r.tenant_id=p_tenant AND d.store_id=p_store
    AND r.month_start=date_trunc('month',timezone('Asia/Seoul',clock_timestamp()))::date
    AND r.status IN ('reserved','settled')
$$;

CREATE OR REPLACE FUNCTION app.require_morning_wakeup()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE run_identity jsonb; run_authority jsonb; case_row manager_cases;
  day_row agent_manager_morning_days; setting agent_manager_morning_settings;
BEGIN
  IF TG_OP='UPDATE' OR NEW.kind<>'morning_check'
    OR NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.conversation_id IS NOT NULL OR NEW.message_id IS NOT NULL
    OR NEW.prepared_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR NEW.expires_at>NEW.prepared_at+interval '1 hour' THEN
    RAISE EXCEPTION 'morning wake requires its current bounded owner' USING ERRCODE='42501';
  END IF;
  SELECT * INTO day_row FROM agent_manager_morning_days
    WHERE tenant_id=NEW.tenant_id AND day_id=NEW.source_id;
  SELECT * INTO setting FROM agent_manager_morning_settings
    WHERE tenant_id=NEW.tenant_id AND setting_id=day_row.setting_id FOR SHARE;
  SELECT * INTO case_row FROM manager_cases
    WHERE tenant_id=NEW.tenant_id AND case_id=NEW.subject_id FOR UPDATE;
  IF day_row.day_id IS NULL OR setting.setting_id IS NULL OR case_row.case_id IS NULL
    OR day_row.outcome<>'opened' OR day_row.child_case_id<>NEW.subject_id
    OR day_row.store_id<>NEW.store_id
    OR day_row.acting_for_actor_id<>NEW.acting_for_actor_id
    OR day_row.acting_for_role<>NEW.acting_for_role
    OR setting.state<>'on' OR setting.epoch<>day_row.epoch
    OR day_row.expires_at<NEW.expires_at
    OR case_row.store_id<>NEW.store_id OR case_row.owner_kind<>'agent'
    OR case_row.lifecycle NOT IN ('detected','assessing','planned','executing','monitoring')
    OR case_row.source_type<>'manager_morning_check'
    OR case_row.source_ref<>'morning-check:'||day_row.setting_id::text||':'
      ||day_row.business_date::text
    OR NEW.occurrence_key IS DISTINCT FROM 'd'||to_char(day_row.business_date,'YYYYMMDD')
    OR NEW.idempotency_key IS DISTINCT FROM 'manager-agent:morning_check:'
      ||NEW.source_id::text||':'||NEW.subject_id::text||':'||NEW.occurrence_key THEN
    RAISE EXCEPTION 'morning wake differs from its exact day, setting, Case or occurrence'
      USING ERRCODE='42501';
  END IF;
  SELECT r.runtime_identity INTO run_identity FROM graph_runs r JOIN proactive_service_principals p
    ON p.tenant_id=r.tenant_id WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id
    AND r.capability='mgr01' AND p.active AND r.runtime_identity->>'actor_id'=p.principal_id::text
    AND r.runtime_identity->'authority_context'->>'service_credential_version'=p.credential_version
    AND r.runtime_identity->'authority_context'->>'service_revocation_epoch'=p.revocation_epoch::text;
  run_authority:=run_identity->'authority_context';
  IF run_identity IS NULL OR run_identity->>'actor_role'<>'platform_service_account'
    OR run_identity->>'auth_type'<>'platform_service_account'
    OR run_identity->>'caller_actor_id' IS DISTINCT FROM NEW.acting_for_actor_id::text
    OR run_identity->>'store_id' IS DISTINCT FROM NEW.store_id::text
    OR run_identity->>'idempotency_key' IS DISTINCT FROM NEW.idempotency_key
    OR run_authority->>'manager_stage' IS DISTINCT FROM 'agent'
    OR run_authority->>'manager_wakeup_kind' IS DISTINCT FROM NEW.kind
    OR run_authority->>'manager_case_id' IS DISTINCT FROM NEW.subject_id::text
    OR (run_authority->>'manager_case_version')::integer IS DISTINCT FROM case_row.version
    OR run_authority->>'manager_source_id' IS DISTINCT FROM NEW.source_id::text
    OR run_authority->>'acting_for_actor_id' IS DISTINCT FROM NEW.acting_for_actor_id::text
    OR run_authority->>'acting_for_role' IS DISTINCT FROM NEW.acting_for_role
    OR run_authority->>'manager_input_sha256' IS DISTINCT FROM NEW.source_sha256
    OR (run_authority->>'manager_input_prepared_at')::timestamptz IS DISTINCT FROM NEW.prepared_at
    OR (run_authority->>'manager_input_expires_at')::timestamptz IS DISTINCT FROM NEW.expires_at THEN
    RAISE EXCEPTION 'morning wake differs from its frozen service run' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app.require_morning_run_binding()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE wake_row agent_manager_wakeups; case_row manager_cases; day_row agent_manager_morning_days;
  source_hash text; expected_hash text;
BEGIN
  SELECT * INTO wake_row FROM agent_manager_wakeups WHERE tenant_id=NEW.tenant_id AND run_id=NEW.run_id;
  SELECT * INTO day_row FROM agent_manager_morning_days
    WHERE tenant_id=NEW.tenant_id AND day_id=NEW.morning_day_id;
  SELECT * INTO case_row FROM manager_cases WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id FOR UPDATE;
  IF NEW.accepted_snapshot_id IS NOT NULL OR NEW.grant_alert_id IS NOT NULL OR NEW.round_id IS NOT NULL
    OR wake_row.kind IS DISTINCT FROM 'morning_check'
    OR wake_row.source_id IS DISTINCT FROM NEW.morning_day_id
    OR wake_row.subject_id IS DISTINCT FROM NEW.case_id OR wake_row.store_id IS DISTINCT FROM NEW.store_id
    OR wake_row.expires_at IS DISTINCT FROM NEW.expires_at OR NEW.expires_at<=clock_timestamp()
    OR day_row.day_id IS NULL OR day_row.outcome<>'opened' OR day_row.child_case_id<>NEW.case_id
    OR day_row.store_id<>NEW.store_id
    OR NEW.business_date IS DISTINCT FROM day_row.business_date
    OR case_row.store_id IS DISTINCT FROM NEW.store_id
    OR case_row.version IS DISTINCT FROM NEW.frozen_case_version
    OR day_row.retention_policy_ref<>NEW.retention_policy_ref THEN
    RAISE EXCEPTION 'morning run binding differs from its exact day witness and Case'
      USING ERRCODE='42501';
  END IF;
  source_hash:=encode(digest(convert_to('{"business_date":'||to_jsonb(day_row.business_date::text)::text||
    ',"day_id":'||to_jsonb(day_row.day_id::text)::text||',"epoch":'||day_row.epoch::text||
    ',"setting_id":'||to_jsonb(day_row.setting_id::text)::text||'}','UTF8'),'sha256'),'hex');
  expected_hash:=encode(digest(convert_to('{"business_date":'||to_jsonb(NEW.business_date::text)::text||
    ',"case_id":'||to_jsonb(NEW.case_id::text)::text||',"review_hash":null,"snapshot_id":null'||
    ',"source_hash":'||to_jsonb(source_hash)::text||'}','UTF8'),'sha256'),'hex');
  IF NEW.source_payload_sha256 IS DISTINCT FROM source_hash
    OR wake_row.source_sha256 IS DISTINCT FROM expected_hash THEN
    RAISE EXCEPTION 'morning source hash differs from its canonical day witness' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

-- The wake, the binding and the day witness commit together or not at all.
CREATE OR REPLACE FUNCTION app.require_morning_wake_bundle()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_manager_case_run_bindings b
      JOIN agent_manager_morning_days d ON d.tenant_id=b.tenant_id AND d.day_id=b.morning_day_id
    WHERE b.tenant_id=NEW.tenant_id AND b.run_id=NEW.run_id AND b.morning_day_id=NEW.source_id
      AND b.case_id=NEW.subject_id AND d.child_case_id=NEW.subject_id) THEN
    RAISE EXCEPTION 'morning wake needs its atomic day witness and binding' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;

DROP TRIGGER manager_case_run_binding ON agent_manager_case_run_bindings;
CREATE TRIGGER manager_case_run_binding BEFORE INSERT ON agent_manager_case_run_bindings
  FOR EACH ROW WHEN(NEW.round_id IS NULL AND NEW.morning_day_id IS NULL)
  EXECUTE FUNCTION app.require_manager_case_run_binding();
CREATE TRIGGER morning_run_binding BEFORE INSERT ON agent_manager_case_run_bindings
  FOR EACH ROW WHEN(NEW.morning_day_id IS NOT NULL) EXECUTE FUNCTION app.require_morning_run_binding();
CREATE TRIGGER morning_wakeup_binding BEFORE INSERT OR UPDATE ON agent_manager_wakeups
  FOR EACH ROW WHEN(NEW.kind='morning_check') EXECUTE FUNCTION app.require_morning_wakeup();
CREATE CONSTRAINT TRIGGER morning_atomic_wake AFTER INSERT ON agent_manager_wakeups
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.kind='morning_check')
  EXECUTE FUNCTION app.require_morning_wake_bundle();

REVOKE ALL ON FUNCTION app.morning_check_store_spend(uuid,uuid),app.require_morning_wakeup(),
  app.require_morning_run_binding(),app.require_morning_wake_bundle() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.morning_check_store_spend(uuid,uuid),app.require_morning_wakeup(),
  app.require_morning_run_binding(),app.require_morning_wake_bundle() TO app;
