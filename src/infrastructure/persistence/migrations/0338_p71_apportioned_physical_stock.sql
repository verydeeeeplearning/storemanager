-- Existing assignment history stays unchanged. New assignments hold current physical stock.
ALTER TABLE inventory_supply_apportionments
  ADD COLUMN reservation_id uuid,
  ADD FOREIGN KEY(tenant_id,reservation_id,store_id) REFERENCES inventory_reservations(tenant_id,id,store_id),
  ADD UNIQUE(tenant_id,reservation_id);

CREATE OR REPLACE FUNCTION app.require_apportioned_physical_stock() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE r inventory_supply_receipts; d manager_demands; h inventory_reservations; capacity record;
BEGIN
  PERFORM app.lock_inventory_stock(NEW.tenant_id,NEW.store_id);
  SELECT * INTO r FROM inventory_supply_receipts WHERE tenant_id=NEW.tenant_id
    AND store_id=NEW.store_id AND id=NEW.source_receipt_id;
  SELECT * INTO d FROM manager_demands WHERE tenant_id=NEW.tenant_id
    AND store_id=NEW.store_id AND demand_id=NEW.demand_id;
  SELECT * INTO h FROM inventory_reservations WHERE tenant_id=NEW.tenant_id
    AND store_id=NEW.store_id AND id=NEW.reservation_id;
  SELECT * INTO capacity FROM app.stock_reservation_capacity(NEW.tenant_id,NEW.store_id,r.sku);
  IF NEW.reservation_id IS NULL OR h.id IS NULL OR capacity.available IS NULL
    OR h.sku IS DISTINCT FROM r.sku OR h.unit IS DISTINCT FROM NEW.unit
    OR h.quantity IS DISTINCT FROM NEW.quantity
    OR h.created_by IS DISTINCT FROM NEW.created_by
    OR h.source_ref IS DISTINCT FROM 'inventory-apportion:'||NEW.id::text
    OR h.expires_at IS DISTINCT FROM d.needed_until OR h.expires_at<=clock_timestamp()
    OR EXISTS(SELECT 1 FROM inventory_reservation_events e
      WHERE e.tenant_id=h.tenant_id AND e.reservation_id=h.id) THEN
    RAISE EXCEPTION 'stock apportionment requires its current complete physical hold' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_supply_apportionment_physical_stock BEFORE INSERT ON inventory_supply_apportionments
  FOR EACH ROW EXECUTE FUNCTION app.require_apportioned_physical_stock();
REVOKE ALL ON FUNCTION app.require_apportioned_physical_stock() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_apportioned_physical_stock() TO app;
