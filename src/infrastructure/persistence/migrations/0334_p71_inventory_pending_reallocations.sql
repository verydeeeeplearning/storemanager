-- Move the complete, unreleased pending balance once. The original physical
-- order remains unique; receipts and cancellations follow the new assignment.
CREATE TABLE inventory_pending_reallocations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  source_allocation_id uuid NOT NULL,
  source_demand_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  allocation_id uuid NOT NULL,
  canonical_quantity numeric NOT NULL CHECK(canonical_quantity>0 AND canonical_quantity<=1000000 AND scale(canonical_quantity)<=21),
  source_received_before numeric NOT NULL CHECK(source_received_before>=0),
  expected_arrival timestamptz NOT NULL CHECK(isfinite(expected_arrival)),
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 500),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  content_hash text NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(tenant_id,id),
  UNIQUE(tenant_id,source_allocation_id),
  UNIQUE(tenant_id,allocation_id),
  UNIQUE(tenant_id,idempotency_key),
  CHECK(source_demand_id<>demand_id),
  FOREIGN KEY(tenant_id,source_allocation_id) REFERENCES inventory_order_allocations(tenant_id,allocation_id),
  FOREIGN KEY(tenant_id,source_demand_id) REFERENCES inventory_demand_specs(tenant_id,demand_id),
  FOREIGN KEY(tenant_id,demand_id) REFERENCES inventory_demand_specs(tenant_id,demand_id),
  FOREIGN KEY(tenant_id,allocation_id) REFERENCES manager_demand_allocations(tenant_id,allocation_id)
);

CREATE TABLE inventory_reallocation_settlements (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  reallocation_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  allocation_id uuid NOT NULL,
  source_receipt_id uuid,
  source_supplier_event_id uuid,
  reservation_id uuid,
  received_quantity numeric NOT NULL CHECK(received_quantity>=0),
  released_quantity numeric NOT NULL CHECK(released_quantity>=0),
  source_quantity numeric NOT NULL CHECK(source_quantity>=0 AND scale(source_quantity)<=9),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(tenant_id,id),
  UNIQUE(tenant_id,reallocation_id,source_receipt_id),
  UNIQUE(tenant_id,reallocation_id,source_supplier_event_id),
  CHECK((source_receipt_id IS NOT NULL)::integer+(source_supplier_event_id IS NOT NULL)::integer=1),
  FOREIGN KEY(tenant_id,reallocation_id) REFERENCES inventory_pending_reallocations(tenant_id,id),
  FOREIGN KEY(tenant_id,allocation_id) REFERENCES manager_demand_allocations(tenant_id,allocation_id),
  FOREIGN KEY(tenant_id,demand_id) REFERENCES inventory_demand_specs(tenant_id,demand_id),
  FOREIGN KEY(tenant_id,source_receipt_id) REFERENCES inventory_supply_receipts(tenant_id,id),
  FOREIGN KEY(tenant_id,source_supplier_event_id) REFERENCES inventory_supplier_events(tenant_id,id),
  FOREIGN KEY(tenant_id,reservation_id,store_id) REFERENCES inventory_reservations(tenant_id,id,store_id)
);

CREATE OR REPLACE FUNCTION app.inventory_receipt_assigned_quantity(t uuid,r_id uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT coalesce((SELECT sum(quantity) FROM inventory_supply_apportionments WHERE tenant_id=t AND source_receipt_id=r_id),0)
    +coalesce((SELECT sum(source_quantity) FROM inventory_reallocation_settlements WHERE tenant_id=t AND source_receipt_id=r_id),0)
$$;

CREATE OR REPLACE FUNCTION app.guard_inventory_pending_reallocation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE b inventory_order_allocations; original manager_demand_allocations; target manager_demand_allocations;
  old_need manager_demands; new_need manager_demands; old_spec inventory_demand_specs; new_spec inventory_demand_specs;
  actual numeric; eta timestamptz; updated record;
BEGIN
  PERFORM app.lock_inventory_stock(NEW.tenant_id,NEW.store_id);
  IF NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'pending reallocation requires its current writer' USING ERRCODE='42501';
  END IF;
  SELECT * INTO b FROM inventory_order_allocations WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
    AND allocation_id=NEW.source_allocation_id AND demand_id=NEW.source_demand_id;
  SELECT * INTO original FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id AND allocation_id=b.allocation_id;
  SELECT * INTO target FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
    AND allocation_id=NEW.allocation_id AND demand_id=NEW.demand_id;
  SELECT * INTO old_need FROM manager_demands WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.source_demand_id;
  SELECT * INTO new_need FROM manager_demands WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND demand_id=NEW.demand_id;
  SELECT * INTO old_spec FROM inventory_demand_specs WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.source_demand_id;
  SELECT * INTO new_spec FROM inventory_demand_specs WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.demand_id;
  SELECT canonical_quantity INTO actual FROM inventory_order_reconciliations WHERE tenant_id=NEW.tenant_id AND allocation_id=b.allocation_id;
  SELECT * INTO updated FROM app.current_inventory_delivery_promise(NEW.tenant_id,NEW.store_id,b.allocation_id);
  IF FOUND THEN eta:=updated.expected_arrival;
  ELSE SELECT m.expected_arrival INTO eta FROM manual_order_attestations m WHERE m.tenant_id=NEW.tenant_id
    AND m.store_id=NEW.store_id AND m.proposal_id=b.proposal_id AND m.proposal_version=b.proposal_version;
  END IF;
  IF b.allocation_id IS NULL OR target.allocation_id IS NULL OR new_need.demand_id IS NULL
    OR actual IS DISTINCT FROM original.quantity OR original.quantity<>NEW.source_received_before+NEW.canonical_quantity
    OR original.received<>NEW.source_received_before OR original.released<>NEW.canonical_quantity
    OR target.quantity<>NEW.canonical_quantity OR target.received<>0 OR target.released<>0
    OR target.available_at<>NEW.expected_arrival OR target.created_by_actor_id IS DISTINCT FROM NEW.created_by
    OR target.created_by_run_id IS NOT NULL OR target.source_ref<>'inventory-pending:'||NEW.id::text
    OR old_spec.sku IS DISTINCT FROM new_spec.sku OR b.sku IS DISTINCT FROM old_spec.sku
    OR old_spec.unit IS DISTINCT FROM new_spec.unit
    OR new_need.needed_from<=old_need.needed_until
    OR new_need.needed_until>clock_timestamp()+interval '14 days'
    OR eta IS NULL OR eta<=old_need.needed_until
    OR eta<clock_timestamp() OR eta>new_need.needed_until OR NEW.expected_arrival IS DISTINCT FROM eta THEN
    RAISE EXCEPTION 'pending reallocation needs the complete balance and a current later-period schedule' USING ERRCODE='23514';
  END IF;
  NEW.created_at:=clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_pending_reallocation_guard BEFORE INSERT ON inventory_pending_reallocations
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_pending_reallocation();

CREATE OR REPLACE FUNCTION app.guard_inventory_reallocation_settlement() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE x inventory_pending_reallocations; a manager_demand_allocations; r inventory_supply_receipts;
  e inventory_supplier_events; deadline timestamptz; pending_before numeric; accepted_at timestamptz;
  hold inventory_reservations;
BEGIN
  NEW.created_at:=clock_timestamp();
  SELECT * INTO x FROM inventory_pending_reallocations WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
    AND id=NEW.reallocation_id AND demand_id=NEW.demand_id AND allocation_id=NEW.allocation_id;
  SELECT * INTO a FROM manager_demand_allocations WHERE tenant_id=NEW.tenant_id AND allocation_id=NEW.allocation_id;
  IF x.id IS NULL OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'reallocated supply settlement requires its current bound writer' USING ERRCODE='42501';
  END IF;
  pending_before:=a.quantity-a.received-a.released+NEW.received_quantity+NEW.released_quantity;
  IF NEW.source_receipt_id IS NOT NULL THEN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text||':inventory-receipt:'||NEW.source_receipt_id::text,0));
    SELECT * INTO r FROM inventory_supply_receipts WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
      AND id=NEW.source_receipt_id AND allocation_id=x.source_allocation_id;
    SELECT needed_until INTO deadline FROM manager_demands WHERE tenant_id=NEW.tenant_id AND demand_id=x.demand_id;
    IF r.id IS NULL OR r.created_at<x.created_at
      OR NEW.received_quantity<>(CASE WHEN r.arrived_at<=deadline THEN least(r.surplus_quantity,pending_before) ELSE 0 END)
      OR NEW.released_quantity<>(CASE WHEN r.arrived_at>deadline THEN pending_before ELSE 0 END)
      OR NEW.source_quantity*r.canonical_quantity<>NEW.received_quantity*r.quantity
      OR (app.inventory_receipt_assigned_quantity(NEW.tenant_id,r.id)+NEW.source_quantity)*r.canonical_quantity>r.surplus_quantity*r.quantity THEN
      RAISE EXCEPTION 'reallocated receipt keeps its exact physical source and deadline' USING ERRCODE='23514';
    END IF;
    IF NEW.received_quantity>0 AND deadline>NEW.created_at THEN
      SELECT * INTO hold FROM inventory_reservations WHERE tenant_id=NEW.tenant_id
        AND store_id=NEW.store_id AND id=NEW.reservation_id;
      IF hold.id IS NULL OR hold.sku<>r.sku OR hold.unit<>r.unit
        OR hold.quantity<>NEW.source_quantity OR hold.expires_at<>deadline
        OR hold.source_ref<>'inventory-pending-receipt:'||NEW.id::text
        OR hold.created_by IS DISTINCT FROM NEW.created_by
        OR hold.created_at<r.created_at OR hold.created_at>NEW.created_at
        OR EXISTS(SELECT 1 FROM inventory_reservation_events v WHERE v.tenant_id=NEW.tenant_id AND v.reservation_id=hold.id) THEN
        RAISE EXCEPTION 'future reallocated receipt requires its exact live physical reservation' USING ERRCODE='23514';
      END IF;
    ELSIF NEW.reservation_id IS NOT NULL THEN
      RAISE EXCEPTION 'only a current received assignment creates a stock reservation' USING ERRCODE='23514';
    END IF;
  ELSE
    SELECT * INTO e FROM inventory_supplier_events WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
      AND id=NEW.source_supplier_event_id AND allocation_id=x.source_allocation_id AND kind<>'accepted';
    SELECT max(occurred_at) INTO accepted_at FROM inventory_supplier_events WHERE tenant_id=NEW.tenant_id
      AND allocation_id=x.source_allocation_id AND kind='accepted';
    IF e.id IS NULL OR e.created_at<x.created_at OR NEW.received_quantity<>0 OR NEW.source_quantity<>0
      OR NEW.reservation_id IS NOT NULL
      OR NEW.released_quantity<>(CASE WHEN accepted_at IS NOT NULL AND e.occurred_at<accepted_at THEN 0
        ELSE least(e.cancelled_quantity,pending_before) END) THEN
      RAISE EXCEPTION 'reallocated cancellation needs its supplier fact and exact pending release' USING ERRCODE='23514';
    END IF;
  END IF;
  NEW.created_at:=clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_reallocation_settlement_guard BEFORE INSERT ON inventory_reallocation_settlements
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_reallocation_settlement();

CREATE OR REPLACE FUNCTION app.require_inventory_reallocation_evidence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE x inventory_pending_reallocations; a manager_demand_allocations; original manager_demand_allocations;
  received numeric; released numeric;
BEGIN
  SELECT * INTO x FROM inventory_pending_reallocations WHERE tenant_id=NEW.tenant_id AND allocation_id=NEW.allocation_id;
  IF x.id IS NULL THEN RETURN NULL; END IF;
  SELECT * INTO a FROM manager_demand_allocations WHERE tenant_id=x.tenant_id AND allocation_id=x.allocation_id;
  SELECT * INTO original FROM manager_demand_allocations WHERE tenant_id=x.tenant_id AND allocation_id=x.source_allocation_id;
  SELECT coalesce(sum(received_quantity),0),coalesce(sum(released_quantity),0) INTO received,released
    FROM inventory_reallocation_settlements WHERE tenant_id=x.tenant_id AND reallocation_id=x.id;
  IF a.quantity<>x.canonical_quantity OR a.received<>received OR a.released<>released
    OR original.received<>x.source_received_before OR original.released<>x.canonical_quantity THEN
    RAISE EXCEPTION 'reallocated counters require their conserved source journals' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER inventory_reallocation_counter_evidence AFTER INSERT OR UPDATE ON manager_demand_allocations
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_reallocation_evidence();
CREATE CONSTRAINT TRIGGER inventory_reallocation_source_evidence AFTER INSERT ON inventory_pending_reallocations
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_reallocation_evidence();
CREATE CONSTRAINT TRIGGER inventory_reallocation_settlement_evidence AFTER INSERT ON inventory_reallocation_settlements
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_reallocation_evidence();

CREATE OR REPLACE FUNCTION app.require_inventory_reallocation_processing() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE x inventory_pending_reallocations;
BEGIN
  SELECT * INTO x FROM inventory_pending_reallocations WHERE tenant_id=NEW.tenant_id AND source_allocation_id=NEW.allocation_id;
  IF x.id IS NULL OR NEW.created_at<x.created_at THEN RETURN NULL; END IF;
  IF TG_TABLE_NAME='inventory_supply_receipts' THEN
    IF EXISTS(SELECT 1 FROM inventory_reallocation_settlements WHERE tenant_id=x.tenant_id AND reallocation_id=x.id AND source_receipt_id=NEW.id) THEN RETURN NULL; END IF;
  ELSIF NEW.kind='accepted' OR EXISTS(SELECT 1 FROM inventory_reallocation_settlements WHERE tenant_id=x.tenant_id
    AND reallocation_id=x.id AND source_supplier_event_id=NEW.id) THEN RETURN NULL;
  END IF;
  RAISE EXCEPTION 'reallocated source requires processing in the same transaction' USING ERRCODE='23514';
END $$;
CREATE CONSTRAINT TRIGGER inventory_reallocated_receipt_processing AFTER INSERT ON inventory_supply_receipts
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_reallocation_processing();
CREATE CONSTRAINT TRIGGER inventory_reallocated_supplier_processing AFTER INSERT ON inventory_supplier_events
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_inventory_reallocation_processing();

CREATE OR REPLACE FUNCTION app.inventory_confirmed_pending(t uuid,a_id uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT least(a.quantity-a.received-a.released,
    app.inventory_source_confirmed_remaining(t,a.store_id,coalesce(x.source_allocation_id,b.allocation_id)))
  FROM manager_demand_allocations a LEFT JOIN inventory_order_allocations b ON b.tenant_id=a.tenant_id AND b.allocation_id=a.allocation_id
  LEFT JOIN inventory_pending_reallocations x ON x.tenant_id=a.tenant_id AND x.allocation_id=a.allocation_id
  WHERE a.tenant_id=t AND a.allocation_id=a_id AND (b.allocation_id IS NOT NULL OR x.id IS NOT NULL)
$$;

CREATE OR REPLACE FUNCTION app.inventory_demand_unallocated_supply(t uuid,s uuid,d uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT coalesce(sum(
    greatest(0,app.inventory_source_remaining(t,s,b.allocation_id)-(a.quantity-a.received-a.released))
    +greatest(0,coalesce((SELECT sum(r.canonical_quantity-r.allocated_quantity) FROM inventory_supply_receipts r
      WHERE r.tenant_id=t AND r.allocation_id=b.allocation_id AND r.arrived_at<=need.needed_until),0)
      -coalesce((SELECT sum(app.inventory_supply_equivalent(t,s,b.demand_id,r.sku,p.quantity,r.unit))
        FROM inventory_supply_receipts r JOIN inventory_supply_apportionments p ON p.tenant_id=r.tenant_id AND p.source_receipt_id=r.id
        WHERE r.tenant_id=t AND r.allocation_id=b.allocation_id AND r.arrived_at<=need.needed_until),0)
      -coalesce((SELECT sum(k.received_quantity) FROM inventory_reallocation_settlements k
        JOIN inventory_supply_receipts r ON r.tenant_id=k.tenant_id AND r.id=k.source_receipt_id
        WHERE k.tenant_id=t AND r.allocation_id=b.allocation_id AND r.arrived_at<=need.needed_until),0))),0)
  FROM inventory_order_allocations b LEFT JOIN inventory_pending_reallocations x ON x.tenant_id=b.tenant_id AND x.source_allocation_id=b.allocation_id
  JOIN manager_demand_allocations a ON a.tenant_id=b.tenant_id AND a.allocation_id=coalesce(x.allocation_id,b.allocation_id)
  JOIN manager_demands need ON need.tenant_id=b.tenant_id AND need.demand_id=coalesce(x.demand_id,b.demand_id)
  WHERE b.tenant_id=t AND b.store_id=s AND need.demand_id=d
$$;

DO $$
DECLARE installed text; anchor text;
BEGIN
  SELECT replace(pg_get_functiondef('app.require_inventory_allocation_evidence()'::regprocedure),chr(13),'') INTO installed;
  anchor:='IF current_row.received<>counted OR current_row.released<>released THEN';
  IF strpos(installed,anchor)=0 THEN RAISE EXCEPTION 'inventory settlement evidence differs'; END IF;
  EXECUTE replace(installed,anchor,'released:=released+coalesce((SELECT sum(x.canonical_quantity) FROM inventory_pending_reallocations x WHERE x.tenant_id=NEW.tenant_id AND x.source_allocation_id=NEW.allocation_id),0); '||anchor);
  SELECT replace(pg_get_functiondef('app.guard_inventory_supply_apportionment()'::regprocedure),chr(13),'') INTO installed;
  anchor:='IF (used_quantity+NEW.quantity)*r.canonical_quantity>r.surplus_quantity*r.quantity THEN';
  IF strpos(installed,anchor)=0 THEN RAISE EXCEPTION 'receipt apportionment guard differs'; END IF;
  EXECUTE replace(installed,anchor,'used_quantity:=app.inventory_receipt_assigned_quantity(NEW.tenant_id,NEW.source_receipt_id); '||anchor);
  SELECT replace(pg_get_functiondef('app.guard_inventory_supplier_event()'::regprocedure),chr(13),'') INTO installed;
  anchor:='greatest(0,NEW.accepted_quantity-a.quantity+a.released)';
  IF strpos(installed,anchor)=0 THEN RAISE EXCEPTION 'supplier acceptance guard differs'; END IF;
  EXECUTE replace(installed,anchor,'greatest(0,NEW.accepted_quantity-a.quantity+a.released-coalesce((SELECT sum(c.quantity-c.released) FROM inventory_pending_reallocations x JOIN manager_demand_allocations c ON c.tenant_id=x.tenant_id AND c.allocation_id=x.allocation_id WHERE x.tenant_id=NEW.tenant_id AND x.source_allocation_id=NEW.allocation_id),0))');
END $$;

DO $$
DECLARE table_name text; function_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['inventory_pending_reallocations','inventory_reallocation_settlements'] LOOP
    EXECUTE format('CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation()',table_name||'_append_only',table_name);
    EXECUTE format('CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write()',table_name);
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',table_name);
    EXECUTE format('CREATE POLICY inventory_read ON %I FOR SELECT TO app USING(app.inventory_member_read(tenant_id,store_id))',table_name);
    EXECUTE format('CREATE POLICY inventory_write ON %I FOR INSERT TO app WITH CHECK(app.manager_conversation_member(tenant_id,store_id))',table_name);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO app',table_name);
    EXECUTE format('REVOKE UPDATE,DELETE,TRUNCATE ON %I FROM app',table_name);
  END LOOP;
  FOREACH function_name IN ARRAY ARRAY['inventory_receipt_assigned_quantity(uuid,uuid)','guard_inventory_pending_reallocation()',
    'guard_inventory_reallocation_settlement()','require_inventory_reallocation_evidence()','require_inventory_reallocation_processing()'] LOOP
    EXECUTE 'REVOKE ALL ON FUNCTION app.'||function_name||' FROM PUBLIC';
    EXECUTE 'GRANT EXECUTE ON FUNCTION app.'||function_name||' TO app';
  END LOOP;
END $$;
