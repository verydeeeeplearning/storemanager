-- Delivery evidence is append-only. It neither accepts nor cancels source quantity.
CREATE TABLE inventory_delivery_promises (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  demand_id uuid NOT NULL,
  allocation_id uuid NOT NULL,
  expected_arrival timestamptz CHECK(expected_arrival IS NULL OR isfinite(expected_arrival)),
  occurred_at timestamptz NOT NULL CHECK(isfinite(occurred_at)),
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 500),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  content_hash text NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
  evidence_basis text NOT NULL DEFAULT 'manual' CHECK(evidence_basis='manual'),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(tenant_id,id),
  UNIQUE(tenant_id,idempotency_key),
  UNIQUE(tenant_id,allocation_id,source_ref),
  FOREIGN KEY(tenant_id,allocation_id) REFERENCES inventory_order_allocations(tenant_id,allocation_id),
  FOREIGN KEY(tenant_id,demand_id) REFERENCES inventory_demand_specs(tenant_id,demand_id)
);
CREATE INDEX inventory_delivery_promise_latest ON inventory_delivery_promises
  (tenant_id,store_id,allocation_id,occurred_at DESC,created_at DESC,id DESC);

CREATE OR REPLACE FUNCTION app.guard_inventory_delivery_promise() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE b inventory_order_allocations; ordered timestamptz;
BEGIN
  PERFORM app.lock_inventory_stock(NEW.tenant_id,NEW.store_id);
  SELECT * INTO b FROM inventory_order_allocations
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id
      AND demand_id=NEW.demand_id AND allocation_id=NEW.allocation_id;
  IF NOT FOUND OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'delivery promise requires its bound source and current writer' USING ERRCODE='42501';
  END IF;
  SELECT m.ordered_at INTO ordered FROM manual_order_attestations m
    WHERE m.tenant_id=b.tenant_id AND m.store_id=b.store_id
      AND m.proposal_id=b.proposal_id AND m.proposal_version=b.proposal_version;
  IF NOT FOUND OR NEW.occurred_at<ordered OR NEW.occurred_at>clock_timestamp() THEN
    RAISE EXCEPTION 'delivery promise requires an actual order and occurred evidence' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_delivery_promise_guard BEFORE INSERT ON inventory_delivery_promises
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_delivery_promise();
CREATE TRIGGER inventory_delivery_promise_append_only BEFORE UPDATE OR DELETE ON inventory_delivery_promises
  FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation();
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON inventory_delivery_promises
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
ALTER TABLE inventory_delivery_promises ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_delivery_promises FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_delivery_promise_read ON inventory_delivery_promises FOR SELECT TO app
  USING(app.inventory_member_read(tenant_id,store_id));
CREATE POLICY inventory_delivery_promise_write ON inventory_delivery_promises FOR INSERT TO app
  WITH CHECK(app.manager_conversation_member(tenant_id,store_id));
GRANT SELECT,INSERT ON inventory_delivery_promises TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON inventory_delivery_promises FROM app;

-- A row with NULL arrival is an explicit unknown, distinct from no update row.
CREATE OR REPLACE FUNCTION app.current_inventory_delivery_promise(t uuid,s uuid,a_id uuid)
RETURNS TABLE(id uuid,expected_arrival timestamptz,occurred_at timestamptz,source_ref text)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  SELECT p.id,p.expected_arrival,p.occurred_at,p.source_ref FROM inventory_delivery_promises p
  WHERE p.tenant_id=t AND p.store_id=s AND p.allocation_id=a_id
  ORDER BY p.occurred_at DESC,p.created_at DESC,p.id DESC LIMIT 1
$$;
REVOKE ALL ON FUNCTION app.guard_inventory_delivery_promise(),
  app.current_inventory_delivery_promise(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_inventory_delivery_promise(),
  app.current_inventory_delivery_promise(uuid,uuid,uuid) TO app;
