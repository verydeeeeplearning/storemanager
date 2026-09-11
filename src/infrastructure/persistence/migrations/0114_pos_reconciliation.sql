-- PLAN_66 POS-04 — append-only operator reconciliation and correction ledger.
--
-- A low-quality webhook and its normalized rows remain immutable source evidence.
-- Operators add a new manual-attestation sale row and a relation record instead of
-- mutating the source row or promoting an unverified provider event to `ready`.

ALTER TABLE sales
  ADD CONSTRAINT sales_tenant_id_id_key UNIQUE (tenant_id, id);

CREATE TABLE pos_reconciliation_operations (
  id                uuid PRIMARY KEY,
  tenant_id         uuid NOT NULL REFERENCES tenants(id),
  store_id          uuid NOT NULL,
  provider          text NOT NULL CHECK (length(btrim(provider)) BETWEEN 1 AND 100),
  provider_event_id text NOT NULL CHECK (length(btrim(provider_event_id)) BETWEEN 1 AND 512),
  operation_kind    text NOT NULL CHECK (operation_kind IN ('backfill', 'correction')),
  status            text NOT NULL CHECK (
    status IN ('already_ready', 'awaiting_review', 'applied')
  ),
  evidence_ref      text NOT NULL CHECK (
    length(btrim(evidence_ref)) BETWEEN 1 AND 500
    AND evidence_ref !~ '[[:cntrl:]]'
  ),
  reason            text NOT NULL CHECK (
    length(btrim(reason)) BETWEEN 1 AND 1000
    AND reason !~ '[[:cntrl:]]'
  ),
  idempotency_key   text NOT NULL CHECK (
    length(btrim(idempotency_key)) BETWEEN 8 AND 200
    AND idempotency_key !~ '[[:cntrl:]]'
  ),
  request_hash      text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  requested_by      text NOT NULL CHECK (
    length(btrim(requested_by)) BETWEEN 1 AND 200
    AND requested_by !~ '[[:cntrl:]]'
  ),
  created_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, provider, provider_event_id)
    REFERENCES pos_webhook_events(tenant_id, provider, provider_event_id)
);

CREATE INDEX pos_reconciliation_operations_event_idx
  ON pos_reconciliation_operations
    (tenant_id, store_id, provider, provider_event_id, created_at DESC);

CREATE TABLE pos_reconciliation_links (
  tenant_id        uuid NOT NULL,
  operation_id     uuid NOT NULL,
  ordinal          int NOT NULL CHECK (ordinal >= 0 AND ordinal < 100),
  relation_kind    text NOT NULL CHECK (relation_kind IN ('source', 'correction')),
  original_sale_id uuid NULL,
  corrected_sale_id uuid NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, operation_id, ordinal),
  FOREIGN KEY (tenant_id, operation_id)
    REFERENCES pos_reconciliation_operations(tenant_id, id),
  FOREIGN KEY (tenant_id, original_sale_id)
    REFERENCES sales(tenant_id, id),
  FOREIGN KEY (tenant_id, corrected_sale_id)
    REFERENCES sales(tenant_id, id),
  CHECK (
    (relation_kind = 'source' AND original_sale_id IS NOT NULL AND corrected_sale_id IS NULL)
    OR
    (relation_kind = 'correction' AND corrected_sale_id IS NOT NULL)
  )
);

CREATE INDEX pos_reconciliation_links_original_idx
  ON pos_reconciliation_links (tenant_id, original_sale_id)
  WHERE original_sale_id IS NOT NULL;

CREATE INDEX pos_reconciliation_links_corrected_idx
  ON pos_reconciliation_links (tenant_id, corrected_sale_id)
  WHERE corrected_sale_id IS NOT NULL;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['pos_reconciliation_operations', 'pos_reconciliation_links'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
  END LOOP;
END
$$;

GRANT SELECT, INSERT ON pos_reconciliation_operations, pos_reconciliation_links TO app;
REVOKE UPDATE, DELETE, TRUNCATE ON pos_reconciliation_operations, pos_reconciliation_links FROM app;

CREATE OR REPLACE FUNCTION app.reject_pos_reconciliation_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'POS reconciliation evidence is append-only' USING ERRCODE = '42501';
END
$$;

CREATE TRIGGER pos_reconciliation_operations_append_only
  BEFORE UPDATE OR DELETE ON pos_reconciliation_operations
  FOR EACH ROW EXECUTE FUNCTION app.reject_pos_reconciliation_mutation();
CREATE TRIGGER pos_reconciliation_links_append_only
  BEFORE UPDATE OR DELETE ON pos_reconciliation_links
  FOR EACH ROW EXECUTE FUNCTION app.reject_pos_reconciliation_mutation();

REVOKE ALL ON FUNCTION app.reject_pos_reconciliation_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.reject_pos_reconciliation_mutation() TO app;

COMMENT ON TABLE pos_reconciliation_operations IS
  'PLAN_66 POS-04: operator reconciliation intent/result. Source webhook and sales rows are immutable.';
COMMENT ON TABLE pos_reconciliation_links IS
  'PLAN_66 POS-04: explicit source-to-correction relation, including backfills with no original sale.';
