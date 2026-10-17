-- Source confirmation is independent from how much of that source is allocated.
-- Late acceptance after cancellation may be confirmed but unallocated supply.
CREATE OR REPLACE FUNCTION app.inventory_source_confirmed_remaining(t uuid,s uuid,a_id uuid)
RETURNS numeric LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT greatest(0,coalesce(ack.accepted_quantity,0)
    -coalesce((SELECT sum(r.canonical_quantity) FROM inventory_supply_receipts r
      WHERE r.tenant_id=t AND r.store_id=s AND r.allocation_id=a_id),0)
    -coalesce((SELECT sum(e.cancelled_quantity) FROM inventory_supplier_events e
      WHERE e.tenant_id=t AND e.store_id=s AND e.allocation_id=a_id AND e.kind<>'accepted'
        AND (e.occurred_at,e.created_at,e.id)>=(ack.occurred_at,ack.created_at,ack.id)),0))
  FROM inventory_order_allocations b
  LEFT JOIN LATERAL (SELECT accepted_quantity,occurred_at,created_at,id
    FROM inventory_supplier_events e WHERE e.tenant_id=t AND e.allocation_id=a_id AND e.kind='accepted'
    ORDER BY e.occurred_at DESC,e.created_at DESC,e.id DESC LIMIT 1) ack ON true
  WHERE b.tenant_id=t AND b.store_id=s AND b.allocation_id=a_id;
$$;
REVOKE ALL ON FUNCTION app.inventory_source_confirmed_remaining(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_source_confirmed_remaining(uuid,uuid,uuid) TO app;

CREATE OR REPLACE FUNCTION app.inventory_confirmed_pending(t uuid,a_id uuid) RETURNS numeric
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT least(a.quantity-a.received-a.released,
    app.inventory_source_confirmed_remaining(t,b.store_id,a_id))
  FROM inventory_order_allocations b JOIN manager_demand_allocations a
    ON a.tenant_id=b.tenant_id AND a.allocation_id=b.allocation_id
  WHERE b.tenant_id=t AND b.allocation_id=a_id;
$$;
