-- Physical arrival, its counted demand fulfillment and surplus share one transaction.
CREATE TABLE inventory_supply_receipts (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  allocation_id uuid NOT NULL,
  arrival_event_id uuid NOT NULL,
  sku text NOT NULL,
  unit text NOT NULL,
  quantity numeric NOT NULL CHECK(quantity>0 AND quantity<=1000000000000 AND scale(quantity)<=9),
  canonical_quantity numeric NOT NULL CHECK(canonical_quantity>0 AND canonical_quantity<=1000000000000000000000 AND scale(canonical_quantity)<=21),
  allocated_quantity numeric NOT NULL CHECK(allocated_quantity>=0 AND allocated_quantity<=canonical_quantity),
  surplus_quantity numeric NOT NULL CHECK(surplus_quantity>=0 AND allocated_quantity+surplus_quantity=canonical_quantity),
  released_quantity numeric NOT NULL DEFAULT 0 CHECK(released_quantity>=0 AND released_quantity<=1000000),
  arrived_at timestamptz NOT NULL,
  evidence_basis text NOT NULL DEFAULT 'manual' CHECK(evidence_basis='manual'),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(tenant_id,id),
  UNIQUE(tenant_id,arrival_event_id,sku),
  FOREIGN KEY(tenant_id,allocation_id) REFERENCES inventory_order_allocations(tenant_id,allocation_id),
  FOREIGN KEY(tenant_id,demand_id) REFERENCES inventory_demand_specs(tenant_id,demand_id),
  FOREIGN KEY(tenant_id,arrival_event_id) REFERENCES order_arrival_events(tenant_id,id)
);

CREATE OR REPLACE FUNCTION app.guard_inventory_supply_receipt() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE bound inventory_order_allocations; actual order_arrival_events; line jsonb;
  equivalent numeric; until_at timestamptz;
BEGIN
  IF NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'inventory receipt requires its current writer' USING ERRCODE='42501';
  END IF;
  SELECT * INTO bound FROM inventory_order_allocations b WHERE b.tenant_id=NEW.tenant_id
    AND b.store_id=NEW.store_id AND b.allocation_id=NEW.allocation_id AND b.demand_id=NEW.demand_id;
  SELECT * INTO actual FROM order_arrival_events e WHERE e.tenant_id=NEW.tenant_id
    AND e.store_id=NEW.store_id AND e.id=NEW.arrival_event_id;
  IF bound.allocation_id IS NULL OR actual.id IS NULL OR bound.proposal_id<>actual.proposal_id
    OR bound.proposal_version<>actual.proposal_version OR bound.sku<>NEW.sku OR bound.unit<>NEW.unit
    OR actual.arrived_at<>NEW.arrived_at OR actual.created_by<>NEW.created_by THEN
    RAISE EXCEPTION 'inventory receipt matches its actual order arrival' USING ERRCODE='23514';
  END IF;
  SELECT item INTO line FROM jsonb_array_elements(actual.received_lines) item WHERE item->>'sku'=NEW.sku;
  equivalent:=app.inventory_supply_equivalent(NEW.tenant_id,NEW.store_id,NEW.demand_id,NEW.sku,NEW.quantity,NEW.unit);
  SELECT needed_until INTO until_at FROM manager_demands d WHERE d.tenant_id=NEW.tenant_id AND d.demand_id=NEW.demand_id;
  IF line IS NULL OR line->>'unit' IS DISTINCT FROM NEW.unit
    OR (line->>'quantity')::numeric IS DISTINCT FROM NEW.quantity
    OR equivalent IS NULL OR equivalent IS DISTINCT FROM NEW.canonical_quantity
    OR (NEW.arrived_at>until_at AND NEW.allocated_quantity<>0)
    OR (NEW.arrived_at<=until_at AND NEW.released_quantity<>0) THEN
    RAISE EXCEPTION 'inventory receipt keeps its quantity, equivalence and required period' USING ERRCODE='23514';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM inventory_movements m WHERE m.tenant_id=NEW.tenant_id AND m.store_id=NEW.store_id
    AND m.source_ref='state:order_arrival_events:'||NEW.arrival_event_id::text AND m.evidence_basis='order_arrival'
    AND m.sku=NEW.sku AND m.unit=NEW.unit AND m.quantity=NEW.quantity AND m.occurred_at=NEW.arrived_at) THEN
    RAISE EXCEPTION 'inventory demand receipt needs its physical movement' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_supply_receipt_guard BEFORE INSERT ON inventory_supply_receipts
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_supply_receipt();
CREATE TRIGGER inventory_supply_receipt_append_only BEFORE UPDATE OR DELETE ON inventory_supply_receipts
  FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation();
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON inventory_supply_receipts
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();

CREATE OR REPLACE FUNCTION app.require_inventory_allocation_evidence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE counted numeric; released numeric; current_row manager_demand_allocations;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM inventory_order_allocations b WHERE b.tenant_id=NEW.tenant_id
      AND b.allocation_id=NEW.allocation_id) THEN RETURN NULL; END IF;
  SELECT * INTO current_row FROM manager_demand_allocations a WHERE a.tenant_id=NEW.tenant_id
    AND a.allocation_id=NEW.allocation_id;
  SELECT coalesce(sum(r.allocated_quantity),0),coalesce(sum(r.released_quantity),0)
    INTO counted,released FROM inventory_supply_receipts r WHERE r.tenant_id=NEW.tenant_id
      AND r.allocation_id=NEW.allocation_id;
  IF current_row.received<>counted OR current_row.released<>released THEN
    RAISE EXCEPTION 'inventory allocation settlement requires its source journal' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER inventory_allocation_source_evidence AFTER INSERT OR UPDATE ON manager_demand_allocations
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_allocation_evidence();
ALTER TABLE inventory_supply_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_supply_receipts FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_supply_receipt_read ON inventory_supply_receipts FOR SELECT TO app
  USING(app.inventory_member_read(tenant_id,store_id));
CREATE POLICY inventory_supply_receipt_write ON inventory_supply_receipts FOR INSERT TO app
  WITH CHECK(app.manager_conversation_member(tenant_id,store_id));
GRANT SELECT,INSERT ON inventory_supply_receipts TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON inventory_supply_receipts FROM app;
REVOKE ALL ON FUNCTION app.guard_inventory_supply_receipt(),app.require_inventory_allocation_evidence() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_inventory_supply_receipt(),app.require_inventory_allocation_evidence() TO app;
