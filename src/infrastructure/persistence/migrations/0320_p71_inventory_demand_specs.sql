-- SKU/unit/substitution identity extends the existing RT-02 demand ledger.
ALTER TABLE manager_demands ADD CONSTRAINT manager_demands_store_identity
  UNIQUE(tenant_id,demand_id,store_id);

CREATE TABLE inventory_demand_specs (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  sku text NOT NULL CHECK(length(btrim(sku)) BETWEEN 1 AND 200),
  unit text NOT NULL CHECK(length(btrim(unit)) BETWEEN 1 AND 30),
  substitutions jsonb NOT NULL DEFAULT '[]' CHECK(jsonb_typeof(substitutions)='array'),
  conversion_version text NOT NULL DEFAULT 'metric-stock-v1' CHECK(conversion_version='metric-stock-v1'),
  content_hash text NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,demand_id),
  FOREIGN KEY(tenant_id,demand_id,store_id) REFERENCES manager_demands(tenant_id,demand_id,store_id)
);
CREATE INDEX inventory_demand_specs_sku ON inventory_demand_specs(tenant_id,store_id,sku);

CREATE OR REPLACE FUNCTION app.guard_inventory_demand_spec() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE n integer; distinct_skus integer; bad integer;
BEGIN
  IF NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NOT EXISTS(SELECT 1 FROM manager_demands d WHERE d.tenant_id=NEW.tenant_id
      AND d.store_id=NEW.store_id AND d.demand_id=NEW.demand_id AND d.kind='inventory') THEN
    RAISE EXCEPTION 'inventory specification requires its current writer and inventory demand' USING ERRCODE='42501';
  END IF;
  SELECT count(*),count(DISTINCT s.sku),count(*) FILTER(WHERE
    s.sku IS NULL OR length(btrim(s.sku)) NOT BETWEEN 1 AND 200 OR s.sku=NEW.sku
    OR s.unit IS NULL OR length(btrim(s.unit)) NOT BETWEEN 1 AND 30
    OR s.equivalent_units IS NULL OR s.equivalent_units::text IN ('NaN','Infinity','-Infinity')
    OR s.equivalent_units<=0 OR s.equivalent_units>1000000
    OR scale(trim_scale(s.equivalent_units))>9)
    INTO n,distinct_skus,bad FROM jsonb_to_recordset(NEW.substitutions)
    AS s(sku text,unit text,equivalent_units numeric);
  IF n>20 OR n<>distinct_skus OR bad<>0 THEN
    RAISE EXCEPTION 'inventory substitutes require distinct items and exact declared equivalence' USING ERRCODE='check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_demand_spec_guard BEFORE INSERT ON inventory_demand_specs
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_demand_spec();
CREATE TRIGGER inventory_demand_spec_append_only BEFORE UPDATE OR DELETE ON inventory_demand_specs
  FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation();
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON inventory_demand_specs
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
ALTER TABLE inventory_demand_specs ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_demand_specs FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_demand_spec_read ON inventory_demand_specs FOR SELECT TO app
  USING(app.inventory_member_read(tenant_id,store_id));
CREATE POLICY inventory_demand_spec_write ON inventory_demand_specs FOR INSERT TO app
  WITH CHECK(app.manager_conversation_member(tenant_id,store_id));
GRANT SELECT,INSERT ON inventory_demand_specs TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON inventory_demand_specs FROM app;
REVOKE ALL ON FUNCTION app.guard_inventory_demand_spec() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_inventory_demand_spec() TO app;
CREATE POLICY inventory_demand_audit_read ON manager_demands FOR SELECT TO app
  USING(kind='inventory' AND app.inventory_member_read(tenant_id,store_id));
CREATE POLICY inventory_allocation_audit_read ON manager_demand_allocations FOR SELECT TO app
  USING(app.inventory_member_read(tenant_id,store_id) AND EXISTS(SELECT 1 FROM manager_demands d
    WHERE d.tenant_id=manager_demand_allocations.tenant_id
      AND d.demand_id=manager_demand_allocations.demand_id AND d.kind='inventory'));
