-- PLAN_40 WP6-B / F07: local inventory evidence and proposal-only manual tracking.
-- No supplier adapter, outbox job, provider order id, or provider receipt is represented here.

ALTER TABLE orders
  ADD CONSTRAINT orders_tenant_id_id_store_id_key
  UNIQUE (tenant_id, id, store_id);

CREATE TABLE inventory_policies (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  sku text NOT NULL CHECK (btrim(sku) <> ''),
  version integer NOT NULL CHECK (version > 0),
  unit text NOT NULL CHECK (btrim(unit) <> ''),
  target_cover_days integer NOT NULL CHECK (target_cover_days >= 0),
  safety_stock_units integer NOT NULL CHECK (safety_stock_units >= 0),
  lead_time_days integer NOT NULL CHECK (lead_time_days >= 0),
  pack_size integer NOT NULL CHECK (pack_size > 0),
  min_order_qty integer NOT NULL CHECK (min_order_qty >= 0),
  supplier_id text NOT NULL CHECK (btrim(supplier_id) <> ''),
  freshness_max_hours integer NOT NULL DEFAULT 24 CHECK (freshness_max_hours > 0),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, sku, version),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);
CREATE INDEX inventory_policies_latest_idx
  ON inventory_policies (tenant_id, store_id, sku, version DESC);

CREATE TABLE inventory_snapshots (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  observed_at timestamptz NOT NULL,
  source_mode text NOT NULL CHECK (source_mode IN ('USER_INPUT','CSV')),
  source_watermark text NOT NULL CHECK (btrim(source_watermark) <> ''),
  lines jsonb NOT NULL CHECK (
    jsonb_typeof(lines) = 'array' AND jsonb_array_length(lines) > 0
  ),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, source_watermark),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);
CREATE INDEX inventory_snapshots_latest_idx
  ON inventory_snapshots (tenant_id, store_id, observed_at DESC, created_at DESC);

CREATE TABLE order_proposal_versions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  proposal_id uuid NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  supplier_id text NOT NULL CHECK (btrim(supplier_id) <> ''),
  item_lines jsonb NOT NULL CHECK (
    jsonb_typeof(item_lines) = 'array' AND jsonb_array_length(item_lines) > 0
  ),
  expected_cost_krw bigint NOT NULL CHECK (expected_cost_krw >= 0),
  policy_versions jsonb NOT NULL CHECK (jsonb_typeof(policy_versions) = 'object'),
  inventory_watermark text NOT NULL CHECK (btrim(inventory_watermark) <> ''),
  demand_watermark text NOT NULL CHECK (btrim(demand_watermark) <> ''),
  warnings text[] NOT NULL DEFAULT '{}',
  delivery_evidence_level text NOT NULL DEFAULT 'LOCAL_INTEGRATED'
    CHECK (delivery_evidence_level = 'LOCAL_INTEGRATED'),
  data_source_mode text NOT NULL CHECK (data_source_mode IN ('USER_INPUT','CSV','MIXED')),
  effect_capability text NOT NULL DEFAULT 'PROPOSAL_ONLY'
    CHECK (effect_capability = 'PROPOSAL_ONLY'),
  actual_order_contract text NOT NULL DEFAULT 'A2'
    CHECK (actual_order_contract = 'A2'),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, proposal_id, version),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, proposal_id, store_id)
    REFERENCES orders(tenant_id, id, store_id),
  CHECK (array_position(warnings, NULL) IS NULL)
);
CREATE INDEX order_proposal_versions_latest_idx
  ON order_proposal_versions (tenant_id, store_id, proposal_id, version DESC);

CREATE TABLE order_proposal_exports (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  proposal_id uuid NOT NULL,
  proposal_version integer NOT NULL CHECK (proposal_version > 0),
  format text NOT NULL CHECK (format IN ('csv','text')),
  artifact_content text NOT NULL CHECK (btrim(artifact_content) <> ''),
  artifact_hash text NOT NULL CHECK (artifact_hash ~ '^[0-9a-f]{64}$'),
  external_order_performed boolean NOT NULL DEFAULT false
    CHECK (external_order_performed = false),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id, proposal_id, proposal_version)
    REFERENCES order_proposal_versions(tenant_id, store_id, proposal_id, version)
);

CREATE TABLE manual_order_attestations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  proposal_id uuid NOT NULL,
  proposal_version integer NOT NULL CHECK (proposal_version > 0),
  ordered_at timestamptz NOT NULL,
  reference text NOT NULL CHECK (btrim(reference) <> ''),
  edited_lines jsonb NOT NULL CHECK (jsonb_typeof(edited_lines) = 'array'),
  expected_arrival timestamptz NULL,
  manual boolean NOT NULL DEFAULT true CHECK (manual = true),
  provider_receipt boolean NOT NULL DEFAULT false CHECK (provider_receipt = false),
  status_basis text NOT NULL DEFAULT 'manual_attestation'
    CHECK (status_basis = 'manual_attestation'),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id, proposal_id, proposal_version)
    REFERENCES order_proposal_versions(tenant_id, store_id, proposal_id, version)
);

CREATE TABLE order_arrival_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  proposal_id uuid NOT NULL,
  proposal_version integer NOT NULL CHECK (proposal_version > 0),
  event_type text NOT NULL CHECK (event_type IN ('received','partial','discrepancy')),
  arrived_at timestamptz NOT NULL,
  received_lines jsonb NOT NULL CHECK (
    jsonb_typeof(received_lines) = 'array' AND jsonb_array_length(received_lines) > 0
  ),
  evidence_ref text NOT NULL CHECK (btrim(evidence_ref) <> ''),
  source_mode text NOT NULL DEFAULT 'MANUAL_ATTESTATION'
    CHECK (source_mode = 'MANUAL_ATTESTATION'),
  provider_receipt boolean NOT NULL DEFAULT false CHECK (provider_receipt = false),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id, proposal_id, proposal_version)
    REFERENCES order_proposal_versions(tenant_id, store_id, proposal_id, version)
);

CREATE OR REPLACE FUNCTION app.reject_f07_evidence_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'F07 policy, proposal, and manual evidence are append-only'
    USING ERRCODE='42501';
END
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'inventory_policies','inventory_snapshots','order_proposal_versions',
    'order_proposal_exports','manual_order_attestations','order_arrival_events'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
    EXECUTE format(
      'CREATE TRIGGER f07_append_only BEFORE UPDATE OR DELETE ON %I '
      'FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation()', t
    );
  END LOOP;
END
$$;

GRANT SELECT,INSERT ON inventory_policies,inventory_snapshots,order_proposal_versions,
  order_proposal_exports,manual_order_attestations,order_arrival_events TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON inventory_policies,inventory_snapshots,
  order_proposal_versions,order_proposal_exports,manual_order_attestations,
  order_arrival_events FROM app;
REVOKE ALL ON FUNCTION app.reject_f07_evidence_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.reject_f07_evidence_mutation() TO app;
