-- A cumulative accepted quantity includes prior physical receipts. Unknown order
-- balance remains potential supply until an explicit cancellation or receipt.
DO $$
DECLARE constraint_name text; matches integer;
BEGIN
  SELECT count(*),min(conname) INTO matches,constraint_name FROM pg_constraint
    WHERE conrelid='inventory_supplier_events'::regclass AND contype='c'
      AND pg_get_constraintdef(oid) LIKE '%requested_quantity IS NULL%'
      AND pg_get_constraintdef(oid) LIKE '%cancelled_quantity%'
      AND pg_get_constraintdef(oid) LIKE '%released_quantity%';
  IF matches<>1 THEN RAISE EXCEPTION 'supplier acceptance shape differs'; END IF;
  EXECUTE format('ALTER TABLE inventory_supplier_events DROP CONSTRAINT %I',constraint_name);
END $$;
ALTER TABLE inventory_supplier_events ADD CONSTRAINT inventory_accepted_quantity_shape CHECK(
  kind<>'accepted' OR (cancelled_quantity=0 AND released_quantity=0
    AND (requested_quantity IS NULL OR accepted_quantity=requested_quantity)));

CREATE OR REPLACE FUNCTION app.inventory_source_remaining(t uuid,s uuid,a_id uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT greatest(0,
    coalesce(actual.canonical_quantity,b.canonical_quantity)-receipts.quantity
      -coalesce((SELECT sum(e.cancelled_quantity) FROM inventory_supplier_events e
        WHERE e.tenant_id=t AND e.store_id=s AND e.allocation_id=a_id AND e.kind<>'accepted'
          AND e.occurred_at>=coalesce(actual.ordered_at,b.created_at)),0),
    coalesce(ack.accepted_quantity,0)-receipts.quantity
      -coalesce((SELECT sum(e.cancelled_quantity) FROM inventory_supplier_events e
        WHERE e.tenant_id=t AND e.store_id=s AND e.allocation_id=a_id AND e.kind<>'accepted'
          AND (e.occurred_at,e.created_at,e.id)>=(ack.occurred_at,ack.created_at,ack.id)),0))
  FROM inventory_order_allocations b LEFT JOIN inventory_order_reconciliations actual
    ON actual.tenant_id=b.tenant_id AND actual.allocation_id=b.allocation_id
  LEFT JOIN LATERAL (SELECT accepted_quantity,occurred_at,created_at,id
    FROM inventory_supplier_events e WHERE e.tenant_id=t AND e.allocation_id=a_id AND e.kind='accepted'
    ORDER BY e.occurred_at DESC,e.created_at DESC,e.id DESC LIMIT 1) ack ON true
  CROSS JOIN LATERAL (SELECT coalesce(sum(r.canonical_quantity),0) AS quantity
    FROM inventory_supply_receipts r WHERE r.tenant_id=t AND r.store_id=s AND r.allocation_id=a_id) receipts
  WHERE b.tenant_id=t AND b.store_id=s AND b.allocation_id=a_id;
$$;

-- Read by the common demand ledger, not a separate inventory-only counter.
-- Non-inventory allocations retain their existing binary confirmation contract.
CREATE OR REPLACE FUNCTION app.inventory_confirmed_pending(t uuid,a_id uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT least(a.quantity-a.received-a.released,greatest(0,coalesce(ack.accepted_quantity,0)
    -coalesce((SELECT sum(r.canonical_quantity) FROM inventory_supply_receipts r
      WHERE r.tenant_id=t AND r.allocation_id=a_id),0)
    -coalesce((SELECT sum(e.cancelled_quantity) FROM inventory_supplier_events e
      WHERE e.tenant_id=t AND e.allocation_id=a_id AND e.kind<>'accepted'
        AND (e.occurred_at,e.created_at,e.id)>=(ack.occurred_at,ack.created_at,ack.id)),0)))
  FROM inventory_order_allocations b JOIN manager_demand_allocations a
    ON a.tenant_id=b.tenant_id AND a.allocation_id=b.allocation_id
  LEFT JOIN LATERAL (SELECT accepted_quantity,occurred_at,created_at,id
    FROM inventory_supplier_events e WHERE e.tenant_id=t AND e.allocation_id=a_id AND e.kind='accepted'
    ORDER BY e.occurred_at DESC,e.created_at DESC,e.id DESC LIMIT 1) ack ON true
  WHERE b.tenant_id=t AND b.allocation_id=a_id;
$$;
REVOKE ALL ON FUNCTION app.inventory_confirmed_pending(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_confirmed_pending(uuid,uuid) TO app;

DO $$
DECLARE installed text;
  anchor text:='IF NEW.accepted_quantity IS DISTINCT FROM actual';
  quantity_anchor text:='greatest(0,actual-a.quantity+a.released)';
BEGIN
  SELECT replace(pg_get_functiondef('app.guard_inventory_supplier_event()'::regprocedure),chr(13),'') INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1
    OR (length(installed)-length(replace(installed,quantity_anchor,'')))/length(quantity_anchor)<>1 THEN
    RAISE EXCEPTION 'partial supplier quantity guard differs';
  END IF;
  installed:=replace(installed,anchor,'IF NEW.accepted_quantity IS DISTINCT FROM coalesce(NEW.requested_quantity,actual)
      OR NEW.accepted_quantity>actual
      OR scale(trim_scale(NEW.accepted_quantity*b.ordered_quantity/b.canonical_quantity))>9
      OR trim_scale(NEW.accepted_quantity*b.ordered_quantity/b.canonical_quantity)*b.canonical_quantity
        <>NEW.accepted_quantity*b.ordered_quantity');
  installed:=replace(installed,quantity_anchor,'greatest(0,NEW.accepted_quantity-a.quantity+a.released)');
  EXECUTE installed;
END $$;
