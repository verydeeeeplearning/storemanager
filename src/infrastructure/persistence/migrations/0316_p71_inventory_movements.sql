-- R3-B / RT-05: a physical event and evidence of inclusion in a count are distinct facts.
CREATE OR REPLACE FUNCTION app.inventory_member_read(t uuid,s uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
  SELECT app.manager_conversation_member(t,s) OR (t=app.current_tenant_id()
    AND app.current_actor_role()='auditor'
    AND EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=t
      AND m.user_id=app.current_actor_id() AND m.role=app.current_actor_role()
      AND m.status='active'
      AND m.store_id=s))
$$;
REVOKE ALL ON FUNCTION app.inventory_member_read(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inventory_member_read(uuid,uuid) TO app;

CREATE TABLE inventory_stock_heads (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  revision bigint NOT NULL CHECK(revision>0),
  PRIMARY KEY(tenant_id,store_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id)
);
ALTER TABLE inventory_stock_heads ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_stock_heads FORCE ROW LEVEL SECURITY;
CREATE POLICY stock_head_read ON inventory_stock_heads FOR SELECT TO app
  USING(app.inventory_member_read(tenant_id,store_id));
-- The function owner also obeys FORCE RLS; app itself has no table write privilege.
CREATE POLICY stock_head_owner ON inventory_stock_heads FOR ALL TO PUBLIC
  USING(app.manager_conversation_member(tenant_id,store_id))
  WITH CHECK(app.manager_conversation_member(tenant_id,store_id));
GRANT SELECT ON inventory_stock_heads TO app;
REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON inventory_stock_heads FROM app;

CREATE OR REPLACE FUNCTION app.lock_inventory_stock(t uuid,s uuid) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT coalesce(app.inventory_member_read(t,s),false) THEN
    RAISE EXCEPTION 'inventory scope denied' USING ERRCODE='42501';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('inventory-stock:'||t::text||':'||s::text,0));
END $$;
REVOKE ALL ON FUNCTION app.lock_inventory_stock(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.lock_inventory_stock(uuid,uuid) TO app;

CREATE OR REPLACE FUNCTION app.advance_inventory_head(t uuid,s uuid) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE n bigint;
BEGIN
  IF t IS DISTINCT FROM app.current_tenant_id()
    OR NOT coalesce(app.manager_conversation_member(t,s),false) THEN
    RAISE EXCEPTION 'inventory writer scope denied' USING ERRCODE='42501';
  END IF;
  PERFORM app.lock_inventory_stock(t,s);
  INSERT INTO inventory_stock_heads(tenant_id,store_id,revision) VALUES(t,s,1)
    ON CONFLICT(tenant_id,store_id) DO UPDATE
      SET revision=inventory_stock_heads.revision+1 RETURNING revision INTO n;
  RETURN n;
END $$;
REVOKE ALL ON FUNCTION app.advance_inventory_head(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.advance_inventory_head(uuid,uuid) TO app;

CREATE TABLE inventory_movements (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  sku text NOT NULL CHECK(length(btrim(sku)) BETWEEN 1 AND 200),
  quantity numeric NOT NULL CHECK(quantity<>0 AND abs(quantity)<=1000000000000 AND scale(quantity)<=9
    AND quantity::text NOT IN ('NaN','Infinity','-Infinity')),
  unit text NOT NULL CHECK(length(btrim(unit)) BETWEEN 1 AND 30),
  kind text NOT NULL CHECK(kind IN ('receipt','sale','waste','adjustment')),
  evidence_basis text NOT NULL CHECK(evidence_basis IN ('manual','order_arrival')),
  conversion_version text NOT NULL DEFAULT 'metric-stock-v1' CHECK(conversion_version='metric-stock-v1'),
  occurred_at timestamptz NOT NULL,
  recorded_revision bigint NOT NULL CHECK(recorded_revision>0),
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 500),
  content_hash text NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(tenant_id,id),
  UNIQUE(tenant_id,idempotency_key),
  UNIQUE(tenant_id,store_id,sku,source_ref),
  UNIQUE(tenant_id,store_id,recorded_revision),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  CHECK(kind='adjustment' OR (kind='receipt' AND quantity>0)
    OR (kind IN ('sale','waste') AND quantity<0))
);
CREATE INDEX inventory_movement_sku_revision ON inventory_movements(tenant_id,store_id,sku,recorded_revision);
CREATE INDEX inventory_movement_sku_time ON inventory_movements(tenant_id,store_id,sku,occurred_at);
CREATE OR REPLACE FUNCTION app.stamp_inventory_movement() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NEW.occurred_at>clock_timestamp()+interval '30 seconds' THEN
    RAISE EXCEPTION 'inventory movement needs its current writer and occurred fact' USING ERRCODE='check_violation';
  END IF;
  IF (NEW.evidence_basis='manual' AND NEW.source_ref LIKE 'state:order_arrival_events:%')
    OR (NEW.evidence_basis='order_arrival' AND (NEW.kind<>'receipt' OR NOT EXISTS(
      SELECT 1 FROM order_arrival_events e, jsonb_array_elements(e.received_lines) line
      WHERE NEW.source_ref='state:order_arrival_events:'||e.id::text
        AND e.tenant_id=NEW.tenant_id AND e.store_id=NEW.store_id
        AND e.arrived_at=NEW.occurred_at AND e.created_by=NEW.created_by
        AND line->>'sku'=NEW.sku AND line->>'unit'=NEW.unit
        AND (line->>'quantity')::numeric=NEW.quantity))) THEN
    RAISE EXCEPTION 'stock arrival must match its persisted physical receipt' USING ERRCODE='check_violation';
  END IF;
  NEW.recorded_revision:=app.advance_inventory_head(NEW.tenant_id,NEW.store_id);
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.stamp_inventory_movement() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.stamp_inventory_movement() TO app;
CREATE TRIGGER inventory_movement_stamp BEFORE INSERT ON inventory_movements
  FOR EACH ROW EXECUTE FUNCTION app.stamp_inventory_movement();

ALTER TABLE inventory_snapshots ADD CONSTRAINT inventory_snapshots_tenant_id_id_store_id_key
  UNIQUE(tenant_id,id,store_id);
CREATE TABLE inventory_snapshot_coverage (
  snapshot_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  known_revision bigint NOT NULL CHECK(known_revision>=0),
  basis text NOT NULL CHECK(basis IN ('physical_count','explicit','unknown')),
  included_refs uuid[] NOT NULL DEFAULT '{}',
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  FOREIGN KEY(tenant_id,snapshot_id,store_id) REFERENCES inventory_snapshots(tenant_id,id,store_id)
);
CREATE OR REPLACE FUNCTION app.validate_inventory_snapshot_coverage() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE n bigint; matched integer; skus text[];
BEGIN
  PERFORM app.lock_inventory_stock(NEW.tenant_id,NEW.store_id);
  SELECT revision INTO n FROM inventory_stock_heads
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id;
  IF NEW.known_revision IS DISTINCT FROM coalesce(n,0)
    OR (NEW.basis<>'explicit' AND cardinality(NEW.included_refs)>0) THEN
    RAISE EXCEPTION 'inventory count must bind the current movement head' USING ERRCODE='check_violation';
  END IF;
  SELECT array_agg(line->>'sku') INTO skus FROM inventory_snapshots s,
    jsonb_array_elements(s.lines) line WHERE s.tenant_id=NEW.tenant_id
    AND s.store_id=NEW.store_id AND s.id=NEW.snapshot_id;
  SELECT count(DISTINCT id) INTO matched FROM inventory_movements
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND sku=ANY(skus)
    AND id=ANY(NEW.included_refs) AND recorded_revision<=NEW.known_revision;
  IF matched<>cardinality(NEW.included_refs) THEN
    RAISE EXCEPTION 'inventory inclusion references differ from count scope' USING ERRCODE='check_violation';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.validate_inventory_snapshot_coverage() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_inventory_snapshot_coverage() TO app;
CREATE TRIGGER inventory_snapshot_coverage_shape BEFORE INSERT ON inventory_snapshot_coverage
  FOR EACH ROW EXECUTE FUNCTION app.validate_inventory_snapshot_coverage();
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['inventory_movements','inventory_snapshot_coverage'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
    EXECUTE format('CREATE POLICY stock_read ON %I FOR SELECT TO app USING(app.inventory_member_read(tenant_id,store_id))',t);
    EXECUTE format('CREATE POLICY stock_write ON %I FOR INSERT TO app WITH CHECK(app.manager_conversation_member(tenant_id,store_id))',t);
    EXECUTE format('CREATE TRIGGER stock_append_only BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation()',t);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO app',t);
    EXECUTE format('REVOKE UPDATE,DELETE,TRUNCATE ON %I FROM app',t);
  END LOOP;
END $$;
