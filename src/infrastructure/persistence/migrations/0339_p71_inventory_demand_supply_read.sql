-- Scope the source rows before evaluating their receipt and supplier balances.
-- Keep the original demand's equivalence and the active assignment's deadline.
CREATE OR REPLACE FUNCTION app.inventory_demand_unallocated_supply(t uuid,s uuid,d uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  WITH sources AS MATERIALIZED (
    SELECT b.allocation_id,b.demand_id,
      a.quantity-a.received-a.released AS pending_quantity,need.needed_until
    FROM inventory_order_allocations b
    JOIN manager_demand_allocations a ON a.tenant_id=b.tenant_id
      AND a.allocation_id=b.allocation_id AND a.demand_id=b.demand_id
    JOIN manager_demands need ON need.tenant_id=b.tenant_id AND need.demand_id=b.demand_id
    WHERE b.tenant_id=t AND b.store_id=s AND b.demand_id=d
      AND NOT EXISTS(SELECT 1 FROM inventory_pending_reallocations x
        WHERE x.tenant_id=b.tenant_id AND x.source_allocation_id=b.allocation_id)
    UNION ALL
    SELECT b.allocation_id,b.demand_id,
      a.quantity-a.received-a.released AS pending_quantity,need.needed_until
    FROM inventory_pending_reallocations x
    JOIN inventory_order_allocations b ON b.tenant_id=x.tenant_id
      AND b.allocation_id=x.source_allocation_id
    JOIN manager_demand_allocations a ON a.tenant_id=x.tenant_id
      AND a.allocation_id=x.allocation_id AND a.demand_id=x.demand_id
    JOIN manager_demands need ON need.tenant_id=x.tenant_id AND need.demand_id=x.demand_id
    WHERE x.tenant_id=t AND x.store_id=s AND x.demand_id=d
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
REVOKE ALL ON FUNCTION app.inventory_demand_unallocated_supply(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_demand_unallocated_supply(uuid,uuid,uuid) TO app;
