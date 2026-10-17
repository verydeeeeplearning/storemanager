-- Physical stock holds are distinct from prospective/UNKNOWN supplier allocations.
CREATE TABLE inventory_reservations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  sku text NOT NULL CHECK(length(btrim(sku)) BETWEEN 1 AND 200),
  quantity numeric NOT NULL CHECK(quantity>0 AND quantity<=1000000000000 AND scale(quantity)<=9),
  unit text NOT NULL CHECK(length(btrim(unit)) BETWEEN 1 AND 30),
  expires_at timestamptz NOT NULL,
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 500),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  content_hash text NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$'),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  recorded_revision bigint NOT NULL CHECK(recorded_revision>0),
  UNIQUE(tenant_id,id,store_id),
  UNIQUE(tenant_id,idempotency_key),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  CHECK(expires_at>created_at AND expires_at<=created_at+interval '14 days')
);
CREATE INDEX inventory_reservations_active_sku ON inventory_reservations(tenant_id,store_id,sku,expires_at);
CREATE INDEX inventory_reservations_source ON inventory_reservations(tenant_id,store_id,sku,source_ref);

CREATE TABLE inventory_reservation_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  reservation_id uuid NOT NULL,
  sku text NOT NULL,
  kind text NOT NULL CHECK(kind IN ('consume','release')),
  input_quantity numeric NOT NULL CHECK(input_quantity>0 AND input_quantity<=1000000000000
    AND scale(input_quantity)<=CASE WHEN kind='release' THEN 12 ELSE 9 END),
  input_unit text NOT NULL CHECK(length(btrim(input_unit)) BETWEEN 1 AND 30),
  quantity numeric NOT NULL CHECK(quantity>0 AND quantity<=100000000000000000000 AND scale(quantity)<=12),
  allocated_quantity numeric NOT NULL CHECK(allocated_quantity>=0 AND allocated_quantity<=quantity),
  unallocated_quantity numeric NOT NULL CHECK(unallocated_quantity>=0 AND allocated_quantity+unallocated_quantity=quantity),
  occurred_at timestamptz NOT NULL,
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 500),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  content_hash text NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$'),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  recorded_revision bigint NOT NULL CHECK(recorded_revision>0),
  UNIQUE(tenant_id,id),
  UNIQUE(tenant_id,idempotency_key),
  UNIQUE(tenant_id,store_id,sku,kind,source_ref),
  FOREIGN KEY(tenant_id,reservation_id,store_id) REFERENCES inventory_reservations(tenant_id,id,store_id)
);
CREATE INDEX inventory_reservation_events_parent ON inventory_reservation_events(tenant_id,reservation_id);

CREATE OR REPLACE FUNCTION app.stock_metric_quantity(q numeric,source_unit text,target_unit text)
RETURNS numeric LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,public,app AS $$
  SELECT trim_scale(CASE WHEN source_unit=target_unit THEN q
    WHEN lower(source_unit) IN ('g','kg') AND lower(target_unit) IN ('g','kg')
      THEN q*CASE lower(source_unit) WHEN 'kg' THEN 1000 ELSE 1 END
        /CASE lower(target_unit) WHEN 'kg' THEN 1000 ELSE 1 END
    WHEN lower(source_unit) IN ('ml','l') AND lower(target_unit) IN ('ml','l')
      THEN q*CASE lower(source_unit) WHEN 'l' THEN 1000 ELSE 1 END
        /CASE lower(target_unit) WHEN 'l' THEN 1000 ELSE 1 END
    ELSE NULL END)
$$;
REVOKE ALL ON FUNCTION app.stock_metric_quantity(numeric,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.stock_metric_quantity(numeric,text,text) TO app;

-- The write guard repeats the domain conservation rule under the same stock lock.
-- A missing/ambiguous/stale count is unavailable, never zero capacity.
CREATE OR REPLACE FUNCTION app.stock_reservation_capacity(t uuid,s uuid,p_sku text)
RETURNS TABLE(on_hand numeric,reserved numeric,available numeric,unit text,snapshot_id uuid)
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE c record; m record; h record; delta numeric; seen integer:=0;
  v_now timestamptz:=clock_timestamp(); max_hours integer;
BEGIN
  SELECT snap.id,snap.observed_at,cov.known_revision,cov.basis,cov.included_refs,e.line
    INTO c FROM inventory_snapshots snap
    CROSS JOIN LATERAL jsonb_array_elements(snap.lines) AS e(line)
    LEFT JOIN inventory_snapshot_coverage cov ON cov.tenant_id=snap.tenant_id
      AND cov.store_id=snap.store_id AND cov.snapshot_id=snap.id
    WHERE snap.tenant_id=t AND snap.store_id=s AND e.line->>'sku'=p_sku
    ORDER BY snap.observed_at DESC,snap.created_at DESC,snap.id DESC LIMIT 1;
  IF NOT FOUND THEN RETURN; END IF;
  snapshot_id:=c.id; unit:=c.line->>'unit'; reserved:=0; available:=NULL;
  IF c.basis IS NULL OR c.basis='unknown' OR c.observed_at>v_now THEN RETURN NEXT; RETURN; END IF;
  SELECT p.freshness_max_hours INTO max_hours FROM inventory_policies p
    WHERE p.tenant_id=t AND p.store_id=s AND p.sku=p_sku ORDER BY p.version DESC LIMIT 1;
  IF c.observed_at+make_interval(hours=>coalesce(max_hours,24))<v_now THEN RETURN NEXT; RETURN; END IF;
  on_hand:=(c.line->>'quantity')::numeric;
  IF on_hand IS NULL OR on_hand::text IN ('NaN','Infinity','-Infinity') OR on_hand<0
    OR on_hand>1000000000000 OR scale(trim_scale(on_hand))>9 THEN
    on_hand:=NULL; RETURN NEXT; RETURN;
  END IF;
  FOR m IN SELECT * FROM inventory_movements im WHERE im.tenant_id=t AND im.store_id=s
      AND im.sku=p_sku AND NOT(c.basis='physical_count'
        AND im.recorded_revision<=c.known_revision AND im.occurred_at<=c.observed_at)
      ORDER BY im.recorded_revision LIMIT 10001 LOOP
    seen:=seen+1;
    IF seen>10000 THEN on_hand:=NULL; RETURN NEXT; RETURN; END IF;
    IF m.recorded_revision<=c.known_revision AND c.basis='explicit' AND m.id=ANY(c.included_refs) THEN CONTINUE; END IF;
    IF m.occurred_at<=c.observed_at AND m.recorded_revision>c.known_revision THEN
      on_hand:=NULL; RETURN NEXT; RETURN;
    END IF;
    delta:=app.stock_metric_quantity(m.quantity,m.unit,unit);
    IF delta IS NULL THEN on_hand:=NULL; RETURN NEXT; RETURN; END IF;
    on_hand:=on_hand+delta;
  END LOOP;
  FOR h IN SELECT r.unit AS held_unit,r.quantity-coalesce(sum(e.allocated_quantity),0) AS remaining
      FROM inventory_reservations r LEFT JOIN inventory_reservation_events e
        ON e.tenant_id=r.tenant_id AND e.reservation_id=r.id
      WHERE r.tenant_id=t AND r.store_id=s AND r.sku=p_sku
        AND r.created_at<=v_now AND r.expires_at>v_now GROUP BY r.id LOOP
    IF h.remaining<=0 THEN CONTINUE; END IF;
    delta:=app.stock_metric_quantity(h.remaining,h.held_unit,unit);
    IF delta IS NULL THEN reserved:=NULL; RETURN NEXT; RETURN; END IF;
    reserved:=reserved+delta;
  END LOOP;
  IF on_hand>=reserved AND on_hand>=0 THEN available:=on_hand-reserved; END IF;
  RETURN NEXT;
END $$;
REVOKE ALL ON FUNCTION app.stock_reservation_capacity(uuid,uuid,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.stock_reservation_capacity(uuid,uuid,text) TO app;

CREATE OR REPLACE FUNCTION app.guard_inventory_reservation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE b record; requested numeric;
BEGIN
  PERFORM app.lock_inventory_stock(NEW.tenant_id,NEW.store_id);
  IF NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'stock hold requires its current writer' USING ERRCODE='42501';
  END IF;
  NEW.created_at:=clock_timestamp();
  IF EXISTS(SELECT 1 FROM inventory_reservations r
      WHERE r.tenant_id=NEW.tenant_id AND r.store_id=NEW.store_id AND r.sku=NEW.sku
        AND r.source_ref=NEW.source_ref AND r.expires_at>NEW.created_at
        AND r.quantity>(SELECT coalesce(sum(e.allocated_quantity),0)
          FROM inventory_reservation_events e WHERE e.tenant_id=r.tenant_id AND e.reservation_id=r.id)) THEN
    RAISE EXCEPTION 'source already has an active stock hold' USING ERRCODE='unique_violation';
  END IF;
  SELECT * INTO b FROM app.stock_reservation_capacity(NEW.tenant_id,NEW.store_id,NEW.sku);
  IF NOT FOUND OR b.available IS NULL THEN
    RAISE EXCEPTION 'stock hold needs known current physical capacity' USING ERRCODE='check_violation';
  END IF;
  requested:=app.stock_metric_quantity(NEW.quantity,NEW.unit,b.unit);
  IF requested IS NULL OR requested>b.available THEN
    RAISE EXCEPTION 'stock hold exceeds available capacity' USING ERRCODE='check_violation';
  END IF;
  NEW.recorded_revision:=app.advance_inventory_head(NEW.tenant_id,NEW.store_id);
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_reservation_capacity BEFORE INSERT ON inventory_reservations
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_reservation();

CREATE OR REPLACE FUNCTION app.guard_inventory_reservation_event() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE p inventory_reservations; remaining numeric;
BEGIN
  PERFORM app.lock_inventory_stock(NEW.tenant_id,NEW.store_id);
  SELECT * INTO p FROM inventory_reservations r WHERE r.tenant_id=NEW.tenant_id
    AND r.store_id=NEW.store_id AND r.id=NEW.reservation_id;
  IF NOT FOUND OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'stock hold event requires its current writer and reservation' USING ERRCODE='42501';
  END IF;
  IF NEW.occurred_at<p.created_at OR NEW.occurred_at>clock_timestamp() THEN
    RAISE EXCEPTION 'stock hold event must be an occurred fact' USING ERRCODE='check_violation';
  END IF;
  NEW.sku:=p.sku;
  NEW.quantity:=app.stock_metric_quantity(NEW.input_quantity,NEW.input_unit,p.unit);
  IF NEW.quantity IS NULL THEN RAISE EXCEPTION 'stock hold unit is not convertible' USING ERRCODE='check_violation'; END IF;
  SELECT p.quantity-coalesce(sum(e.allocated_quantity),0) INTO remaining
    FROM inventory_reservation_events e WHERE e.tenant_id=p.tenant_id AND e.reservation_id=p.id;
  IF NEW.kind='release' THEN
    IF NEW.quantity>remaining THEN RAISE EXCEPTION 'stock release exceeds remaining hold' USING ERRCODE='check_violation'; END IF;
    NEW.allocated_quantity:=NEW.quantity;
  ELSE
    NEW.allocated_quantity:=CASE WHEN NEW.occurred_at<p.expires_at THEN least(NEW.quantity,remaining) ELSE 0 END;
  END IF;
  NEW.unallocated_quantity:=NEW.quantity-NEW.allocated_quantity;
  NEW.recorded_revision:=app.advance_inventory_head(NEW.tenant_id,NEW.store_id);
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_reservation_event_guard BEFORE INSERT ON inventory_reservation_events
  FOR EACH ROW EXECUTE FUNCTION app.guard_inventory_reservation_event();

ALTER TABLE inventory_movements DROP CONSTRAINT inventory_movements_evidence_basis_check;
ALTER TABLE inventory_movements ADD CONSTRAINT inventory_movements_evidence_basis_check
  CHECK(evidence_basis IN ('manual','order_arrival','reservation_consumption'));
CREATE OR REPLACE FUNCTION app.stamp_inventory_movement() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.created_by IS DISTINCT FROM app.current_actor_id() OR NEW.occurred_at>clock_timestamp()+interval '30 seconds' THEN
    RAISE EXCEPTION 'inventory movement needs its current writer and occurred fact' USING ERRCODE='check_violation';
  END IF;
  IF (NEW.evidence_basis='manual' AND (NEW.source_ref LIKE 'state:order_arrival_events:%'
      OR NEW.source_ref LIKE 'state:inventory_reservation_events:%'))
    OR (NEW.evidence_basis='order_arrival' AND (NEW.kind<>'receipt' OR NOT EXISTS(
      SELECT 1 FROM order_arrival_events e,jsonb_array_elements(e.received_lines) line
      WHERE NEW.source_ref='state:order_arrival_events:'||e.id::text AND e.tenant_id=NEW.tenant_id
        AND e.store_id=NEW.store_id AND e.arrived_at=NEW.occurred_at AND e.created_by=NEW.created_by
        AND line->>'sku'=NEW.sku AND line->>'unit'=NEW.unit AND (line->>'quantity')::numeric=NEW.quantity)))
    OR (NEW.evidence_basis='reservation_consumption' AND (NEW.kind<>'sale' OR NOT EXISTS(
      SELECT 1 FROM inventory_reservation_events e WHERE e.tenant_id=NEW.tenant_id AND e.store_id=NEW.store_id
        AND NEW.source_ref='state:inventory_reservation_events:'||e.id::text AND e.kind='consume'
        AND e.sku=NEW.sku AND e.input_unit=NEW.unit AND -e.input_quantity=NEW.quantity
        AND e.occurred_at=NEW.occurred_at AND e.created_by=NEW.created_by))) THEN
    RAISE EXCEPTION 'stock movement must match its persisted physical source' USING ERRCODE='check_violation';
  END IF;
  NEW.recorded_revision:=app.advance_inventory_head(NEW.tenant_id,NEW.store_id);
  RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION app.require_stock_consumption_movement() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM inventory_movements m WHERE m.tenant_id=NEW.tenant_id AND m.store_id=NEW.store_id
      AND m.source_ref='state:inventory_reservation_events:'||NEW.id::text
      AND m.evidence_basis='reservation_consumption' AND m.sku=NEW.sku
      AND m.quantity=-NEW.input_quantity AND m.unit=NEW.input_unit AND m.occurred_at=NEW.occurred_at) THEN
    RAISE EXCEPTION 'stock consumption and its physical movement commit together' USING ERRCODE='check_violation';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER inventory_consumption_movement AFTER INSERT ON inventory_reservation_events
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.kind='consume')
  EXECUTE FUNCTION app.require_stock_consumption_movement();

DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['inventory_reservations','inventory_reservation_events'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
    EXECUTE format('CREATE POLICY reservation_read ON %I FOR SELECT TO app USING(app.inventory_member_read(tenant_id,store_id))',t);
    EXECUTE format('CREATE POLICY reservation_write ON %I FOR INSERT TO app WITH CHECK(app.manager_conversation_member(tenant_id,store_id))',t);
    EXECUTE format('CREATE TRIGGER reservation_append_only BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation()',t);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO app',t);
    EXECUTE format('REVOKE UPDATE,DELETE,TRUNCATE ON %I FROM app',t);
  END LOOP;
END $$;
REVOKE ALL ON FUNCTION app.guard_inventory_reservation(),app.guard_inventory_reservation_event(),app.require_stock_consumption_movement() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_inventory_reservation(),app.guard_inventory_reservation_event(),app.require_stock_consumption_movement() TO app;
