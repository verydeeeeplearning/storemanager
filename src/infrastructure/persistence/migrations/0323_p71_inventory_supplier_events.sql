-- Manual supplier facts are distinct from verified provider receipts. Late facts
-- remain evidence even after an allocation was released; they never resurrect it.
CREATE TABLE inventory_order_reconciliations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  allocation_id uuid NOT NULL,
  attestation_id uuid NOT NULL,
  quantity numeric NOT NULL CHECK(quantity>=0 AND quantity<=1000000000000 AND scale(quantity)<=9),
  unit text NOT NULL,
  canonical_quantity numeric NOT NULL CHECK(canonical_quantity>=0 AND canonical_quantity<=1000000000000000000000 AND scale(canonical_quantity)<=21),
  released_quantity numeric NOT NULL CHECK(released_quantity>=0 AND released_quantity<=1000000),
  ordered_at timestamptz NOT NULL,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(tenant_id,allocation_id),
  FOREIGN KEY(tenant_id,allocation_id) REFERENCES inventory_order_allocations(tenant_id,allocation_id),
  FOREIGN KEY(tenant_id,attestation_id) REFERENCES manual_order_attestations(tenant_id,id)
);
CREATE OR REPLACE FUNCTION app.guard_inventory_order_reconciliation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE b inventory_order_allocations; a manager_demand_allocations; att manual_order_attestations;
  line jsonb; expected numeric; prior_pending numeric;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text||':demand:'||NEW.demand_id::text,0));
  SELECT * INTO b FROM inventory_order_allocations WHERE tenant_id=NEW.tenant_id
    AND store_id=NEW.store_id AND demand_id=NEW.demand_id AND allocation_id=NEW.allocation_id;
  SELECT * INTO a FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id AND allocation_id=NEW.allocation_id;
  SELECT * INTO att FROM manual_order_attestations WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
    AND id=NEW.attestation_id AND proposal_id=b.proposal_id AND proposal_version=b.proposal_version;
  SELECT item INTO line FROM jsonb_array_elements(att.edited_lines) item WHERE item->>'sku'=b.sku;
  expected:=app.inventory_supply_equivalent(NEW.tenant_id,NEW.store_id,NEW.demand_id,b.sku,
    coalesce((line->>'quantity')::numeric,b.ordered_quantity),coalesce(line->>'unit',b.unit));
  prior_pending:=a.quantity-a.received-a.released+NEW.released_quantity;
  IF b.allocation_id IS NULL OR att.id IS NULL OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.quantity IS DISTINCT FROM coalesce((line->>'quantity')::numeric,b.ordered_quantity)
    OR NEW.unit IS DISTINCT FROM coalesce(line->>'unit',b.unit)
    OR NEW.canonical_quantity IS DISTINCT FROM expected OR NEW.ordered_at IS DISTINCT FROM att.ordered_at
    OR NEW.released_quantity<>greatest(0,prior_pending-greatest(0,expected-a.received)) THEN
    RAISE EXCEPTION 'actual order reconciliation needs its exact order and conserved release' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_order_reconciliation_guard BEFORE INSERT ON inventory_order_reconciliations
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_order_reconciliation();
CREATE TRIGGER inventory_order_reconciliation_append_only BEFORE UPDATE OR DELETE ON inventory_order_reconciliations
  FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation();
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON inventory_order_reconciliations
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
ALTER TABLE inventory_order_reconciliations ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_order_reconciliations FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_order_reconciliation_read ON inventory_order_reconciliations FOR SELECT TO app
  USING(app.inventory_member_read(tenant_id,store_id));
CREATE POLICY inventory_order_reconciliation_write ON inventory_order_reconciliations FOR INSERT TO app
  WITH CHECK(app.manager_conversation_member(tenant_id,store_id));
GRANT SELECT,INSERT ON inventory_order_reconciliations TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON inventory_order_reconciliations FROM app;
REVOKE ALL ON FUNCTION app.guard_inventory_order_reconciliation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_inventory_order_reconciliation() TO app;

CREATE TABLE inventory_supplier_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  allocation_id uuid NOT NULL,
  kind text NOT NULL CHECK(kind IN ('accepted','cancelled','declined','not_placed')),
  attestation_id uuid,
  requested_quantity numeric CHECK(requested_quantity>0 AND requested_quantity<=1000000 AND scale(requested_quantity)<=21),
  requested_unit text,
  accepted_quantity numeric CHECK(accepted_quantity>0 AND accepted_quantity<=1000000000000000000000),
  cancelled_quantity numeric NOT NULL DEFAULT 0 CHECK(cancelled_quantity>=0 AND cancelled_quantity<=1000000000000000000000),
  released_quantity numeric NOT NULL DEFAULT 0 CHECK(released_quantity>=0 AND released_quantity<=cancelled_quantity),
  unallocated_accepted_quantity numeric NOT NULL DEFAULT 0 CHECK(unallocated_accepted_quantity>=0),
  occurred_at timestamptz NOT NULL,
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 500),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  content_hash text NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
  evidence_basis text NOT NULL DEFAULT 'manual' CHECK(evidence_basis='manual'),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(tenant_id,id),
  UNIQUE(tenant_id,idempotency_key),
  UNIQUE(tenant_id,allocation_id,kind,source_ref),
  FOREIGN KEY(tenant_id,allocation_id) REFERENCES inventory_order_allocations(tenant_id,allocation_id),
  FOREIGN KEY(tenant_id,attestation_id) REFERENCES manual_order_attestations(tenant_id,id),
  CHECK((requested_quantity IS NULL)=(requested_unit IS NULL)),
  CHECK((kind='accepted')=(accepted_quantity IS NOT NULL)),
  CHECK(kind<>'accepted' OR (requested_quantity IS NULL AND cancelled_quantity=0 AND released_quantity=0)),
  CHECK(kind='accepted' OR unallocated_accepted_quantity=0)
);

CREATE OR REPLACE FUNCTION app.inventory_source_remaining(t uuid,s uuid,a_id uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT greatest(0,coalesce(ack.accepted_quantity,actual.canonical_quantity,b.canonical_quantity)
    -coalesce((SELECT sum(r.canonical_quantity) FROM inventory_supply_receipts r
      WHERE r.tenant_id=t AND r.store_id=s AND r.allocation_id=a_id),0)
    -coalesce((SELECT sum(e.cancelled_quantity) FROM inventory_supplier_events e
      WHERE e.tenant_id=t AND e.store_id=s AND e.allocation_id=a_id AND e.kind<>'accepted'
      AND ((ack.occurred_at IS NULL AND (actual.ordered_at IS NULL OR e.occurred_at>=actual.ordered_at))
        OR (e.occurred_at,e.created_at,e.id)>=(ack.occurred_at,ack.created_at,ack.id))),0))
  FROM inventory_order_allocations b LEFT JOIN inventory_order_reconciliations actual
    ON actual.tenant_id=b.tenant_id AND actual.allocation_id=b.allocation_id
  LEFT JOIN LATERAL (
    SELECT accepted_quantity,occurred_at,created_at,id FROM inventory_supplier_events e
    WHERE e.tenant_id=t AND e.allocation_id=a_id AND e.kind='accepted'
    ORDER BY e.occurred_at DESC,e.created_at DESC,e.id DESC LIMIT 1
  ) ack ON true WHERE b.tenant_id=t AND b.store_id=s AND b.allocation_id=a_id
$$;
CREATE OR REPLACE FUNCTION app.inventory_demand_unallocated_supply(t uuid,s uuid,d uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT coalesce(sum(
    greatest(0,app.inventory_source_remaining(t,s,b.allocation_id)-(a.quantity-a.received-a.released))
    +greatest(0,coalesce((SELECT sum(r.canonical_quantity) FROM inventory_supply_receipts r
      WHERE r.tenant_id=t AND r.allocation_id=b.allocation_id AND r.arrived_at<=need.needed_until),0)-a.received)),0)
  FROM inventory_order_allocations b JOIN manager_demand_allocations a
    ON a.tenant_id=b.tenant_id AND a.allocation_id=b.allocation_id
  JOIN manager_demands need ON need.tenant_id=b.tenant_id AND need.demand_id=b.demand_id
  WHERE b.tenant_id=t AND b.store_id=s AND b.demand_id=d
$$;
REVOKE ALL ON FUNCTION app.inventory_source_remaining(uuid,uuid,uuid),app.inventory_demand_unallocated_supply(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_source_remaining(uuid,uuid,uuid),app.inventory_demand_unallocated_supply(uuid,uuid,uuid) TO app;

CREATE OR REPLACE FUNCTION app.guard_inventory_supplier_event() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE b inventory_order_allocations; a manager_demand_allocations; att manual_order_attestations;
  line jsonb; expected_unit text; remaining numeric; latest_ack timestamptz; actual numeric;
  prior_pending numeric; expected_release numeric; raw_cancel numeric;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text||':demand:'||NEW.demand_id::text,0));
  SELECT * INTO b FROM inventory_order_allocations WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
    AND allocation_id=NEW.allocation_id AND demand_id=NEW.demand_id;
  SELECT * INTO a FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id AND allocation_id=NEW.allocation_id;
  IF b.allocation_id IS NULL OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.occurred_at>clock_timestamp() THEN
    RAISE EXCEPTION 'supplier fact requires its current writer and occurred evidence' USING ERRCODE='42501';
  END IF;
  SELECT * INTO att FROM manual_order_attestations m WHERE m.tenant_id=NEW.tenant_id
    AND m.store_id=NEW.store_id AND m.proposal_id=b.proposal_id AND m.proposal_version=b.proposal_version;
  IF NEW.kind='not_placed' THEN
    IF att.id IS NOT NULL OR NEW.attestation_id IS NOT NULL OR NEW.occurred_at<b.created_at THEN
      RAISE EXCEPTION 'not placed conflicts with an already recorded order' USING ERRCODE='23514';
    END IF;
  ELSE
    IF att.id IS NULL OR NEW.attestation_id IS DISTINCT FROM att.id OR NEW.occurred_at<att.ordered_at THEN
      RAISE EXCEPTION 'supplier fact needs its manual order reference and chronology' USING ERRCODE='23514';
    END IF;
    SELECT item INTO line FROM jsonb_array_elements(att.edited_lines) item WHERE item->>'sku'=b.sku;
    SELECT canonical_quantity INTO actual FROM inventory_order_reconciliations
      WHERE tenant_id=NEW.tenant_id AND allocation_id=NEW.allocation_id AND attestation_id=att.id;
    IF actual IS NULL THEN
      RAISE EXCEPTION 'actual order quantity needs reconciliation before supplier confirmation' USING ERRCODE='23514';
    END IF;
  END IF;
  SELECT unit INTO expected_unit FROM inventory_demand_specs WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.demand_id;
  IF NEW.requested_unit IS NOT NULL AND NEW.requested_unit<>expected_unit THEN
    RAISE EXCEPTION 'supplier cancellation uses the demand unit' USING ERRCODE='23514';
  END IF;
  IF NEW.kind='accepted' THEN
    IF NEW.accepted_quantity IS DISTINCT FROM actual
      OR NEW.unallocated_accepted_quantity<>greatest(0,actual-a.quantity+a.released)
      OR (a.quantity>a.received+a.released AND a.state<>'confirmed') THEN
      RAISE EXCEPTION 'accepted supplier quantity matches its order and conserved allocation' USING ERRCODE='23514';
    END IF;
  ELSE
    remaining:=app.inventory_source_remaining(NEW.tenant_id,NEW.store_id,NEW.allocation_id);
    raw_cancel:=trim_scale(NEW.cancelled_quantity*b.ordered_quantity/b.canonical_quantity);
    SELECT max(occurred_at) INTO latest_ack FROM inventory_supplier_events
      WHERE tenant_id=NEW.tenant_id AND allocation_id=NEW.allocation_id AND kind='accepted';
    prior_pending:=a.quantity-a.received-a.released+NEW.released_quantity;
    expected_release:=least(NEW.cancelled_quantity,prior_pending);
    IF latest_ack IS NOT NULL AND NEW.occurred_at<latest_ack THEN expected_release:=0; END IF;
    IF NEW.cancelled_quantity>remaining OR scale(raw_cancel)>9
      OR raw_cancel*b.canonical_quantity<>NEW.cancelled_quantity*b.ordered_quantity
      OR (NEW.requested_quantity IS NULL AND NEW.cancelled_quantity<>remaining)
      OR (NEW.requested_quantity IS NOT NULL AND NEW.cancelled_quantity<>NEW.requested_quantity)
      OR NEW.released_quantity<>expected_release THEN
      RAISE EXCEPTION 'supplier cancellation conserves its remaining source and allocation' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_supplier_event_guard BEFORE INSERT ON inventory_supplier_events
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_supplier_event();
CREATE TRIGGER inventory_supplier_event_append_only BEFORE UPDATE OR DELETE ON inventory_supplier_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation();
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON inventory_supplier_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
ALTER TABLE inventory_supplier_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_supplier_events FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_supplier_event_read ON inventory_supplier_events FOR SELECT TO app
  USING(app.inventory_member_read(tenant_id,store_id));
CREATE POLICY inventory_supplier_event_write ON inventory_supplier_events FOR INSERT TO app
  WITH CHECK(app.manager_conversation_member(tenant_id,store_id));
GRANT SELECT,INSERT ON inventory_supplier_events TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON inventory_supplier_events FROM app;

CREATE OR REPLACE FUNCTION app.require_inventory_allocation_evidence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE counted numeric; released numeric; current_row manager_demand_allocations;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM inventory_order_allocations b WHERE b.tenant_id=NEW.tenant_id
      AND b.allocation_id=NEW.allocation_id) THEN RETURN NULL; END IF;
  SELECT * INTO current_row FROM manager_demand_allocations a WHERE a.tenant_id=NEW.tenant_id AND a.allocation_id=NEW.allocation_id;
  SELECT coalesce(sum(r.allocated_quantity),0),coalesce(sum(r.released_quantity),0)
    INTO counted,released FROM inventory_supply_receipts r WHERE r.tenant_id=NEW.tenant_id AND r.allocation_id=NEW.allocation_id;
  released:=released+coalesce((SELECT sum(e.released_quantity) FROM inventory_supplier_events e
    WHERE e.tenant_id=NEW.tenant_id AND e.allocation_id=NEW.allocation_id),0);
  released:=released+coalesce((SELECT sum(e.released_quantity) FROM inventory_order_reconciliations e
    WHERE e.tenant_id=NEW.tenant_id AND e.allocation_id=NEW.allocation_id),0);
  IF current_row.received<>counted OR current_row.released<>released THEN
    RAISE EXCEPTION 'inventory allocation settlement requires its source journal' USING ERRCODE='23514';
  END IF;
  IF current_row.state='confirmed' AND current_row.quantity>current_row.received+current_row.released
    AND NOT EXISTS(SELECT 1 FROM inventory_supplier_events e WHERE e.tenant_id=NEW.tenant_id
      AND e.allocation_id=NEW.allocation_id AND e.kind='accepted') THEN
    RAISE EXCEPTION 'unreceived inventory needs explicit supplier acceptance' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER inventory_receipt_counter_evidence AFTER INSERT ON inventory_supply_receipts
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_allocation_evidence();
CREATE CONSTRAINT TRIGGER inventory_supplier_counter_evidence AFTER INSERT ON inventory_supplier_events
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_allocation_evidence();
CREATE CONSTRAINT TRIGGER inventory_order_reconciliation_counter_evidence AFTER INSERT ON inventory_order_reconciliations
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_allocation_evidence();

CREATE OR REPLACE FUNCTION app.guard_inventory_order_capacity() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE occupied numeric; capacity numeric;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text||':demand:'||NEW.demand_id::text,0));
  SELECT quantity+allowed_surplus INTO capacity FROM manager_demands WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.demand_id;
  SELECT coalesce(sum(quantity-released),0) INTO occupied FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.demand_id;
  IF occupied+app.inventory_demand_unallocated_supply(NEW.tenant_id,NEW.store_id,NEW.demand_id)>capacity THEN
    RAISE EXCEPTION 'unallocated actual or potential supplier success occupies this demand' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_order_allocation_capacity BEFORE INSERT ON inventory_order_allocations
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_order_capacity();
REVOKE ALL ON FUNCTION app.guard_inventory_supplier_event(),app.guard_inventory_order_capacity() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_inventory_supplier_event(),app.guard_inventory_order_capacity() TO app;
