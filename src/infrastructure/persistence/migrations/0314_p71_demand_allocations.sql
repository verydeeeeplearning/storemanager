-- PLAN71 R3 (RT-02): 수요와 공급 예정량의 할당 장부.
-- 하나의 수요(부족 재고, 결원)를 여러 행동이 중복으로 채우지 못하게 합니다. 점유한 합이 수요와 허용
-- 초과량의 합을 넘으면 데이터베이스가 새 할당을 거절합니다. 결과를 알 수 없는 공급 예정량도 수량을
-- 점유하고, 받은 양과 풀어 준 양은 따로 세며 줄어들지 않습니다. 같은 수요를 건드리는 쓰기는 수요
-- 단위 잠금으로 직렬화합니다.
-- 쓰는 쪽은 두 가지입니다. 점주의 위임으로 도는 운영 run과, 점주나 점장이 직접 누른 요청입니다.
-- 둘 다 현재 로그인한 담당자 이름으로 남고, 운영 run이면 그 run도 함께 남깁니다.

CREATE TABLE manager_demands (
  tenant_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  store_id uuid NOT NULL,
  kind text NOT NULL CHECK(kind IN ('staffing','inventory')),
  subject text NOT NULL CHECK(length(btrim(subject)) BETWEEN 1 AND 120),
  -- 수요를 연 업무의 안정된 참조(`vacancy:<id>` 등). 같은 참조는 같은 수요를 가리킨다.
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 200),
  needed_from timestamptz NOT NULL,
  needed_until timestamptz NOT NULL,
  quantity numeric NOT NULL CHECK(quantity>0 AND quantity<=1000000),
  allowed_surplus numeric NOT NULL DEFAULT 0 CHECK(allowed_surplus>=0 AND allowed_surplus<=1000000),
  opened_by_actor_id text NOT NULL CHECK(length(btrim(opened_by_actor_id)) BETWEEN 1 AND 200),
  -- 운영 run이 열었으면 그 run이고, 담당자가 직접 열었으면 비어 있다.
  opened_by_run_id uuid,
  created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,demand_id),
  UNIQUE(tenant_id,store_id,kind,source_ref),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,opened_by_run_id) REFERENCES graph_runs(tenant_id,run_id),
  CHECK(needed_until>=needed_from)
);

CREATE TABLE manager_demand_allocations (
  tenant_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  allocation_id uuid NOT NULL,
  store_id uuid NOT NULL,
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 200),
  quantity numeric NOT NULL CHECK(quantity>0 AND quantity<=1000000),
  available_at timestamptz NOT NULL,
  state text NOT NULL CHECK(state IN ('potential','confirmed')),
  received numeric NOT NULL DEFAULT 0 CHECK(received>=0),
  released numeric NOT NULL DEFAULT 0 CHECK(released>=0),
  created_by_actor_id text NOT NULL CHECK(length(btrim(created_by_actor_id)) BETWEEN 1 AND 200),
  created_by_run_id uuid,
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,allocation_id),
  UNIQUE(tenant_id,demand_id,source_ref),
  FOREIGN KEY(tenant_id,demand_id) REFERENCES manager_demands(tenant_id,demand_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,created_by_run_id) REFERENCES graph_runs(tenant_id,run_id),
  CHECK(received+released<=quantity)
);
CREATE INDEX manager_demand_allocations_demand ON manager_demand_allocations(tenant_id,demand_id);

CREATE OR REPLACE FUNCTION app.reject_demand_ledger_delete()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  RAISE EXCEPTION 'demand ledger records are never deleted' USING ERRCODE='42501';
END $$;
CREATE TRIGGER manager_demand_no_delete BEFORE DELETE ON manager_demands
  FOR EACH ROW EXECUTE FUNCTION app.reject_demand_ledger_delete();
CREATE TRIGGER manager_demand_allocation_no_delete BEFORE DELETE ON manager_demand_allocations
  FOR EACH ROW EXECUTE FUNCTION app.reject_demand_ledger_delete();
CREATE OR REPLACE FUNCTION app.reject_demand_update()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  RAISE EXCEPTION 'a demand never changes after it is opened' USING ERRCODE='42501';
END $$;
CREATE TRIGGER manager_demand_immutable BEFORE UPDATE ON manager_demands
  FOR EACH ROW EXECUTE FUNCTION app.reject_demand_update();

-- 수요는 현재 로그인한 담당자가 열고, 운영 run이 열면 그 run이 지금 유효해야 한다.
CREATE OR REPLACE FUNCTION app.require_manager_demand()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.opened_by_actor_id IS DISTINCT FROM app.current_actor_id()
    OR NEW.created_at>clock_timestamp() THEN
    RAISE EXCEPTION 'a demand requires its current owner session' USING ERRCODE='42501';
  END IF;
  IF NEW.opened_by_run_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM graph_runs r
      WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.opened_by_run_id AND r.capability='mgr01'
        AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
        AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
        AND r.runtime_identity->'authority_context'->>'acting_for_actor_id'=app.current_actor_id()) THEN
    RAISE EXCEPTION 'a demand is opened by the live run of the acting owner' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_demand_guard BEFORE INSERT ON manager_demands
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_demand();

-- 할당의 합계 규칙. 같은 수요의 쓰기는 수요 단위 잠금으로 직렬화한다.
CREATE OR REPLACE FUNCTION app.require_manager_demand_allocation()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE d manager_demands; occupied numeric;
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'a demand allocation requires its current owner session' USING ERRCODE='42501';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text||':demand:'||NEW.demand_id::text,0));
  SELECT * INTO d FROM manager_demands WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.demand_id;
  IF d.demand_id IS NULL OR d.store_id<>NEW.store_id THEN
    RAISE EXCEPTION 'an allocation belongs to a demand of its own store' USING ERRCODE='23503';
  END IF;
  IF TG_OP='INSERT' THEN
    IF NEW.created_at>clock_timestamp() OR NEW.updated_at>clock_timestamp() THEN
      RAISE EXCEPTION 'an allocation is not created in the future' USING ERRCODE='42501';
    END IF;
    IF NEW.created_by_actor_id IS DISTINCT FROM app.current_actor_id() THEN
      RAISE EXCEPTION 'an allocation is made by the signed-in owner session' USING ERRCODE='42501';
    END IF;
    IF NEW.created_by_run_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM graph_runs r
        WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.created_by_run_id AND r.capability='mgr01'
          AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
          AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
          AND r.runtime_identity->'authority_context'->>'acting_for_actor_id'=app.current_actor_id()) THEN
      RAISE EXCEPTION 'an allocation is made by the live run of the acting owner' USING ERRCODE='42501';
    END IF;
    IF NEW.state<>'potential' OR NEW.received<>0 OR NEW.released<>0 THEN
      RAISE EXCEPTION 'a new allocation starts potential and untouched' USING ERRCODE='23514';
    END IF;
    IF NEW.available_at>d.needed_until THEN
      RAISE EXCEPTION 'supply that arrives after the deadline does not fill the demand'
        USING ERRCODE='23514';
    END IF;
    SELECT COALESCE(sum(quantity-released),0) INTO occupied FROM manager_demand_allocations
      WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.demand_id;
    IF occupied+NEW.quantity>d.quantity+d.allowed_surplus THEN
      RAISE EXCEPTION 'allocations cannot occupy more than the demand and its surplus'
        USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  -- UPDATE: 확정, 도착, 해제만 있다. 줄어드는 값과 바뀌는 식별 정보는 없다.
  IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.demand_id IS DISTINCT FROM OLD.demand_id
    OR NEW.allocation_id IS DISTINCT FROM OLD.allocation_id OR NEW.store_id IS DISTINCT FROM OLD.store_id
    OR NEW.source_ref IS DISTINCT FROM OLD.source_ref OR NEW.quantity IS DISTINCT FROM OLD.quantity
    OR NEW.available_at IS DISTINCT FROM OLD.available_at
    OR NEW.created_by_run_id IS DISTINCT FROM OLD.created_by_run_id
    OR NEW.created_by_actor_id IS DISTINCT FROM OLD.created_by_actor_id
    OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
    RAISE EXCEPTION 'an allocation keeps its identity, quantity and supply time' USING ERRCODE='42501';
  END IF;
  IF NEW.received<OLD.received OR NEW.released<OLD.released
    OR (OLD.state='confirmed' AND NEW.state<>'confirmed')
    OR (OLD.received+OLD.released=OLD.quantity) THEN
    RAISE EXCEPTION 'an allocation only moves forward and a settled one does not change'
      USING ERRCODE='23514';
  END IF;
  NEW.updated_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER manager_demand_allocation_guard BEFORE INSERT OR UPDATE ON manager_demand_allocations
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_demand_allocation();

ALTER TABLE manager_demands ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_demands FORCE ROW LEVEL SECURITY;
ALTER TABLE manager_demand_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_demand_allocations FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_demand_rw ON manager_demands FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_conversation_member(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND app.manager_conversation_member(tenant_id,store_id));
CREATE POLICY manager_demand_allocation_rw ON manager_demand_allocations FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_conversation_member(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND app.manager_conversation_member(tenant_id,store_id));
REVOKE ALL ON manager_demands,manager_demand_allocations FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON manager_demands TO app;
GRANT SELECT,INSERT,UPDATE ON manager_demand_allocations TO app;
REVOKE ALL ON FUNCTION app.reject_demand_ledger_delete(),app.reject_demand_update(),
  app.require_manager_demand(),app.require_manager_demand_allocation() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.reject_demand_ledger_delete(),app.reject_demand_update(),
  app.require_manager_demand(),app.require_manager_demand_allocation() TO app;
COMMENT ON TABLE manager_demands IS
  'PLAN71 R3 a demand (shortage or vacancy) that supply plans are allocated against.';
COMMENT ON TABLE manager_demand_allocations IS
  'PLAN71 R3 planned supply attached to a demand. Occupies its quantity even when the result is unknown.';
