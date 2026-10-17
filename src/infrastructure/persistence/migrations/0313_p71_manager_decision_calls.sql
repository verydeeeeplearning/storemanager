-- PLAN71 R2 (DEC-16): 매니저가 runtime에 구성한 Decision 호출의 기록.
-- 호출 전에 요청(질문, 후보, 근거 참조)을 쓰고, 응답을 받으면 같은 행에 결과를 채웁니다. 근거 발췌
-- 원문은 담지 않고 해시만 담습니다. 상한은 문구나 호출 ID가 아니라 run, 목표, 매장에 걸립니다.
-- 아래 숫자는 domain ports/manager_decision_calls.py 의 상수와 같고, 시험이 대조합니다.
CREATE TABLE agent_manager_decision_calls (
  tenant_id uuid NOT NULL,
  call_id uuid NOT NULL,
  store_id uuid NOT NULL,
  run_id uuid NOT NULL,
  tool_call_ref text NOT NULL CHECK(length(btrim(tool_call_ref)) BETWEEN 1 AND 200),
  ordinal smallint NOT NULL CHECK(ordinal BETWEEN 1 AND 5),
  case_id uuid,
  goal_id uuid,
  acting_for_actor_id uuid NOT NULL,
  use text NOT NULL CHECK(use IN ('next_step','prioritize','information_sufficiency','draft_review')),
  spec jsonb NOT NULL CHECK(jsonb_typeof(spec)='object'),
  request_digest text NOT NULL CHECK(request_digest ~ '^[0-9a-f]{64}$'),
  shown boolean NOT NULL,
  status text NOT NULL CHECK(status IN ('requested','answered','unavailable')),
  attempts smallint NOT NULL CHECK(attempts BETWEEN 1 AND 2),
  outcome jsonb CHECK(outcome IS NULL OR jsonb_typeof(outcome)='array'),
  reason text CHECK(reason IS NULL OR reason ~ '^[a-z_]{1,40}$'),
  business_date date NOT NULL,
  created_at timestamptz NOT NULL,
  completed_at timestamptz,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  PRIMARY KEY(tenant_id,call_id),
  UNIQUE(tenant_id,run_id,tool_call_ref),
  UNIQUE(tenant_id,run_id,ordinal),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,acting_for_actor_id) REFERENCES users(tenant_id,id),
  CHECK((status='requested')=(completed_at IS NULL)),
  CHECK((status='answered')=(outcome IS NOT NULL)),
  CHECK((status='unavailable')=(reason IS NOT NULL)),
  CHECK((goal_id IS NULL) OR (case_id IS NOT NULL)),
  CHECK(business_date=(timezone('Asia/Seoul',created_at))::date)
);
CREATE INDEX decision_calls_goal_day ON agent_manager_decision_calls(tenant_id,goal_id,business_date)
  WHERE goal_id IS NOT NULL;
CREATE INDEX decision_calls_store_day ON agent_manager_decision_calls(tenant_id,store_id,business_date);

-- 호출 기록은 지금 유효한 run과 그 run의 점주 세션에서만 쓰이고, 상한 안이어야 합니다.
CREATE OR REPLACE FUNCTION app.require_decision_call()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE run_row graph_runs; in_run integer; goal_today integer; store_today integer;
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_repository_scope_allowed(NEW.tenant_id,NEW.store_id)
    OR NEW.created_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR NEW.status<>'requested' OR NEW.attempts<>1 THEN
    RAISE EXCEPTION 'decision call requires its current owner session and a fresh request'
      USING ERRCODE='42501';
  END IF;
  SELECT * INTO run_row FROM graph_runs WHERE tenant_id=NEW.tenant_id AND run_id=NEW.run_id;
  IF run_row.run_id IS NULL OR run_row.lease_expires_at<=clock_timestamp()
    OR run_row.stop_requested_at IS NOT NULL
    OR run_row.status NOT IN ('created','context_loading','planning','running','resuming','dispatching')
    OR run_row.runtime_identity->>'store_id' IS DISTINCT FROM NEW.store_id::text
    OR COALESCE(run_row.runtime_identity->'authority_context'->>'acting_for_actor_id',
         run_row.runtime_identity->>'actor_id') IS DISTINCT FROM NEW.acting_for_actor_id::text
    OR run_row.runtime_identity->'authority_context'->>'manager_case_id' IS DISTINCT FROM NEW.case_id::text THEN
    RAISE EXCEPTION 'decision call needs the live run of its own store, owner and Case'
      USING ERRCODE='42501';
  END IF;
  IF NEW.goal_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.case_id AND c.store_id=NEW.store_id
        AND c.goal_ref='manager-goal:'||NEW.goal_id::text) THEN
    RAISE EXCEPTION 'decision call goal differs from the goal of its Case' USING ERRCODE='42501';
  END IF;
  -- 같은 run, 같은 목표, 같은 매장의 동시 호출이 상한을 함께 넘지 않도록 직렬화한다.
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text||':decision-call:'||NEW.store_id::text||':'||NEW.business_date::text,0));
  SELECT count(*) INTO in_run FROM agent_manager_decision_calls
    WHERE tenant_id=NEW.tenant_id AND run_id=NEW.run_id;
  SELECT count(*) INTO goal_today FROM agent_manager_decision_calls
    WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id AND business_date=NEW.business_date;
  SELECT count(*) INTO store_today FROM agent_manager_decision_calls
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND business_date=NEW.business_date;
  IF NEW.ordinal<>in_run+1
    OR (NEW.goal_id IS NOT NULL AND goal_today>=20) OR store_today>=60 THEN
    RAISE EXCEPTION 'decision call exceeds its run, goal or store-day limit' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER decision_call_binding BEFORE INSERT ON agent_manager_decision_calls
  FOR EACH ROW EXECUTE FUNCTION app.require_decision_call();

-- 갱신은 요청 중인 행의 재시도(attempts 증가)와 결과 채우기뿐입니다. 요청 내용은 바뀌지 않습니다.
CREATE OR REPLACE FUNCTION app.restrict_decision_call_update()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'decision calls are append-only' USING ERRCODE='42501';
  END IF;
  IF OLD.status<>'requested'
    OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.call_id IS DISTINCT FROM OLD.call_id
    OR NEW.store_id IS DISTINCT FROM OLD.store_id OR NEW.run_id IS DISTINCT FROM OLD.run_id
    OR NEW.tool_call_ref IS DISTINCT FROM OLD.tool_call_ref OR NEW.ordinal IS DISTINCT FROM OLD.ordinal
    OR NEW.case_id IS DISTINCT FROM OLD.case_id OR NEW.goal_id IS DISTINCT FROM OLD.goal_id
    OR NEW.acting_for_actor_id IS DISTINCT FROM OLD.acting_for_actor_id
    OR NEW.use IS DISTINCT FROM OLD.use OR NEW.spec IS DISTINCT FROM OLD.spec
    OR NEW.request_digest IS DISTINCT FROM OLD.request_digest OR NEW.shown IS DISTINCT FROM OLD.shown
    OR NEW.business_date IS DISTINCT FROM OLD.business_date
    OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
    OR NEW.retention_policy_ref IS DISTINCT FROM OLD.retention_policy_ref
    OR NEW.attempts<OLD.attempts OR NEW.attempts>OLD.attempts+1
    OR (NEW.status='requested' AND NEW.attempts<>OLD.attempts+1) THEN
    RAISE EXCEPTION 'a decision call only gains its result or one more attempt' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER decision_call_update BEFORE UPDATE OR DELETE ON agent_manager_decision_calls
  FOR EACH ROW EXECUTE FUNCTION app.restrict_decision_call_update();

ALTER TABLE agent_manager_decision_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_decision_calls FORCE ROW LEVEL SECURITY;
CREATE POLICY decision_call_read ON agent_manager_decision_calls FOR SELECT TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY decision_call_insert ON agent_manager_decision_calls FOR INSERT TO app
  WITH CHECK(tenant_id=app.current_tenant_id() AND app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY decision_call_update ON agent_manager_decision_calls FOR UPDATE TO app
  USING(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND app.manager_repository_scope_allowed(tenant_id,store_id));
REVOKE ALL ON agent_manager_decision_calls FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT,UPDATE ON agent_manager_decision_calls TO app;
