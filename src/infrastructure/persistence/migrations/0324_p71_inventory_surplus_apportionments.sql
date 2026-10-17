-- A released allocation is never reopened. Existing surplus may fulfill a new,
-- independently conserved allocation without recording a second stock movement.
CREATE TABLE inventory_supply_apportionments (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  allocation_id uuid NOT NULL,
  source_receipt_id uuid NOT NULL,
  quantity numeric NOT NULL CHECK(quantity>0 AND quantity<=1000000000000 AND scale(quantity)<=9),
  unit text NOT NULL,
  canonical_quantity numeric NOT NULL CHECK(canonical_quantity>0 AND canonical_quantity<=1000000 AND scale(canonical_quantity)<=21),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  content_hash text NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
  created_by text NOT NULL,
  created_by_run_id uuid,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(tenant_id,id),
  UNIQUE(tenant_id,allocation_id),
  UNIQUE(tenant_id,idempotency_key),
  FOREIGN KEY(tenant_id,demand_id) REFERENCES inventory_demand_specs(tenant_id,demand_id),
  FOREIGN KEY(tenant_id,allocation_id) REFERENCES manager_demand_allocations(tenant_id,allocation_id),
  FOREIGN KEY(tenant_id,source_receipt_id) REFERENCES inventory_supply_receipts(tenant_id,id),
  FOREIGN KEY(tenant_id,created_by_run_id) REFERENCES graph_runs(tenant_id,run_id)
);

CREATE OR REPLACE FUNCTION app.guard_inventory_supply_apportionment() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE r inventory_supply_receipts; a manager_demand_allocations; d manager_demands;
  used_quantity numeric; equivalent numeric;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text||':inventory-receipt:'||NEW.source_receipt_id::text,0));
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text||':demand:'||NEW.demand_id::text,0));
  SELECT * INTO r FROM inventory_supply_receipts WHERE tenant_id=NEW.tenant_id
    AND store_id=NEW.store_id AND id=NEW.source_receipt_id;
  SELECT * INTO d FROM manager_demands WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND demand_id=NEW.demand_id;
  SELECT * INTO a FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
    AND demand_id=NEW.demand_id AND allocation_id=NEW.allocation_id;
  equivalent:=app.inventory_supply_equivalent(NEW.tenant_id,NEW.store_id,NEW.demand_id,r.sku,NEW.quantity,NEW.unit);
  IF r.id IS NULL OR d.demand_id IS NULL OR a.allocation_id IS NULL
    OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.unit IS DISTINCT FROM r.unit OR equivalent IS NULL
    OR NEW.canonical_quantity IS DISTINCT FROM equivalent
    OR a.quantity<>NEW.canonical_quantity OR a.available_at<>r.arrived_at
    OR a.source_ref<>'inventory-stock:'||NEW.id::text
    OR a.created_by_actor_id IS DISTINCT FROM NEW.created_by
    OR a.created_by_run_id IS DISTINCT FROM NEW.created_by_run_id
    OR r.arrived_at>clock_timestamp() OR r.arrived_at>d.needed_until THEN
    RAISE EXCEPTION 'stock apportionment requires its actual receipt, current writer and new allocation' USING ERRCODE='23514';
  END IF;
  SELECT coalesce(sum(p.quantity),0) INTO used_quantity FROM inventory_supply_apportionments p
    WHERE p.tenant_id=NEW.tenant_id AND p.source_receipt_id=NEW.source_receipt_id;
  IF (used_quantity+NEW.quantity)*r.canonical_quantity>r.surplus_quantity*r.quantity THEN
    RAISE EXCEPTION 'the physical receipt surplus is already apportioned' USING ERRCODE='23514';
  END IF;
  IF NEW.created_by_run_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM graph_runs g
      WHERE g.tenant_id=NEW.tenant_id AND g.run_id=NEW.created_by_run_id AND g.capability='mgr01'
        AND g.status IN ('created','context_loading','planning','running','resuming','dispatching')
        AND g.lease_expires_at>clock_timestamp() AND g.stop_requested_at IS NULL
        AND g.runtime_identity->'authority_context'->>'acting_for_actor_id'=app.current_actor_id()) THEN
    RAISE EXCEPTION 'stock apportionment requires its live acting run' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_supply_apportionment_guard BEFORE INSERT ON inventory_supply_apportionments
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_supply_apportionment();
CREATE TRIGGER inventory_supply_apportionment_append_only BEFORE UPDATE OR DELETE ON inventory_supply_apportionments
  FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation();
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON inventory_supply_apportionments
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
ALTER TABLE inventory_supply_apportionments ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_supply_apportionments FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_supply_apportionment_read ON inventory_supply_apportionments FOR SELECT TO app
  USING(app.inventory_member_read(tenant_id,store_id));
CREATE POLICY inventory_supply_apportionment_write ON inventory_supply_apportionments FOR INSERT TO app
  WITH CHECK(app.manager_conversation_member(tenant_id,store_id));
GRANT SELECT,INSERT ON inventory_supply_apportionments TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON inventory_supply_apportionments FROM app;

CREATE OR REPLACE FUNCTION app.inventory_demand_unallocated_supply(t uuid,s uuid,d uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT coalesce(sum(
    greatest(0,app.inventory_source_remaining(t,s,b.allocation_id)-(a.quantity-a.received-a.released))
    +greatest(0,coalesce((SELECT sum(r.canonical_quantity) FROM inventory_supply_receipts r
      WHERE r.tenant_id=t AND r.allocation_id=b.allocation_id AND r.arrived_at<=need.needed_until),0)-a.received
      -coalesce((SELECT sum(app.inventory_supply_equivalent(t,s,r.demand_id,r.sku,p.quantity,r.unit))
        FROM inventory_supply_receipts r JOIN inventory_supply_apportionments p
          ON p.tenant_id=r.tenant_id AND p.source_receipt_id=r.id
        WHERE r.tenant_id=t AND r.allocation_id=b.allocation_id AND r.arrived_at<=need.needed_until),0))),0)
  FROM inventory_order_allocations b JOIN manager_demand_allocations a
    ON a.tenant_id=b.tenant_id AND a.allocation_id=b.allocation_id
  JOIN manager_demands need ON need.tenant_id=b.tenant_id AND need.demand_id=b.demand_id
  WHERE b.tenant_id=t AND b.store_id=s AND b.demand_id=d
$$;

CREATE OR REPLACE FUNCTION app.require_inventory_apportionment_evidence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE p inventory_supply_apportionments; a manager_demand_allocations; occupied numeric; capacity numeric;
BEGIN
  SELECT * INTO p FROM inventory_supply_apportionments WHERE tenant_id=NEW.tenant_id AND allocation_id=NEW.allocation_id;
  IF p.id IS NULL THEN RETURN NULL; END IF;
  SELECT * INTO a FROM manager_demand_allocations WHERE tenant_id=p.tenant_id AND allocation_id=p.allocation_id;
  IF a.received<>p.canonical_quantity OR a.quantity<>p.canonical_quantity OR a.released<>0 OR a.state<>'confirmed' THEN
    RAISE EXCEPTION 'apportioned stock requires its exact received allocation' USING ERRCODE='23514';
  END IF;
  SELECT quantity+allowed_surplus INTO capacity FROM manager_demands WHERE tenant_id=p.tenant_id AND demand_id=p.demand_id;
  SELECT coalesce(sum(quantity-released),0) INTO occupied FROM manager_demand_allocations WHERE tenant_id=p.tenant_id AND demand_id=p.demand_id;
  IF occupied+app.inventory_demand_unallocated_supply(p.tenant_id,p.store_id,p.demand_id)>capacity THEN
    RAISE EXCEPTION 'other potential supply still occupies this demand' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER inventory_apportionment_counter_evidence AFTER INSERT OR UPDATE ON manager_demand_allocations
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_apportionment_evidence();
CREATE CONSTRAINT TRIGGER inventory_apportionment_source_evidence AFTER INSERT ON inventory_supply_apportionments
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_apportionment_evidence();
REVOKE ALL ON FUNCTION app.guard_inventory_supply_apportionment(),app.require_inventory_apportionment_evidence() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_inventory_supply_apportionment(),app.require_inventory_apportionment_evidence() TO app;
