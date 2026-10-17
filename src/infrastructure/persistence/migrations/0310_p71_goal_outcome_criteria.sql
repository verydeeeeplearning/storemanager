-- PLAN71 R2 (DEC-R03): 목표의 성공 기준 판, 실제 관측, 판정.
-- 세 표 모두 쓴 뒤 바뀌지 않습니다. 에이전트가 실패 뒤에 기준을 완화하거나 관측 없이 달성을 적을 수
-- 없도록, 응용 계층의 판단과 별개로 데이터베이스가 다시 확인합니다.

-- 성공을 정하는 지표(주 지표와 방어 지표)에서 측정 방법 서술과 이름만 뺀 핵심. 에이전트의 개정은 이
-- 핵심을 바꿀 수 없습니다.
CREATE OR REPLACE FUNCTION app.goal_deciding_core(p_metrics jsonb)
RETURNS jsonb LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT COALESCE(jsonb_agg(m - 'label' - 'definition' ORDER BY m->>'key'),'[]'::jsonb)
  FROM jsonb_array_elements(p_metrics) m WHERE m->>'role' IN ('primary','guard')
$$;

CREATE OR REPLACE FUNCTION app.goal_metrics_valid(p_metrics jsonb)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog AS $$
DECLARE m jsonb; primaries integer := 0; keys text[] := '{}';
BEGIN
  IF jsonb_typeof(p_metrics)<>'array' OR jsonb_array_length(p_metrics) NOT BETWEEN 1 AND 8 THEN
    RETURN false;
  END IF;
  FOR m IN SELECT * FROM jsonb_array_elements(p_metrics) LOOP
    IF jsonb_typeof(m)<>'object'
      OR NOT (m ?& ARRAY['key','label','role','origin','direction','reference','definition'])
      OR (m->>'key') !~ '^[a-z][a-z0-9_]{0,63}$'
      OR (m->>'key')=ANY(keys)
      OR (m->>'role') NOT IN ('primary','guard','auxiliary')
      OR (m->>'direction') NOT IN
        ('decrease_from_baseline','not_increase_from_baseline','at_least','at_most')
      OR (m->>'role'='auxiliary')<>(m->>'origin'='agent_defined')
      OR (m->>'origin') NOT IN ('owner_stated','agent_defined')
      OR (m->>'reference') !~ '^-?[0-9]+(\.[0-9]+)?$'
      OR length(btrim(m->>'label')) NOT BETWEEN 1 AND 80
      OR length(btrim(m->>'definition')) NOT BETWEEN 1 AND 200 THEN
      RETURN false;
    END IF;
    keys := keys || (m->>'key');
    IF m->>'role'='primary' THEN primaries := primaries+1; END IF;
  END LOOP;
  RETURN primaries>=1;
END $$;

CREATE OR REPLACE FUNCTION app.goal_metric_satisfied(p_direction text, p_reference numeric, p_value numeric)
RETURNS boolean LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
  SELECT CASE p_direction
    WHEN 'decrease_from_baseline' THEN p_value < p_reference
    WHEN 'not_increase_from_baseline' THEN p_value <= p_reference
    WHEN 'at_least' THEN p_value >= p_reference
    WHEN 'at_most' THEN p_value <= p_reference
    ELSE false END
$$;

CREATE TABLE manager_goal_criteria_versions (
  tenant_id uuid NOT NULL,
  goal_id uuid NOT NULL,
  version integer NOT NULL CHECK(version>=1),
  store_id uuid NOT NULL,
  statement text NOT NULL CHECK(length(btrim(statement)) BETWEEN 1 AND 300),
  metrics jsonb NOT NULL CHECK(app.goal_metrics_valid(metrics)),
  window_start date NOT NULL,
  window_end date NOT NULL,
  effective_from timestamptz NOT NULL,
  supersedes_version integer,
  revision_kind text CHECK(revision_kind IN
    ('owner_goal_correction','measurement_definition','auxiliary_goal')),
  proposer text NOT NULL CHECK(proposer IN ('owner','agent')),
  acting_for_actor_id uuid NOT NULL,
  tool_call_ref text NOT NULL CHECK(length(btrim(tool_call_ref)) BETWEEN 1 AND 200),
  reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 200),
  recorded_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,goal_id,version),
  UNIQUE(tenant_id,goal_id,tool_call_ref),
  FOREIGN KEY(tenant_id,goal_id) REFERENCES manager_goals(tenant_id,goal_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,acting_for_actor_id) REFERENCES users(tenant_id,id),
  CHECK(window_end>=window_start AND window_end-window_start<366),
  CHECK((version=1 AND supersedes_version IS NULL AND revision_kind IS NULL)
    OR (version>1 AND supersedes_version=version-1 AND revision_kind IS NOT NULL)),
  -- 첫 판과 점주의 정정은 점주 본인의 말이 근거다. 에이전트는 두 가지 개정 종류만 쓴다.
  CHECK(proposer='owner' OR revision_kind IN ('measurement_definition','auxiliary_goal'))
);
CREATE INDEX goal_criteria_latest ON manager_goal_criteria_versions(tenant_id,goal_id,version DESC);

CREATE OR REPLACE FUNCTION app.require_goal_criteria_version()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE goal manager_goals; prev manager_goal_criteria_versions;
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.recorded_at>clock_timestamp()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'goal criteria require the current acceptor session' USING ERRCODE='42501';
  END IF;
  -- 같은 목표의 판 번호가 동시에 같은 값을 받지 않도록 직렬화한다.
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text||':goal-criteria:'||NEW.goal_id::text,0));
  SELECT * INTO goal FROM manager_goals WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id;
  IF goal.goal_id IS NULL OR goal.store_id<>NEW.store_id
    OR goal.accepted_by<>NEW.acting_for_actor_id OR goal.expires_at<=clock_timestamp() THEN
    RAISE EXCEPTION 'goal criteria belong to the acceptor of an active goal' USING ERRCODE='42501';
  END IF;
  SELECT * INTO prev FROM manager_goal_criteria_versions
    WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id ORDER BY version DESC LIMIT 1;
  IF NEW.version IS DISTINCT FROM COALESCE(prev.version,0)+1 THEN
    RAISE EXCEPTION 'goal criteria version must follow the current version' USING ERRCODE='23514';
  END IF;
  IF prev.goal_id IS NOT NULL AND NEW.proposer='agent' AND (
      prev.statement IS DISTINCT FROM NEW.statement
      OR prev.window_start IS DISTINCT FROM NEW.window_start
      OR prev.window_end IS DISTINCT FROM NEW.window_end
      OR app.goal_deciding_core(prev.metrics) IS DISTINCT FROM app.goal_deciding_core(NEW.metrics)) THEN
    RAISE EXCEPTION 'an agent cannot change what the owner asked for' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER goal_criteria_binding BEFORE INSERT ON manager_goal_criteria_versions
  FOR EACH ROW EXECUTE FUNCTION app.require_goal_criteria_version();
CREATE TRIGGER goal_criteria_immutable BEFORE UPDATE OR DELETE ON manager_goal_criteria_versions
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

CREATE TABLE manager_goal_outcome_observations (
  tenant_id uuid NOT NULL,
  observation_id uuid NOT NULL,
  goal_id uuid NOT NULL,
  store_id uuid NOT NULL,
  metric_key text NOT NULL CHECK(metric_key ~ '^[a-z][a-z0-9_]{0,63}$'),
  value numeric NOT NULL,
  observed_on date NOT NULL,
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 512),
  recorded_by text NOT NULL CHECK(length(btrim(recorded_by)) BETWEEN 1 AND 200),
  recorded_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,observation_id),
  -- 같은 출처의 같은 기간 값은 한 번만 쓴다. 정정은 다른 출처 표시로 새 관측을 쌓는다.
  UNIQUE(tenant_id,goal_id,metric_key,observed_on,source_ref),
  FOREIGN KEY(tenant_id,goal_id) REFERENCES manager_goals(tenant_id,goal_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id)
);
CREATE INDEX goal_observation_metric ON manager_goal_outcome_observations(
  tenant_id,goal_id,metric_key,observed_on,recorded_at DESC);

CREATE OR REPLACE FUNCTION app.require_goal_outcome_observation()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.recorded_at>clock_timestamp()
    OR NOT app.manager_repository_scope_allowed(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'goal observation requires its store scope' USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM manager_goals g
      JOIN manager_goal_criteria_versions c ON c.tenant_id=g.tenant_id AND c.goal_id=g.goal_id
      WHERE g.tenant_id=NEW.tenant_id AND g.goal_id=NEW.goal_id AND g.store_id=NEW.store_id
        AND g.expires_at>clock_timestamp()
        AND EXISTS(SELECT 1 FROM jsonb_array_elements(c.metrics) m WHERE m->>'key'=NEW.metric_key)) THEN
    RAISE EXCEPTION 'observation names a metric of this goal' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER goal_observation_binding BEFORE INSERT ON manager_goal_outcome_observations
  FOR EACH ROW EXECUTE FUNCTION app.require_goal_outcome_observation();
CREATE TRIGGER goal_observation_immutable BEFORE UPDATE OR DELETE ON manager_goal_outcome_observations
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

CREATE TABLE manager_goal_outcome_evaluations (
  tenant_id uuid NOT NULL,
  evaluation_id uuid NOT NULL,
  goal_id uuid NOT NULL,
  store_id uuid NOT NULL,
  criteria_version integer NOT NULL,
  verdict text NOT NULL CHECK(verdict IN
    ('achieved','not_achieved','not_observed','needs_owner_confirmation')),
  unobserved text[] NOT NULL DEFAULT '{}',
  failed text[] NOT NULL DEFAULT '{}',
  used_observation_ids uuid[] NOT NULL DEFAULT '{}',
  owner_confirmed_measurement boolean NOT NULL DEFAULT false,
  evaluated_by text NOT NULL CHECK(length(btrim(evaluated_by)) BETWEEN 1 AND 200),
  evaluated_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,evaluation_id),
  FOREIGN KEY(tenant_id,goal_id,criteria_version)
    REFERENCES manager_goal_criteria_versions(tenant_id,goal_id,version),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  CHECK((verdict='not_observed')=(cardinality(unobserved)>0)),
  CHECK((verdict='not_achieved')=(cardinality(failed)>0))
);
CREATE INDEX goal_evaluation_latest ON manager_goal_outcome_evaluations(
  tenant_id,goal_id,evaluated_at DESC);

-- 달성은 모든 성공 지표에 실제 관측이 있고, 가장 나중에 기록한 관측이 기준을 채울 때만 적을 수 있다.
CREATE OR REPLACE FUNCTION app.require_goal_outcome_evaluation()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE crit manager_goal_criteria_versions; m jsonb; obs manager_goal_outcome_observations;
  last_failure timestamptz;
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.evaluated_at>clock_timestamp()
    OR NOT app.manager_repository_scope_allowed(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'goal evaluation requires its store scope' USING ERRCODE='42501';
  END IF;
  SELECT * INTO crit FROM manager_goal_criteria_versions
    WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id AND version=NEW.criteria_version;
  IF crit.goal_id IS NULL OR crit.store_id<>NEW.store_id
    OR crit.version<>(SELECT max(version) FROM manager_goal_criteria_versions
      WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id) THEN
    RAISE EXCEPTION 'goal evaluation names the current criteria version' USING ERRCODE='23503';
  END IF;
  IF NEW.owner_confirmed_measurement
    AND app.current_actor_role() NOT IN ('owner','hq_admin') THEN
    RAISE EXCEPTION 'only an owner confirms a changed measurement' USING ERRCODE='42501';
  END IF;
  IF NEW.verdict='achieved' THEN
    FOR m IN SELECT * FROM jsonb_array_elements(crit.metrics) LOOP
      CONTINUE WHEN m->>'role'='auxiliary';
      SELECT o.* INTO obs FROM manager_goal_outcome_observations o
        WHERE o.tenant_id=NEW.tenant_id AND o.goal_id=NEW.goal_id AND o.metric_key=m->>'key'
          AND o.observed_on BETWEEN crit.window_start AND crit.window_end
        ORDER BY o.recorded_at DESC,o.observation_id DESC LIMIT 1;
      IF NOT FOUND OR NOT (obs.observation_id=ANY(NEW.used_observation_ids))
        OR NOT app.goal_metric_satisfied(m->>'direction',(m->>'reference')::numeric,obs.value) THEN
        RAISE EXCEPTION 'achieved needs the latest real observation of every deciding metric to satisfy it'
          USING ERRCODE='23514';
      END IF;
    END LOOP;
    SELECT max(evaluated_at) INTO last_failure FROM manager_goal_outcome_evaluations
      WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id AND verdict='not_achieved';
    IF last_failure IS NOT NULL AND NOT NEW.owner_confirmed_measurement AND EXISTS(
        SELECT 1 FROM manager_goal_criteria_versions c
        WHERE c.tenant_id=NEW.tenant_id AND c.goal_id=NEW.goal_id
          AND c.revision_kind='measurement_definition' AND c.recorded_at>last_failure) THEN
      RAISE EXCEPTION 'a measurement changed after a failure needs the owner confirmation'
        USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER goal_evaluation_binding BEFORE INSERT ON manager_goal_outcome_evaluations
  FOR EACH ROW EXECUTE FUNCTION app.require_goal_outcome_evaluation();
CREATE TRIGGER goal_evaluation_immutable BEFORE UPDATE OR DELETE ON manager_goal_outcome_evaluations
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

ALTER TABLE manager_goal_criteria_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_criteria_versions FORCE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_outcome_observations ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_outcome_observations FORCE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_outcome_evaluations ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_outcome_evaluations FORCE ROW LEVEL SECURITY;
-- 기준의 문장과 지표 이름은 점주의 말이므로 사람은 그 목표를 받아들인 본인의 세션만 읽는다. 관측과
-- 판정을 기록하는 서비스 주체는 판정에 쓰려고 읽는다.
CREATE POLICY goal_criteria_read ON manager_goal_criteria_versions FOR SELECT TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_repository_scope_allowed(tenant_id,store_id)
    AND (acting_for_actor_id::text=app.current_actor_id()
      OR current_setting('app.manager_principal_kind',true)='service'));
CREATE POLICY goal_criteria_write ON manager_goal_criteria_versions FOR INSERT TO app
  WITH CHECK(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY goal_observation_read ON manager_goal_outcome_observations FOR SELECT TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY goal_observation_write ON manager_goal_outcome_observations FOR INSERT TO app
  WITH CHECK(tenant_id=app.current_tenant_id() AND app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY goal_evaluation_read ON manager_goal_outcome_evaluations FOR SELECT TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY goal_evaluation_write ON manager_goal_outcome_evaluations FOR INSERT TO app
  WITH CHECK(tenant_id=app.current_tenant_id() AND app.manager_repository_scope_allowed(tenant_id,store_id));
REVOKE ALL ON manager_goal_criteria_versions,manager_goal_outcome_observations,
  manager_goal_outcome_evaluations FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON manager_goal_criteria_versions,manager_goal_outcome_observations,
  manager_goal_outcome_evaluations TO app;
REVOKE ALL ON FUNCTION app.goal_deciding_core(jsonb),app.goal_metrics_valid(jsonb),
  app.goal_metric_satisfied(text,numeric,numeric),app.require_goal_criteria_version(),
  app.require_goal_outcome_observation(),app.require_goal_outcome_evaluation()
  FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.goal_deciding_core(jsonb),app.goal_metrics_valid(jsonb),
  app.goal_metric_satisfied(text,numeric,numeric),app.require_goal_criteria_version(),
  app.require_goal_outcome_observation(),app.require_goal_outcome_evaluation() TO app;
COMMENT ON TABLE manager_goal_criteria_versions IS
  'PLAN71 R2 immutable versions of the success criteria of an accepted goal: what the owner asked for, never relaxed by an agent.';
COMMENT ON TABLE manager_goal_outcome_observations IS
  'PLAN71 R2 real measured values of goal metrics, each with its source. A late correction is a new observation.';
COMMENT ON TABLE manager_goal_outcome_evaluations IS
  'PLAN71 R2 verdicts of a goal. achieved is written only when the latest real observation of every deciding metric satisfies it.';
