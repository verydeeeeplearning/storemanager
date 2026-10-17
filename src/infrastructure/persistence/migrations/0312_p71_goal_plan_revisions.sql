-- PLAN71 R2 (RT-01): 목표의 계획 head, 수정 이력, 단계.
-- 계획은 목표 아래의 파생 업무 단계 묶음입니다. 수정은 읽은 head에 대한 CAS로 하나만 채택되고,
-- 새 단계(자식 Case, wake, 바인딩, run)와 취소한 단계의 Case 취소는 같은 트랜잭션에서 head와 함께
-- 확정됩니다. 취소한 단계는 generation이 올라가며 Case가 cancelled이므로 그 run은 더 이상 현재가
-- 아닙니다. 단계의 내용(업무 요약)은 파생 업무 증인에 있고, 여기에는 식별자와 digest만 둡니다.

CREATE TABLE manager_goal_plan_heads (
  tenant_id uuid NOT NULL,
  goal_id uuid NOT NULL,
  store_id uuid NOT NULL,
  head_revision integer NOT NULL DEFAULT 0 CHECK(head_revision BETWEEN 0 AND 100000),
  updated_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,goal_id),
  FOREIGN KEY(tenant_id,goal_id) REFERENCES manager_goals(tenant_id,goal_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id)
);

CREATE TABLE manager_goal_plan_revisions (
  tenant_id uuid NOT NULL,
  goal_id uuid NOT NULL,
  revision integer NOT NULL CHECK(revision>=1),
  parent_revision integer NOT NULL,
  store_id uuid NOT NULL,
  adoption_key text NOT NULL CHECK(length(btrim(adoption_key)) BETWEEN 1 AND 200),
  change_digest text NOT NULL CHECK(length(change_digest) BETWEEN 16 AND 200),
  adopted_run_id uuid NOT NULL,
  -- 한 번의 수정이 더하는 단계는 최대 3, 취소하는 단계는 최대 8이다. 같은 숫자가 domain에 있다.
  added smallint NOT NULL CHECK(added BETWEEN 0 AND 3),
  cancelled smallint NOT NULL CHECK(cancelled BETWEEN 0 AND 8),
  acting_for_actor_id uuid NOT NULL,
  created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,goal_id,revision),
  -- 같은 부모 revision에서 둘 이상의 수정이 채택될 수 없다. CAS의 마지막 방어선이다.
  UNIQUE(tenant_id,goal_id,parent_revision),
  UNIQUE(tenant_id,adoption_key),
  FOREIGN KEY(tenant_id,goal_id) REFERENCES manager_goals(tenant_id,goal_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,adopted_run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,acting_for_actor_id) REFERENCES users(tenant_id,id),
  CHECK(parent_revision=revision-1),
  CHECK(added+cancelled>=1)
);

CREATE TABLE manager_goal_plan_steps (
  tenant_id uuid NOT NULL,
  goal_id uuid NOT NULL,
  step_id uuid NOT NULL,
  task_id uuid NOT NULL,
  child_case_id uuid NOT NULL,
  store_id uuid NOT NULL,
  feature_id text NOT NULL CHECK(feature_id IN ('F03','F05','F06')),
  digest text NOT NULL CHECK(length(digest) BETWEEN 16 AND 200),
  generation integer NOT NULL CHECK(generation>=1),
  state text NOT NULL CHECK(state IN ('active','cancelled')),
  added_in_revision integer NOT NULL CHECK(added_in_revision>=1),
  cancelled_in_revision integer,
  PRIMARY KEY(tenant_id,step_id),
  UNIQUE(tenant_id,task_id),
  UNIQUE(tenant_id,child_case_id),
  FOREIGN KEY(tenant_id,goal_id) REFERENCES manager_goals(tenant_id,goal_id),
  FOREIGN KEY(tenant_id,task_id) REFERENCES agent_manager_derived_tasks(tenant_id,task_id),
  FOREIGN KEY(tenant_id,goal_id,added_in_revision)
    REFERENCES manager_goal_plan_revisions(tenant_id,goal_id,revision),
  CHECK((state='cancelled')=(cancelled_in_revision IS NOT NULL)),
  CHECK(cancelled_in_revision IS NULL OR cancelled_in_revision>added_in_revision)
);
-- 같은 의미(digest)의 활성 단계는 한 목표에 하나뿐이다.
CREATE UNIQUE INDEX goal_plan_active_digest ON manager_goal_plan_steps(tenant_id,goal_id,digest)
  WHERE state='active';
CREATE INDEX goal_plan_steps_goal ON manager_goal_plan_steps(tenant_id,goal_id,state);

CREATE OR REPLACE FUNCTION app.require_goal_plan_head()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.updated_at>clock_timestamp() THEN
    RAISE EXCEPTION 'goal plan head requires its current owner session' USING ERRCODE='42501';
  END IF;
  IF TG_OP='INSERT' THEN
    IF NEW.head_revision<>0 THEN
      RAISE EXCEPTION 'a goal plan starts at revision 0' USING ERRCODE='23514';
    END IF;
    IF NOT EXISTS(SELECT 1 FROM manager_goals g WHERE g.tenant_id=NEW.tenant_id
        AND g.goal_id=NEW.goal_id AND g.store_id=NEW.store_id
        AND g.accepted_by::text=app.current_actor_id() AND g.expires_at>clock_timestamp()) THEN
      RAISE EXCEPTION 'a plan belongs to an active goal its acceptor owns' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  -- UPDATE: head는 한 칸씩만 오르고, 그 revision 행이 이미 있어야 한다.
  IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.goal_id IS DISTINCT FROM OLD.goal_id
    OR NEW.store_id IS DISTINCT FROM OLD.store_id
    OR NEW.head_revision IS DISTINCT FROM OLD.head_revision+1
    OR NOT EXISTS(SELECT 1 FROM manager_goal_plan_revisions r WHERE r.tenant_id=NEW.tenant_id
      AND r.goal_id=NEW.goal_id AND r.revision=NEW.head_revision
      AND r.parent_revision=OLD.head_revision) THEN
    RAISE EXCEPTION 'the plan head moves one revision, to an adopted revision'
      USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER goal_plan_head_guard BEFORE INSERT OR UPDATE ON manager_goal_plan_heads
  FOR EACH ROW EXECUTE FUNCTION app.require_goal_plan_head();

CREATE OR REPLACE FUNCTION app.reject_goal_plan_delete()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  RAISE EXCEPTION 'goal plan records are never deleted' USING ERRCODE='42501';
END $$;
CREATE TRIGGER goal_plan_head_no_delete BEFORE DELETE ON manager_goal_plan_heads
  FOR EACH ROW EXECUTE FUNCTION app.reject_goal_plan_delete();
CREATE TRIGGER goal_plan_step_no_delete BEFORE DELETE ON manager_goal_plan_steps
  FOR EACH ROW EXECUTE FUNCTION app.reject_goal_plan_delete();
CREATE TRIGGER goal_plan_revision_immutable BEFORE UPDATE OR DELETE ON manager_goal_plan_revisions
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

-- 수정은 목표를 받아들인 점주를 위해 일하는 지금 유효한 운영 run에서, 현재 head 위에만 채택됩니다.
CREATE OR REPLACE FUNCTION app.require_goal_plan_revision()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE head manager_goal_plan_heads;
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.created_at>clock_timestamp() THEN
    RAISE EXCEPTION 'goal plan revision requires its current owner session' USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM manager_goals g WHERE g.tenant_id=NEW.tenant_id
      AND g.goal_id=NEW.goal_id AND g.store_id=NEW.store_id
      AND g.accepted_by=NEW.acting_for_actor_id AND g.expires_at>clock_timestamp()) THEN
    RAISE EXCEPTION 'a plan revision belongs to an active goal its acceptor owns'
      USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM graph_runs r
      JOIN agent_manager_wakeups w ON w.tenant_id=r.tenant_id AND w.run_id=r.run_id
      JOIN manager_cases c ON c.tenant_id=w.tenant_id AND c.case_id=w.subject_id
      WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.adopted_run_id AND r.capability='mgr01'
        AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
        AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
        AND r.runtime_identity->'authority_context'->>'manager_stage'='agent'
        AND r.runtime_identity->'authority_context'->>'manager_case_id'=w.subject_id::text
        AND r.runtime_identity->'authority_context'->>'acting_for_actor_id'
          =NEW.acting_for_actor_id::text
        AND w.store_id=NEW.store_id
        AND w.kind IN ('scheduled','source_receipt','responsibility_round','morning_check')
        AND w.expires_at>clock_timestamp()
        AND c.store_id=NEW.store_id AND c.owner_kind='agent'
        AND c.goal_ref='manager-goal:'||NEW.goal_id::text
        AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring')) THEN
    RAISE EXCEPTION 'a plan revision needs the live operational run of a Case of this goal'
      USING ERRCODE='42501';
  END IF;
  SELECT * INTO head FROM manager_goal_plan_heads
    WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id FOR UPDATE;
  IF head.goal_id IS NULL OR head.head_revision<>NEW.parent_revision THEN
    RAISE EXCEPTION 'a plan revision must follow the current head' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER goal_plan_revision_guard BEFORE INSERT ON manager_goal_plan_revisions
  FOR EACH ROW EXECUTE FUNCTION app.require_goal_plan_revision();

-- 단계는 방금 채택하는 revision이 연 파생 업무만 더하고, 바뀌는 것은 취소뿐입니다.
CREATE OR REPLACE FUNCTION app.require_goal_plan_step()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE rev manager_goal_plan_revisions; latest integer;
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'goal plan step requires its current owner session' USING ERRCODE='42501';
  END IF;
  SELECT max(revision) INTO latest FROM manager_goal_plan_revisions
    WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id;
  IF TG_OP='INSERT' THEN
    SELECT * INTO rev FROM manager_goal_plan_revisions WHERE tenant_id=NEW.tenant_id
      AND goal_id=NEW.goal_id AND revision=NEW.added_in_revision;
    IF rev.goal_id IS NULL OR NEW.added_in_revision IS DISTINCT FROM latest
      OR NEW.state<>'active' OR NEW.generation<>1 OR NEW.cancelled_in_revision IS NOT NULL
      OR NOT EXISTS(SELECT 1 FROM agent_manager_derived_tasks t
        WHERE t.tenant_id=NEW.tenant_id AND t.task_id=NEW.task_id
          AND t.child_case_id=NEW.child_case_id AND t.store_id=NEW.store_id
          AND t.feature_id=NEW.feature_id AND t.parent_run_id=rev.adopted_run_id) THEN
      RAISE EXCEPTION 'a plan step is a derived task opened by its adopting revision'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state<>'active' OR NEW.state<>'cancelled' OR NEW.generation IS DISTINCT FROM OLD.generation+1
    OR NEW.cancelled_in_revision IS DISTINCT FROM latest
    OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.goal_id IS DISTINCT FROM OLD.goal_id
    OR NEW.step_id IS DISTINCT FROM OLD.step_id OR NEW.task_id IS DISTINCT FROM OLD.task_id
    OR NEW.child_case_id IS DISTINCT FROM OLD.child_case_id
    OR NEW.store_id IS DISTINCT FROM OLD.store_id OR NEW.feature_id IS DISTINCT FROM OLD.feature_id
    OR NEW.digest IS DISTINCT FROM OLD.digest
    OR NEW.added_in_revision IS DISTINCT FROM OLD.added_in_revision
    OR NOT EXISTS(SELECT 1 FROM manager_cases c WHERE c.tenant_id=NEW.tenant_id
      AND c.case_id=NEW.child_case_id AND c.lifecycle='cancelled') THEN
    RAISE EXCEPTION 'a plan step only changes by being cancelled with its Case'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER goal_plan_step_guard BEFORE INSERT OR UPDATE ON manager_goal_plan_steps
  FOR EACH ROW EXECUTE FUNCTION app.require_goal_plan_step();

-- 커밋 시점에 revision, 단계, head, 취소한 Case가 한 계획으로 일치해야 한다.
CREATE OR REPLACE FUNCTION app.require_goal_plan_bundle()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE head manager_goal_plan_heads; added_n integer; cancelled_n integer; active_n integer;
BEGIN
  SELECT * INTO head FROM manager_goal_plan_heads
    WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id;
  SELECT count(*) INTO added_n FROM manager_goal_plan_steps
    WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id AND added_in_revision=NEW.revision;
  SELECT count(*) INTO cancelled_n FROM manager_goal_plan_steps
    WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id AND cancelled_in_revision=NEW.revision;
  SELECT count(*) INTO active_n FROM manager_goal_plan_steps
    WHERE tenant_id=NEW.tenant_id AND goal_id=NEW.goal_id AND state='active';
  IF head.goal_id IS NULL OR head.head_revision<NEW.revision
    OR added_n<>NEW.added OR cancelled_n<>NEW.cancelled OR active_n>8
    OR EXISTS(SELECT 1 FROM manager_goal_plan_steps s
      JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.child_case_id
      WHERE s.tenant_id=NEW.tenant_id AND s.goal_id=NEW.goal_id
        AND s.cancelled_in_revision=NEW.revision AND c.lifecycle<>'cancelled') THEN
    RAISE EXCEPTION 'a plan revision commits with its head, its steps and their Cases'
      USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER goal_plan_bundle AFTER INSERT ON manager_goal_plan_revisions
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_goal_plan_bundle();

ALTER TABLE manager_goal_plan_heads ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_plan_heads FORCE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_plan_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_plan_revisions FORCE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_plan_steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_goal_plan_steps FORCE ROW LEVEL SECURITY;
CREATE POLICY goal_plan_head_rw ON manager_goal_plan_heads FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_conversation_member(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND app.manager_conversation_member(tenant_id,store_id));
CREATE POLICY goal_plan_revision_rw ON manager_goal_plan_revisions FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_conversation_member(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND app.manager_conversation_member(tenant_id,store_id));
CREATE POLICY goal_plan_step_rw ON manager_goal_plan_steps FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_conversation_member(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND app.manager_conversation_member(tenant_id,store_id));
REVOKE ALL ON manager_goal_plan_heads,manager_goal_plan_revisions,manager_goal_plan_steps
  FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT,UPDATE ON manager_goal_plan_heads,manager_goal_plan_steps TO app;
GRANT SELECT,INSERT ON manager_goal_plan_revisions TO app;
REVOKE ALL ON FUNCTION app.require_goal_plan_head(),app.require_goal_plan_revision(),
  app.require_goal_plan_step(),app.require_goal_plan_bundle(),app.reject_goal_plan_delete()
  FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_goal_plan_head(),app.require_goal_plan_revision(),
  app.require_goal_plan_step(),app.require_goal_plan_bundle(),app.reject_goal_plan_delete() TO app;
COMMENT ON TABLE manager_goal_plan_heads IS
  'PLAN71 R2 current plan revision of an accepted goal. Moves one revision at a time by CAS.';
COMMENT ON TABLE manager_goal_plan_revisions IS
  'PLAN71 R2 immutable adopted plan revisions. One adoption per parent revision.';
COMMENT ON TABLE manager_goal_plan_steps IS
  'PLAN71 R2 plan steps (derived tasks) with generation. A cancelled step has a higher generation and a cancelled Case.';
