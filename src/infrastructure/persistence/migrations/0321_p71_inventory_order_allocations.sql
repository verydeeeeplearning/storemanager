-- One immutable order line occupies one demand, including planned/UNKNOWN supply.
CREATE TABLE inventory_order_allocations (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  allocation_id uuid NOT NULL,
  proposal_id uuid NOT NULL,
  proposal_version integer NOT NULL CHECK(proposal_version>0),
  sku text NOT NULL CHECK(length(btrim(sku)) BETWEEN 1 AND 200),
  unit text NOT NULL CHECK(length(btrim(unit)) BETWEEN 1 AND 30),
  ordered_quantity numeric NOT NULL CHECK(ordered_quantity>0 AND ordered_quantity<=1000000000000 AND scale(ordered_quantity)<=9),
  canonical_quantity numeric NOT NULL CHECK(canonical_quantity>0 AND canonical_quantity<=1000000 AND scale(canonical_quantity)<=12),
  available_at timestamptz NOT NULL,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,allocation_id),
  UNIQUE(tenant_id,proposal_id,proposal_version,sku),
  FOREIGN KEY(tenant_id,demand_id) REFERENCES inventory_demand_specs(tenant_id,demand_id),
  FOREIGN KEY(tenant_id,allocation_id) REFERENCES manager_demand_allocations(tenant_id,allocation_id),
  FOREIGN KEY(tenant_id,store_id,proposal_id,proposal_version) REFERENCES order_proposal_versions(tenant_id,store_id,proposal_id,version)
);

CREATE OR REPLACE FUNCTION app.inventory_supply_equivalent(t uuid,s uuid,d uuid,p_sku text,q numeric,u text)
RETURNS numeric LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE spec inventory_demand_specs; replacement record;
BEGIN
  SELECT * INTO spec FROM inventory_demand_specs WHERE tenant_id=t AND store_id=s AND demand_id=d;
  IF NOT FOUND THEN RETURN NULL; END IF;
  IF p_sku=spec.sku THEN RETURN app.stock_metric_quantity(q,u,spec.unit); END IF;
  SELECT x.unit,x.equivalent_units INTO replacement FROM jsonb_to_recordset(spec.substitutions)
    AS x(sku text,unit text,equivalent_units numeric) WHERE x.sku=p_sku;
  IF NOT FOUND THEN RETURN NULL; END IF;
  RETURN trim_scale(app.stock_metric_quantity(q,u,replacement.unit)*replacement.equivalent_units);
END $$;
REVOKE ALL ON FUNCTION app.inventory_supply_equivalent(uuid,uuid,uuid,text,numeric,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_supply_equivalent(uuid,uuid,uuid,text,numeric,text) TO app;

CREATE OR REPLACE FUNCTION app.guard_inventory_order_allocation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE line jsonb; allocated manager_demand_allocations; reference text; equivalent numeric;
BEGIN
  reference:='inventory-order:'||NEW.proposal_id::text||':'||NEW.proposal_version::text||':'
    ||encode(sha256(convert_to(NEW.sku,'UTF8')),'hex');
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text||':'||reference,0));
  IF NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'inventory allocation requires its current writer' USING ERRCODE='42501';
  END IF;
  SELECT item INTO line FROM order_proposal_versions v,jsonb_array_elements(v.item_lines) item
    WHERE v.tenant_id=NEW.tenant_id AND v.store_id=NEW.store_id
      AND v.proposal_id=NEW.proposal_id AND v.version=NEW.proposal_version AND item->>'sku'=NEW.sku;
  equivalent:=app.inventory_supply_equivalent(NEW.tenant_id,NEW.store_id,NEW.demand_id,NEW.sku,NEW.ordered_quantity,NEW.unit);
  IF line IS NULL OR line->>'unit' IS DISTINCT FROM NEW.unit
    OR (line->>'quantity')::numeric IS DISTINCT FROM NEW.ordered_quantity
    OR equivalent IS NULL OR equivalent IS DISTINCT FROM NEW.canonical_quantity THEN
    RAISE EXCEPTION 'inventory allocation must match its immutable order line and equivalence' USING ERRCODE='23514';
  END IF;
  SELECT * INTO allocated FROM manager_demand_allocations a
    WHERE a.tenant_id=NEW.tenant_id AND a.store_id=NEW.store_id AND a.allocation_id=NEW.allocation_id;
  IF NOT FOUND OR allocated.demand_id<>NEW.demand_id OR allocated.source_ref<>reference
    OR allocated.quantity<>NEW.canonical_quantity OR allocated.available_at<>NEW.available_at THEN
    RAISE EXCEPTION 'inventory order uses the same conserved demand allocation' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_order_allocation_guard BEFORE INSERT ON inventory_order_allocations
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_order_allocation();
CREATE TRIGGER inventory_order_allocation_append_only BEFORE UPDATE OR DELETE ON inventory_order_allocations
  FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation();
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON inventory_order_allocations
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
ALTER TABLE inventory_order_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_order_allocations FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_order_allocation_read ON inventory_order_allocations FOR SELECT TO app
  USING(app.inventory_member_read(tenant_id,store_id));
CREATE POLICY inventory_order_allocation_write ON inventory_order_allocations FOR INSERT TO app
  WITH CHECK(app.manager_conversation_member(tenant_id,store_id));
GRANT SELECT,INSERT ON inventory_order_allocations TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON inventory_order_allocations FROM app;
REVOKE ALL ON FUNCTION app.guard_inventory_order_allocation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_inventory_order_allocation() TO app;
