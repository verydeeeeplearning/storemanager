-- Preserve every prior source release; move only the journal's current balance.
-- Late acceptance can leave confirmed supply outside the old, still closed seat.
CREATE OR REPLACE FUNCTION app.inventory_source_released_quantity(t uuid,s uuid,a_id uuid)
RETURNS numeric LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT coalesce((SELECT sum(r.released_quantity) FROM inventory_supply_receipts r
      WHERE r.tenant_id=t AND r.store_id=s AND r.allocation_id=a_id),0)
    +coalesce((SELECT sum(e.released_quantity) FROM inventory_supplier_events e
      WHERE e.tenant_id=t AND e.store_id=s AND e.allocation_id=a_id),0)
    +coalesce((SELECT sum(r.released_quantity) FROM inventory_order_reconciliations r
      WHERE r.tenant_id=t AND r.store_id=s AND r.allocation_id=a_id),0)
  FROM inventory_order_allocations b WHERE b.tenant_id=t AND b.store_id=s AND b.allocation_id=a_id
$$;
REVOKE ALL ON FUNCTION app.inventory_source_released_quantity(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_source_released_quantity(uuid,uuid,uuid) TO app;

DO $$
DECLARE installed text; anchor text; replacement text;
BEGIN
  SELECT replace(pg_get_functiondef('app.guard_inventory_pending_reallocation()'::regprocedure),chr(13),'') INTO installed;
  anchor:='OR NEW.source_released_before IS DISTINCT FROM reconciled_release';
  replacement:='OR NEW.source_released_before IS DISTINCT FROM app.inventory_source_released_quantity(NEW.tenant_id,NEW.store_id,b.allocation_id)';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending prior release guard differs';
  END IF;
  installed:=replace(installed,anchor,replacement);
  anchor:='OR NEW.source_unallocated_before IS DISTINCT FROM greatest(0,actual-original.quantity)
    OR actual IS DISTINCT FROM original.quantity-NEW.source_released_before+NEW.source_unallocated_before
    OR actual<>NEW.source_received_before+NEW.canonical_quantity';
  replacement:='OR actual IS NULL
    OR NEW.canonical_quantity IS DISTINCT FROM app.inventory_source_remaining(NEW.tenant_id,NEW.store_id,b.allocation_id)
    OR NEW.source_unallocated_before IS DISTINCT FROM NEW.canonical_quantity-(original.quantity-NEW.source_received_before-NEW.source_released_before)
    OR original.quantity<>NEW.source_received_before+original.released';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending current balance guard differs';
  END IF;
  EXECUTE replace(installed,anchor,replacement);
END $$;
