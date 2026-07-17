-- PLAN_40D F05-P2: immutable, idempotent margin snapshots and exceptions.
-- GET /v1/finance/margins never writes these tables; only the explicit R2/A0
-- observation boundary may append deterministic MON-02 evidence.

CREATE TABLE margin_snapshots (
  id uuid NOT NULL,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  business_date date NOT NULL,
  recipe_watermark text NOT NULL CHECK (btrim(recipe_watermark) <> ''),
  sales_watermark text NOT NULL CHECK (btrim(sales_watermark) <> ''),
  menu_lines jsonb NOT NULL CHECK (jsonb_typeof(menu_lines) = 'array'),
  total_sales_krw bigint NULL CHECK (total_sales_krw IS NULL OR total_sales_krw >= 0),
  total_direct_cost_krw bigint NULL
    CHECK (total_direct_cost_krw IS NULL OR total_direct_cost_krw >= 0),
  direct_cost_margin_krw bigint NULL,
  direct_cost_margin_rate numeric(12,6) NULL,
  exclusions text[] NOT NULL,
  confidence numeric(6,5) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  ruleset_version text NOT NULL CHECK (
    ruleset_version ~ '^f05[.][A-Za-z0-9._-]+$'
  ),
  data_source_mode text NOT NULL CHECK (data_source_mode IN (
    'LIVE','USER_INPUT','CSV','MANUAL_ATTESTATION','MIXED'
  )),
  calculation_status text NOT NULL CHECK (
    calculation_status IN ('complete','partial','blocked')
  ),
  observed_at timestamptz NOT NULL,
  request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (
    char_length(idempotency_key) BETWEEN 8 AND 200
    AND idempotency_key !~ '[[:cntrl:]]'
  ),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_role text NOT NULL CHECK (created_role IN ('owner','hq_admin','store_manager')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  UNIQUE (tenant_id, id, store_id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (array_position(exclusions, NULL) IS NULL),
  CHECK (
    (calculation_status = 'blocked' AND total_sales_krw IS NULL
      AND total_direct_cost_krw IS NULL AND direct_cost_margin_krw IS NULL
      AND direct_cost_margin_rate IS NULL)
    OR
    (calculation_status <> 'blocked' AND total_sales_krw IS NOT NULL
      AND total_direct_cost_krw IS NOT NULL AND direct_cost_margin_krw IS NOT NULL
      AND direct_cost_margin_rate IS NOT NULL)
  )
);
CREATE INDEX margin_snapshots_store_date_idx
  ON margin_snapshots (tenant_id, store_id, business_date DESC, observed_at DESC);

CREATE TABLE margin_exceptions (
  id uuid NOT NULL,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  snapshot_id uuid NOT NULL,
  type text NOT NULL CHECK (type IN (
    'cost_jump','negative_margin','low_margin','missing_recipe','sales_anomaly','stale_input'
  )),
  subject_ref text NOT NULL CHECK (btrim(subject_ref) <> ''),
  observed_value jsonb NOT NULL CHECK (jsonb_typeof(observed_value) = 'object'),
  baseline jsonb NOT NULL CHECK (jsonb_typeof(baseline) = 'object'),
  evidence_refs text[] NOT NULL,
  state text NOT NULL DEFAULT 'open' CHECK (state = 'open'),
  severity text NOT NULL CHECK (severity IN ('attention','urgent')),
  high_impact boolean NOT NULL,
  exception_fingerprint text NOT NULL CHECK (exception_fingerprint ~ '^[0-9a-f]{64}$'),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id),
  UNIQUE (tenant_id, snapshot_id, exception_fingerprint),
  UNIQUE (tenant_id, id, store_id),
  FOREIGN KEY (tenant_id, snapshot_id, store_id) REFERENCES margin_snapshots(tenant_id, id, store_id),
  CHECK (array_position(evidence_refs, NULL) IS NULL)
);
CREATE INDEX margin_exceptions_open_store_idx
  ON margin_exceptions (tenant_id, store_id, high_impact, type, created_at DESC);

CREATE OR REPLACE FUNCTION app.validate_margin_observation_insert()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
DECLARE observation jsonb;
BEGIN
  IF session_user <> 'app' THEN
    RETURN NEW;
  END IF;
  observation := to_jsonb(NEW);
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
     OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
     OR (TG_TABLE_NAME = 'margin_snapshots' AND (
       (observation ->> 'created_role') IS DISTINCT FROM app.current_actor_role()
       OR app.current_actor_role() NOT IN ('owner','hq_admin','store_manager')
       OR NOT EXISTS (
         SELECT 1 FROM tenant_memberships membership
         WHERE membership.tenant_id=NEW.tenant_id
           AND membership.user_id=app.current_actor_id()
           AND membership.role=app.current_actor_role()
           AND membership.status='active'
           AND (
             membership.store_id=NEW.store_id
             OR (membership.store_id IS NULL AND membership.role='hq_admin')
           )
       )
     ))
     OR (TG_TABLE_NAME = 'margin_exceptions' AND NOT EXISTS (
       SELECT 1 FROM margin_snapshots snapshot
       WHERE snapshot.tenant_id=NEW.tenant_id
         AND snapshot.id=(observation ->> 'snapshot_id')::uuid
         AND snapshot.store_id=NEW.store_id
     ))
  THEN
    RAISE EXCEPTION 'margin observation requires scoped manager membership and parent evidence'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER validate_margin_snapshot_insert
  BEFORE INSERT ON margin_snapshots
  FOR EACH ROW EXECUTE FUNCTION app.validate_margin_observation_insert();
CREATE TRIGGER validate_margin_exception_insert
  BEFORE INSERT ON margin_exceptions
  FOR EACH ROW EXECUTE FUNCTION app.validate_margin_observation_insert();

CREATE OR REPLACE FUNCTION app.reject_margin_observation_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'margin observations are append-only' USING ERRCODE='42501';
END
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['margin_snapshots','margin_exceptions'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id=app.current_tenant_id()) '
      'WITH CHECK (tenant_id=app.current_tenant_id())', t
    );
    EXECUTE format(
      'CREATE TRIGGER margin_observation_append_only BEFORE UPDATE OR DELETE ON %I '
      'FOR EACH ROW EXECUTE FUNCTION app.reject_margin_observation_mutation()', t
    );
  END LOOP;
END
$$;

GRANT SELECT,INSERT ON margin_snapshots,margin_exceptions TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON margin_snapshots,margin_exceptions FROM app;
REVOKE ALL ON FUNCTION app.validate_margin_observation_insert() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.reject_margin_observation_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_margin_observation_insert(),
  app.reject_margin_observation_mutation() TO app;
