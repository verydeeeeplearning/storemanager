-- Several independent later needs may share a physical source. Every counter
-- still derives from that one order and its receipt/cancellation journals.
DO $$
DECLARE key_name text; matches integer;
BEGIN
  SELECT count(*),min(conname) INTO matches,key_name FROM pg_constraint
    WHERE conrelid='inventory_pending_reallocations'::regclass AND contype='u'
      AND pg_get_constraintdef(oid)='UNIQUE (tenant_id, source_allocation_id)';
  IF matches<>1 THEN RAISE EXCEPTION 'pending source uniqueness differs'; END IF;
  EXECUTE format('ALTER TABLE inventory_pending_reallocations DROP CONSTRAINT %I',key_name);
END $$;
CREATE INDEX inventory_pending_source ON inventory_pending_reallocations(tenant_id,store_id,source_allocation_id);

CREATE OR REPLACE FUNCTION app.inventory_transferable_pending(t uuid,s uuid,a_id uuid)
RETURNS numeric LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT greatest(0,app.inventory_source_remaining(t,s,b.allocation_id)
    -coalesce((SELECT sum(a.quantity-a.received-a.released)
      FROM inventory_pending_reallocations x JOIN manager_demand_allocations a
        ON a.tenant_id=x.tenant_id AND a.allocation_id=x.allocation_id
      WHERE x.tenant_id=t AND x.store_id=s AND x.source_allocation_id=b.allocation_id),0))
  FROM inventory_order_allocations b WHERE b.tenant_id=t AND b.store_id=s AND b.allocation_id=a_id
$$;
REVOKE ALL ON FUNCTION app.inventory_transferable_pending(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_transferable_pending(uuid,uuid,uuid) TO app;

CREATE OR REPLACE FUNCTION app.inventory_confirmed_pending(t uuid,a_id uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  WITH source AS MATERIALIZED (
    SELECT b.allocation_id,b.store_id FROM inventory_order_allocations b
    WHERE b.tenant_id=t AND (b.allocation_id=a_id OR EXISTS(
      SELECT 1 FROM inventory_pending_reallocations x WHERE x.tenant_id=t
        AND x.allocation_id=a_id AND x.source_allocation_id=b.allocation_id))
  ), seats AS (
    SELECT a.allocation_id,a.quantity-a.received-a.released AS pending,
      0 AS priority,d.needed_until,a.created_at,a.allocation_id AS tie
    FROM source b JOIN manager_demand_allocations a ON a.tenant_id=t AND a.allocation_id=b.allocation_id
    JOIN manager_demands d ON d.tenant_id=t AND d.demand_id=a.demand_id
    UNION ALL
    SELECT a.allocation_id,a.quantity-a.received-a.released,1,d.needed_until,x.created_at,x.id
    FROM source b JOIN inventory_pending_reallocations x ON x.tenant_id=t AND x.source_allocation_id=b.allocation_id
    JOIN manager_demand_allocations a ON a.tenant_id=t AND a.allocation_id=x.allocation_id
    JOIN manager_demands d ON d.tenant_id=t AND d.demand_id=x.demand_id
  ), ranked AS (
    SELECT allocation_id,pending,coalesce(sum(pending) OVER (
      ORDER BY priority,needed_until,created_at,tie ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),0) AS prior
    FROM seats
  )
  SELECT least(r.pending,greatest(0,app.inventory_source_confirmed_remaining(t,b.store_id,b.allocation_id)-r.prior))
  FROM source b CROSS JOIN ranked r WHERE r.allocation_id=a_id
$$;

-- Keep all installed authority/lease/delegation checks, changing only quantity
-- conservation from a single whole move to a bounded share of the current source.
DO $$
DECLARE installed text; anchor text; replacement text;
BEGIN
  SELECT replace(pg_get_functiondef('app.guard_inventory_pending_reallocation()'::regprocedure),chr(13),'') INTO installed;
  anchor:='OR NEW.source_released_before IS DISTINCT FROM app.inventory_source_released_quantity(NEW.tenant_id,NEW.store_id,b.allocation_id)';
  replacement:=anchor||'+coalesce((SELECT sum(x.canonical_quantity-x.source_unallocated_before)
      FROM inventory_pending_reallocations x WHERE x.tenant_id=NEW.tenant_id AND x.source_allocation_id=b.allocation_id),0)';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending prior release guard differs';
  END IF;
  installed:=replace(installed,anchor,replacement);
  anchor:='OR NEW.canonical_quantity IS DISTINCT FROM app.inventory_source_remaining(NEW.tenant_id,NEW.store_id,b.allocation_id)
    OR NEW.source_unallocated_before IS DISTINCT FROM NEW.canonical_quantity-(original.quantity-NEW.source_received_before-NEW.source_released_before)
    OR original.quantity<>NEW.source_received_before+original.released';
  replacement:='OR NEW.canonical_quantity>app.inventory_transferable_pending(NEW.tenant_id,NEW.store_id,b.allocation_id)
    OR NEW.source_unallocated_before IS DISTINCT FROM greatest(0,NEW.canonical_quantity-(original.quantity-NEW.source_received_before-NEW.source_released_before))';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending share conservation differs';
  END IF;
  EXECUTE replace(installed,anchor,replacement);
END $$;

CREATE OR REPLACE FUNCTION app.require_inventory_reallocation_evidence() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE x inventory_pending_reallocations; a manager_demand_allocations; original manager_demand_allocations;
  received numeric; released numeric; active_pending numeric;
BEGIN
  SELECT * INTO x FROM inventory_pending_reallocations WHERE tenant_id=NEW.tenant_id AND allocation_id=NEW.allocation_id;
  IF x.id IS NULL THEN RETURN NULL; END IF;
  SELECT * INTO a FROM manager_demand_allocations WHERE tenant_id=x.tenant_id AND allocation_id=x.allocation_id;
  SELECT * INTO original FROM manager_demand_allocations WHERE tenant_id=x.tenant_id AND allocation_id=x.source_allocation_id;
  SELECT coalesce(sum(received_quantity),0),coalesce(sum(released_quantity),0) INTO received,released
    FROM inventory_reallocation_settlements WHERE tenant_id=x.tenant_id AND reallocation_id=x.id;
  SELECT coalesce(sum(c.quantity-c.received-c.released),0) INTO active_pending
    FROM inventory_pending_reallocations y JOIN manager_demand_allocations c
      ON c.tenant_id=y.tenant_id AND c.allocation_id=y.allocation_id
    WHERE y.tenant_id=x.tenant_id AND y.source_allocation_id=x.source_allocation_id;
  IF a.quantity<>x.canonical_quantity OR a.received<>received OR a.released<>released
    OR original.received<x.source_received_before
    OR original.released<x.canonical_quantity-x.source_unallocated_before+x.source_released_before
    OR active_pending+original.quantity-original.received-original.released
      >app.inventory_source_remaining(x.tenant_id,x.store_id,x.source_allocation_id) THEN
    RAISE EXCEPTION 'reallocated counters require their conserved source journals' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;

-- Existing receipt source conversion, live reservation, deadline, writer and
-- same-transaction guards stay active. Each share consumes only the unused fact.
DO $$
DECLARE installed text; anchor text; replacement text;
BEGIN
  SELECT replace(pg_get_functiondef('app.guard_inventory_reallocation_settlement()'::regprocedure),chr(13),'') INTO installed;
  anchor:='least(r.surplus_quantity,pending_before)';
  replacement:='least(r.surplus_quantity-coalesce((SELECT sum(k.received_quantity)
    FROM inventory_reallocation_settlements k WHERE k.tenant_id=NEW.tenant_id AND k.source_receipt_id=r.id),0),pending_before)';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending receipt settlement differs';
  END IF;
  installed:=replace(installed,anchor,replacement);
  anchor:='least(e.cancelled_quantity,pending_before)';
  replacement:='least(e.cancelled_quantity-e.released_quantity-coalesce((SELECT sum(k.released_quantity)
    FROM inventory_reallocation_settlements k WHERE k.tenant_id=NEW.tenant_id AND k.source_supplier_event_id=e.id),0),pending_before)';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending cancellation settlement differs';
  END IF;
  EXECUTE replace(installed,anchor,replacement);
END $$;

CREATE OR REPLACE FUNCTION app.require_inventory_reallocation_processing() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF TG_TABLE_NAME='inventory_supplier_events' THEN
    IF NEW.kind='accepted' THEN RETURN NULL; END IF;
  END IF;
  IF EXISTS(SELECT 1 FROM inventory_pending_reallocations x
    WHERE x.tenant_id=NEW.tenant_id AND x.source_allocation_id=NEW.allocation_id AND x.created_at<=NEW.created_at
      AND NOT EXISTS(SELECT 1 FROM inventory_reallocation_settlements k
        WHERE k.tenant_id=x.tenant_id AND k.reallocation_id=x.id
          AND (CASE WHEN TG_TABLE_NAME='inventory_supply_receipts' THEN k.source_receipt_id=NEW.id
            ELSE k.source_supplier_event_id=NEW.id END))) THEN
    RAISE EXCEPTION 'every reallocated share requires processing in the same transaction' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION app.inventory_demand_unallocated_supply(t uuid,s uuid,d uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  WITH sources AS MATERIALIZED (
    SELECT b.allocation_id,b.demand_id,need.needed_until,
      a.quantity-a.received-a.released+coalesce((SELECT sum(c.quantity-c.received-c.released)
        FROM inventory_pending_reallocations x JOIN manager_demand_allocations c
          ON c.tenant_id=x.tenant_id AND c.allocation_id=x.allocation_id
        WHERE x.tenant_id=t AND x.source_allocation_id=b.allocation_id),0) AS pending_quantity
    FROM inventory_order_allocations b
    JOIN manager_demand_allocations a ON a.tenant_id=b.tenant_id AND a.allocation_id=b.allocation_id
    LEFT JOIN LATERAL (SELECT x.demand_id FROM inventory_pending_reallocations x
      WHERE x.tenant_id=t AND x.store_id=s AND x.source_allocation_id=b.allocation_id
      ORDER BY x.created_at DESC,x.id DESC LIMIT 1) anchor ON true
    JOIN manager_demands need ON need.tenant_id=t AND need.demand_id=coalesce(anchor.demand_id,b.demand_id)
    WHERE b.tenant_id=t AND b.store_id=s AND need.demand_id=d
  )
  SELECT coalesce(sum(
    greatest(0,app.inventory_source_remaining(t,s,b.allocation_id)-b.pending_quantity)
    +greatest(0,coalesce((SELECT sum(r.canonical_quantity-r.allocated_quantity)
      FROM inventory_supply_receipts r WHERE r.tenant_id=t
        AND r.allocation_id=b.allocation_id AND r.arrived_at<=b.needed_until),0)
      -coalesce((SELECT sum(app.inventory_supply_equivalent(t,s,b.demand_id,r.sku,p.quantity,r.unit))
        FROM inventory_supply_receipts r JOIN inventory_supply_apportionments p
          ON p.tenant_id=r.tenant_id AND p.source_receipt_id=r.id
        WHERE r.tenant_id=t AND r.allocation_id=b.allocation_id AND r.arrived_at<=b.needed_until),0)
      -coalesce((SELECT sum(k.received_quantity) FROM inventory_reallocation_settlements k
        JOIN inventory_supply_receipts r ON r.tenant_id=k.tenant_id AND r.id=k.source_receipt_id
        WHERE k.tenant_id=t AND r.allocation_id=b.allocation_id AND r.arrived_at<=b.needed_until),0))),0)
  FROM sources b
$$;
