-- PLAN71 R2 (RM-02): 파생 업무는 운영 run이 현재 위임 안에서 여는 다섯 번째 출처다.
-- 접수 snapshot, 마감 알림, 반복 회차, 아침 점검의 기존 함수와 트리거는 그대로 둡니다. 파생 업무는
-- 사람이 접수했다는 기록을 만들지 않고, 위임 정책 판과 부모 Case, 부모 run을 증인 행에 남깁니다.
-- 증인 행, 자식 Case, wake, 바인딩, run은 한 트랜잭션에서 함께 확정됩니다.
--
-- 쓰는 순서: 부모 Case -> 자식 Case -> 증인 -> wake -> 바인딩 -> run.

-- 위임 정책 판이 실제로 그 접수 행동을 허용하는지 데이터베이스에서 한 번 더 확인합니다.
-- 0307의 접수 근거 트리거와 같은 규칙이며, 파생 업무 증인이 이 함수를 씁니다.
CREATE OR REPLACE FUNCTION app.require_delegation_grants(
  p_tenant uuid,p_store uuid,p_feature text,p_action text,p_refs text[],p_at timestamptz)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  expected text; ref text; v delegation_policy_versions; granted boolean := false;
BEGIN
  expected := CASE p_feature WHEN 'F03' THEN 'accept_schedule_work'
    WHEN 'F05' THEN 'accept_margin_work' WHEN 'F06' THEN 'accept_grant_work' END;
  IF expected IS NULL OR p_action IS DISTINCT FROM expected THEN
    RAISE EXCEPTION 'delegation action differs from its feature' USING ERRCODE='23503';
  END IF;
  FOREACH ref IN ARRAY p_refs LOOP
    IF ref !~ '^delegation-policy:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:v[0-9]+$' THEN
      RAISE EXCEPTION 'delegation policy reference is malformed' USING ERRCODE='23503';
    END IF;
    SELECT * INTO v FROM delegation_policy_versions WHERE tenant_id=p_tenant
      AND policy_id=split_part(ref,':',2)::uuid AND version=substr(split_part(ref,':',3),2)::integer;
    IF NOT FOUND
      OR (v.store_id IS NOT NULL AND v.store_id<>p_store)
      OR (v.feature_id IS NOT NULL AND v.feature_id<>p_feature)
      OR v.effective_from>p_at
      OR (v.expires_at IS NOT NULL AND v.expires_at<=p_at) THEN
      RAISE EXCEPTION 'delegation policy is not active for this store and feature'
        USING ERRCODE='23503';
    END IF;
    IF EXISTS(SELECT 1 FROM delegation_policy_versions n WHERE n.tenant_id=v.tenant_id
        AND n.policy_id=v.policy_id AND n.version>v.version) THEN
      RAISE EXCEPTION 'delegation relies on a superseded policy version' USING ERRCODE='23503';
    END IF;
    IF p_action=ANY(v.forbidden_actions) THEN
      RAISE EXCEPTION 'delegation action is prohibited' USING ERRCODE='23503';
    END IF;
    IF p_action=ANY(v.allowed_a0_actions) THEN granted := true; END IF;
  END LOOP;
  IF NOT granted THEN
    RAISE EXCEPTION 'delegation has no granting policy version' USING ERRCODE='23503';
  END IF;
END $$;

CREATE TABLE agent_manager_derived_tasks (
  tenant_id uuid NOT NULL,
  task_id uuid NOT NULL,
  store_id uuid NOT NULL,
  parent_case_id uuid NOT NULL,
  parent_run_id uuid NOT NULL,
  -- run 하나가 여는 업무는 최대 3건이다. 같은 숫자가 domain MAX_TASKS_PER_RUN에 있다.
  ordinal smallint NOT NULL CHECK(ordinal BETWEEN 1 AND 3),
  tool_call_ref text NOT NULL CHECK(length(btrim(tool_call_ref)) BETWEEN 1 AND 200),
  feature_id text NOT NULL CHECK(feature_id IN ('F03','F05','F06')),
  work_summary text NOT NULL CHECK(length(btrim(work_summary)) BETWEEN 1 AND 300),
  completion_conditions jsonb NOT NULL CHECK(jsonb_typeof(completion_conditions)='array'
    AND jsonb_array_length(completion_conditions)<=8),
  delegation_action text NOT NULL CHECK(delegation_action IN
    ('accept_schedule_work','accept_margin_work','accept_grant_work')),
  delegation_policy_refs text[] NOT NULL CHECK(cardinality(delegation_policy_refs) BETWEEN 1 AND 4
    AND array_position(delegation_policy_refs,NULL) IS NULL),
  delegation_compiled_digest text NOT NULL CHECK(delegation_compiled_digest ~ '^sha256:[0-9a-f]{64}$'),
  child_case_id uuid NOT NULL,
  acting_for_actor_id uuid NOT NULL,
  acting_for_role text NOT NULL CHECK(acting_for_role IN ('owner','hq_admin')),
  business_date date NOT NULL,
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  PRIMARY KEY(tenant_id,task_id),
  UNIQUE(tenant_id,child_case_id),
  UNIQUE(tenant_id,parent_run_id,ordinal),
  UNIQUE(tenant_id,parent_run_id,tool_call_ref),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,parent_case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,child_case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,acting_for_actor_id) REFERENCES users(tenant_id,id),
  CHECK(business_date=(timezone('Asia/Seoul',created_at))::date)
);
CREATE INDEX derived_task_store_day ON agent_manager_derived_tasks(tenant_id,store_id,business_date);

-- 증인은 부모 Case와 부모 run이 지금 유효하고, 위임이 실제로 그 행동을 허용하며, 상한 안이고, 자식 Case가
-- 정확히 이 증인의 것일 때만 쓰입니다. 쓴 뒤에는 바뀌지 않습니다.
CREATE OR REPLACE FUNCTION app.require_derived_task()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE parent manager_cases; opened_in_run integer; opened_today integer;
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.created_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp() THEN
    RAISE EXCEPTION 'derived task requires its current owner session' USING ERRCODE='42501';
  END IF;
  SELECT * INTO parent FROM manager_cases
    WHERE tenant_id=NEW.tenant_id AND case_id=NEW.parent_case_id FOR UPDATE;
  IF parent.case_id IS NULL OR parent.store_id<>NEW.store_id OR parent.owner_kind<>'agent'
    OR parent.lifecycle NOT IN ('detected','assessing','planned','executing','monitoring')
    OR parent.source_type='manager_derived_task' THEN
    RAISE EXCEPTION 'derived task needs an active agent-owned parent Case that is not itself derived'
      USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM graph_runs r
      JOIN agent_manager_wakeups w ON w.tenant_id=r.tenant_id AND w.run_id=r.run_id
      WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.parent_run_id AND r.capability='mgr01'
        AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
        AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
        AND r.runtime_identity->'authority_context'->>'manager_stage'='agent'
        AND r.runtime_identity->'authority_context'->>'manager_case_id'=NEW.parent_case_id::text
        AND r.runtime_identity->'authority_context'->>'acting_for_actor_id'=NEW.acting_for_actor_id::text
        AND r.runtime_identity->'authority_context'->>'acting_for_role'=NEW.acting_for_role
        AND w.subject_id=NEW.parent_case_id AND w.store_id=NEW.store_id
        AND w.kind IN ('scheduled','source_receipt','responsibility_round','morning_check')
        AND w.expires_at>clock_timestamp()) THEN
    RAISE EXCEPTION 'derived task needs the live operational run of its parent Case'
      USING ERRCODE='42501';
  END IF;
  PERFORM app.require_delegation_grants(NEW.tenant_id,NEW.store_id,NEW.feature_id,
    NEW.delegation_action,NEW.delegation_policy_refs,NEW.created_at);
  -- 매장의 하루 상한은 서로 다른 부모 run이 동시에 열어도 넘지 않도록 직렬화한다. 같은 숫자가
  -- domain MAX_TASKS_PER_STORE_DAY에 있다.
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text||':derived-task-day:'||NEW.store_id::text||':'||NEW.business_date::text,0));
  SELECT count(*) INTO opened_in_run FROM agent_manager_derived_tasks
    WHERE tenant_id=NEW.tenant_id AND parent_run_id=NEW.parent_run_id;
  SELECT count(*) INTO opened_today FROM agent_manager_derived_tasks
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND business_date=NEW.business_date;
  IF NEW.ordinal<>opened_in_run+1 OR opened_today>=10 THEN
    RAISE EXCEPTION 'derived task exceeds its run or store-day limit' USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.child_case_id AND c.store_id=NEW.store_id
        AND c.owner_kind='agent' AND c.source_type='manager_derived_task'
        AND c.source_ref='derived-task:'||NEW.task_id::text AND c.feature_id=NEW.feature_id
        AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring')) THEN
    RAISE EXCEPTION 'derived task needs its exact agent-owned child Case' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER derived_task_binding BEFORE INSERT ON agent_manager_derived_tasks
  FOR EACH ROW EXECUTE FUNCTION app.require_derived_task();
CREATE TRIGGER derived_task_immutable BEFORE UPDATE OR DELETE ON agent_manager_derived_tasks
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

ALTER TABLE agent_manager_derived_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_derived_tasks FORCE ROW LEVEL SECURITY;
CREATE POLICY derived_task_read ON agent_manager_derived_tasks FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id)
    OR (app.current_actor_id() IS NULL AND tenant_id=app.current_tenant_id()));
CREATE POLICY derived_task_write ON agent_manager_derived_tasks FOR INSERT TO app
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
REVOKE ALL ON agent_manager_derived_tasks FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_derived_tasks TO app;

-- 바인딩의 출처가 하나 늘어납니다.
ALTER TABLE agent_manager_case_run_bindings ADD COLUMN derived_task_id uuid;
ALTER TABLE agent_manager_case_run_bindings ADD CONSTRAINT case_run_binding_derived_fk
  FOREIGN KEY(tenant_id,derived_task_id) REFERENCES agent_manager_derived_tasks(tenant_id,task_id);
ALTER TABLE agent_manager_case_run_bindings DROP CONSTRAINT case_run_binding_one_source;
ALTER TABLE agent_manager_case_run_bindings ADD CONSTRAINT case_run_binding_one_source
  CHECK(num_nonnulls(accepted_snapshot_id,grant_alert_id,round_id,morning_day_id,derived_task_id)=1);
CREATE UNIQUE INDEX case_run_binding_derived_once
  ON agent_manager_case_run_bindings(tenant_id,derived_task_id) WHERE derived_task_id IS NOT NULL;

-- wake 종류 목록과 발생 키 규칙이 한 종류만 넓어집니다.
DO $$
DECLARE kind_check text; occurrence_check text;
BEGIN
  SELECT conname INTO kind_check FROM pg_constraint
    WHERE conrelid='agent_manager_wakeups'::regclass AND contype='c'
      AND pg_get_constraintdef(oid) LIKE '%''message''::text%''morning_check''::text%'
      AND pg_get_constraintdef(oid) NOT LIKE '%occurrence_key%';
  SELECT conname INTO occurrence_check FROM pg_constraint
    WHERE conrelid='agent_manager_wakeups'::regclass AND contype='c'
      AND pg_get_constraintdef(oid) LIKE '%''morning_check''::text%occurrence_key IS NOT NULL%';
  IF kind_check IS NULL OR occurrence_check IS NULL THEN
    RAISE EXCEPTION 'manager wake kind constraints were not found';
  END IF;
  EXECUTE format('ALTER TABLE agent_manager_wakeups DROP CONSTRAINT %I',kind_check);
  EXECUTE format('ALTER TABLE agent_manager_wakeups DROP CONSTRAINT %I',occurrence_check);
END $$;
ALTER TABLE agent_manager_wakeups ADD CONSTRAINT agent_manager_wakeups_kind_check
  CHECK(kind IN ('message','scheduled','source_receipt','responsibility_round','morning_check',
    'derived_task'));
ALTER TABLE agent_manager_wakeups ADD CONSTRAINT agent_manager_wakeups_occurrence_by_kind
  CHECK((kind IN ('scheduled','responsibility_round','morning_check','derived_task'))
    =(occurrence_key IS NOT NULL));

CREATE OR REPLACE FUNCTION app.require_derived_task_wakeup()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE run_identity jsonb; run_authority jsonb; case_row manager_cases;
  task agent_manager_derived_tasks;
BEGIN
  IF TG_OP='UPDATE' OR NEW.kind<>'derived_task'
    OR NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.conversation_id IS NOT NULL OR NEW.message_id IS NOT NULL
    OR NEW.prepared_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR NEW.expires_at>NEW.prepared_at+interval '1 hour' THEN
    RAISE EXCEPTION 'derived task wake requires its current bounded owner' USING ERRCODE='42501';
  END IF;
  SELECT * INTO task FROM agent_manager_derived_tasks
    WHERE tenant_id=NEW.tenant_id AND task_id=NEW.source_id;
  SELECT * INTO case_row FROM manager_cases
    WHERE tenant_id=NEW.tenant_id AND case_id=NEW.subject_id FOR UPDATE;
  IF task.task_id IS NULL OR case_row.case_id IS NULL
    OR task.child_case_id<>NEW.subject_id OR task.store_id<>NEW.store_id
    OR task.acting_for_actor_id<>NEW.acting_for_actor_id
    OR task.acting_for_role<>NEW.acting_for_role
    OR task.expires_at<NEW.expires_at
    OR case_row.store_id<>NEW.store_id OR case_row.owner_kind<>'agent'
    OR case_row.lifecycle NOT IN ('detected','assessing','planned','executing','monitoring')
    OR case_row.source_type<>'manager_derived_task'
    OR case_row.source_ref<>'derived-task:'||task.task_id::text
    OR NEW.occurrence_key IS DISTINCT FROM 'once'
    OR NEW.idempotency_key IS DISTINCT FROM 'manager-agent:derived_task:'
      ||NEW.source_id::text||':'||NEW.subject_id::text||':'||NEW.occurrence_key THEN
    RAISE EXCEPTION 'derived task wake differs from its exact witness, Case or occurrence'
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
    RAISE EXCEPTION 'derived task wake differs from its frozen service run' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app.require_derived_run_binding()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE wake_row agent_manager_wakeups; case_row manager_cases; task agent_manager_derived_tasks;
  source_hash text; expected_hash text;
BEGIN
  SELECT * INTO wake_row FROM agent_manager_wakeups WHERE tenant_id=NEW.tenant_id AND run_id=NEW.run_id;
  SELECT * INTO task FROM agent_manager_derived_tasks
    WHERE tenant_id=NEW.tenant_id AND task_id=NEW.derived_task_id;
  SELECT * INTO case_row FROM manager_cases WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id FOR UPDATE;
  IF NEW.accepted_snapshot_id IS NOT NULL OR NEW.grant_alert_id IS NOT NULL OR NEW.round_id IS NOT NULL
    OR NEW.morning_day_id IS NOT NULL
    OR wake_row.kind IS DISTINCT FROM 'derived_task'
    OR wake_row.source_id IS DISTINCT FROM NEW.derived_task_id
    OR wake_row.subject_id IS DISTINCT FROM NEW.case_id OR wake_row.store_id IS DISTINCT FROM NEW.store_id
    OR wake_row.expires_at IS DISTINCT FROM NEW.expires_at OR NEW.expires_at<=clock_timestamp()
    OR task.task_id IS NULL OR task.child_case_id<>NEW.case_id OR task.store_id<>NEW.store_id
    OR NEW.business_date IS DISTINCT FROM task.business_date
    OR case_row.store_id IS DISTINCT FROM NEW.store_id
    OR case_row.version IS DISTINCT FROM NEW.frozen_case_version
    OR task.retention_policy_ref<>NEW.retention_policy_ref THEN
    RAISE EXCEPTION 'derived task run binding differs from its exact witness and Case'
      USING ERRCODE='42501';
  END IF;
  source_hash:=encode(digest(convert_to('{"business_date":'||to_jsonb(task.business_date::text)::text||
    ',"parent_run_id":'||to_jsonb(task.parent_run_id::text)::text||
    ',"task_id":'||to_jsonb(task.task_id::text)::text||'}','UTF8'),'sha256'),'hex');
  expected_hash:=encode(digest(convert_to('{"business_date":'||to_jsonb(NEW.business_date::text)::text||
    ',"case_id":'||to_jsonb(NEW.case_id::text)::text||',"review_hash":null,"snapshot_id":null'||
    ',"source_hash":'||to_jsonb(source_hash)::text||'}','UTF8'),'sha256'),'hex');
  IF NEW.source_payload_sha256 IS DISTINCT FROM source_hash
    OR wake_row.source_sha256 IS DISTINCT FROM expected_hash THEN
    RAISE EXCEPTION 'derived task source hash differs from its canonical witness' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

-- wake, 바인딩, 증인은 함께 확정되거나 함께 취소됩니다.
CREATE OR REPLACE FUNCTION app.require_derived_wake_bundle()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_manager_case_run_bindings b
      JOIN agent_manager_derived_tasks d ON d.tenant_id=b.tenant_id AND d.task_id=b.derived_task_id
    WHERE b.tenant_id=NEW.tenant_id AND b.run_id=NEW.run_id AND b.derived_task_id=NEW.source_id
      AND b.case_id=NEW.subject_id AND d.child_case_id=NEW.subject_id) THEN
    RAISE EXCEPTION 'derived task wake needs its atomic witness and binding' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;

DROP TRIGGER manager_case_run_binding ON agent_manager_case_run_bindings;
CREATE TRIGGER manager_case_run_binding BEFORE INSERT ON agent_manager_case_run_bindings
  FOR EACH ROW WHEN(NEW.round_id IS NULL AND NEW.morning_day_id IS NULL AND NEW.derived_task_id IS NULL)
  EXECUTE FUNCTION app.require_manager_case_run_binding();
CREATE TRIGGER derived_run_binding BEFORE INSERT ON agent_manager_case_run_bindings
  FOR EACH ROW WHEN(NEW.derived_task_id IS NOT NULL) EXECUTE FUNCTION app.require_derived_run_binding();
CREATE TRIGGER derived_wakeup_binding BEFORE INSERT OR UPDATE ON agent_manager_wakeups
  FOR EACH ROW WHEN(NEW.kind='derived_task') EXECUTE FUNCTION app.require_derived_task_wakeup();
CREATE CONSTRAINT TRIGGER derived_atomic_wake AFTER INSERT ON agent_manager_wakeups
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.kind='derived_task')
  EXECUTE FUNCTION app.require_derived_wake_bundle();

-- 같은 run 권한 가드 세 개가 새 wake 종류와 출처를 인정합니다. 설치된 본문은 유지하고 wake 종류
-- 목록과 정확한 출처 조건만 더합니다. 각 재작성은 앵커가 정확히 한 번 있고 가드가 아직 이 종류를
-- 모를 때만 진행하므로, 다른 이전 정의는 조용히 조건을 잃지 않고 크게 실패합니다.
DO $$
DECLARE installed text;
BEGIN
  SELECT pg_get_functiondef('app.require_manager_agent_case_tool_receipt()'::regprocedure)
    INTO installed;
  IF installed LIKE '%derived_task%'
    OR (SELECT count(*) FROM regexp_matches(installed,'w\.kind IN \(([^)]*)\)','g'))<>1 THEN
    RAISE EXCEPTION 'tool receipt guard does not match the expected prior definition';
  END IF;
  EXECUTE regexp_replace(installed,'(w\.kind IN \([^)]*)\)','\1,''derived_task'')');
END $$;

DO $$
DECLARE installed text;
  md_join text := 'LEFT JOIN agent_manager_morning_days md ON md.tenant_id=b.tenant_id AND md.day_id=b.morning_day_id';
  expiry text := 'COALESCE(s.expires_at,d.expires_at,nr.expires_at,md.expires_at)';
BEGIN
  SELECT pg_get_functiondef('app.require_manager_operational_output()'::regprocedure) INTO installed;
  IF installed LIKE '%derived_task%'
    OR (SELECT count(*) FROM regexp_matches(installed,'w\.kind IN \(([^)]*)\)','g'))<>1
    OR (length(installed)-length(replace(installed,md_join,'')))/length(md_join)<>1
    OR (length(installed)-length(replace(installed,expiry,'')))/length(expiry)<>1 THEN
    RAISE EXCEPTION 'operational output guard does not match the expected prior definition';
  END IF;
  installed:=regexp_replace(installed,'(w\.kind IN \([^)]*)\)','\1,''derived_task'')');
  installed:=replace(installed,md_join,md_join||'
    LEFT JOIN agent_manager_derived_tasks dt ON dt.tenant_id=b.tenant_id AND dt.task_id=b.derived_task_id');
  installed:=replace(installed,expiry,'COALESCE(s.expires_at,d.expires_at,nr.expires_at,md.expires_at,dt.expires_at)');
  EXECUTE installed;
END $$;

DO $$
DECLARE installed text;
  tail text := '||md.business_date::text))';
  derived text := '||md.business_date::text)
          OR EXISTS(SELECT 1 FROM agent_manager_derived_tasks dt
            WHERE dt.tenant_id=b.tenant_id AND dt.task_id=b.derived_task_id
              AND dt.child_case_id=NEW.case_id AND dt.store_id=NEW.store_id
              AND dt.expires_at=NEW.expires_at AND dt.retention_policy_ref=NEW.retention_policy_ref
              AND dt.acting_for_actor_id=NEW.acting_for_actor_id
              AND dt.acting_for_role=NEW.acting_for_role
              AND current_case.source_type=''manager_derived_task''
              AND current_case.source_ref=''derived-task:''||dt.task_id::text))';
BEGIN
  SELECT pg_get_functiondef('app.require_manager_action_choice()'::regprocedure) INTO installed;
  IF installed LIKE '%derived_task%'
    OR (SELECT count(*) FROM regexp_matches(installed,'w\.kind IN \(([^)]*)\)','g'))<>1
    OR (length(installed)-length(replace(installed,tail,'')))/length(tail)<>1 THEN
    RAISE EXCEPTION 'action choice guard does not match the expected prior definition';
  END IF;
  installed:=regexp_replace(installed,'(w\.kind IN \([^)]*)\)','\1,''derived_task'')');
  EXECUTE replace(installed,tail,derived);
END $$;

REVOKE ALL ON FUNCTION app.require_delegation_grants(uuid,uuid,text,text,text[],timestamptz),
  app.require_derived_task(),app.require_derived_task_wakeup(),app.require_derived_run_binding(),
  app.require_derived_wake_bundle() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_delegation_grants(uuid,uuid,text,text,text[],timestamptz),
  app.require_derived_task(),app.require_derived_task_wakeup(),app.require_derived_run_binding(),
  app.require_derived_wake_bundle() TO app;
COMMENT ON TABLE agent_manager_derived_tasks IS
  'PLAN71 R2 immutable witness: a task an operational run opened inside the owner current delegation, without a human acceptance record.';
