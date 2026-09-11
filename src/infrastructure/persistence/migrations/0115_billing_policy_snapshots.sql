-- PLAN_66 BIL-04: explicit commercial policy revisions and immutable period inputs.
--
-- Numeric prices remain optional until PM/FIN approves a price list.  The
-- references below are opaque policy identities; this migration does not
-- invent tax, invoice, grace, refund, or credit semantics.

CREATE TABLE billing_policy_revisions (
  id                  uuid PRIMARY KEY,
  tenant_id           uuid NOT NULL REFERENCES tenants(id),
  policy_ref          text NOT NULL CHECK (btrim(policy_ref) <> ''),
  policy_revision     bigint NOT NULL CHECK (policy_revision > 0),
  effective_from      timestamptz NOT NULL,
  effective_to        timestamptz NULL,
  plan_ref            text NOT NULL CHECK (btrim(plan_ref) <> ''),
  price_ref           text NOT NULL CHECK (btrim(price_ref) <> ''),
  tax_policy_ref      text NOT NULL CHECK (btrim(tax_policy_ref) <> ''),
  invoice_policy_ref  text NOT NULL CHECK (btrim(invoice_policy_ref) <> ''),
  grace_policy_ref    text NOT NULL CHECK (btrim(grace_policy_ref) <> ''),
  refund_policy_ref   text NOT NULL CHECK (btrim(refund_policy_ref) <> ''),
  credit_policy_ref   text NOT NULL CHECK (btrim(credit_policy_ref) <> ''),
  store_count_basis   text NOT NULL CHECK (store_count_basis IN (
    'active_at_period_start', 'active_at_period_end', 'active_anytime'
  )),
  closure_effect      text NOT NULL CHECK (closure_effect IN (
    'stop_at_effective', 'bill_through_period', 'prorate_from_effective',
    'credit_next_period'
  )),
  termination_effect  text NOT NULL CHECK (termination_effect IN (
    'stop_at_effective', 'bill_through_period', 'prorate_from_effective',
    'credit_next_period'
  )),
  billing_cycle       text NOT NULL CHECK (btrim(billing_cycle) <> ''),
  unit_price_minor    bigint NULL CHECK (unit_price_minor >= 0),
  currency            text NULL CHECK (currency ~ '^[A-Z]{3}$'),
  policy_hash         text NOT NULL CHECK (policy_hash ~ '^[0-9a-f]{64}$'),
  created_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, policy_ref, policy_revision),
  CHECK (effective_to IS NULL OR effective_to > effective_from),
  CHECK ((unit_price_minor IS NULL) = (currency IS NULL))
);

COMMENT ON TABLE billing_policy_revisions IS
  'PLAN_66 BIL-04: explicit tenant commercial policy revision. Numeric price is optional until approved.';
COMMENT ON COLUMN billing_policy_revisions.price_ref IS
  'Opaque PM/FIN price-list identity; never interpreted as a provider amount by this table.';
COMMENT ON COLUMN billing_policy_revisions.tax_policy_ref IS
  'Opaque tax treatment identity. Tax calculation is outside BIL-04 snapshotting.';
COMMENT ON COLUMN billing_policy_revisions.invoice_policy_ref IS
  'Opaque invoice/receipt identity. Invoice issuance is outside BIL-04 snapshotting.';
COMMENT ON COLUMN billing_policy_revisions.grace_policy_ref IS
  'Opaque grace/collections policy identity; no duration is invented here.';
COMMENT ON COLUMN billing_policy_revisions.refund_policy_ref IS
  'Opaque refund policy identity; no provider refund call is made here.';
COMMENT ON COLUMN billing_policy_revisions.credit_policy_ref IS
  'Opaque credit policy identity; no credit is silently applied here.';

CREATE INDEX billing_policy_revisions_effective_idx
  ON billing_policy_revisions (tenant_id, effective_from, effective_to);

ALTER TABLE billing_policy_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_policy_revisions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON billing_policy_revisions
  FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
GRANT SELECT ON billing_policy_revisions TO app;

-- Store lifecycle is append-only.  Closing or terminating a store adds an
-- event; it never rewrites the opening fact or an earlier period snapshot.
CREATE TABLE billing_store_lifecycle_events (
  event_id       uuid PRIMARY KEY,
  tenant_id      uuid NOT NULL REFERENCES tenants(id),
  store_id       uuid NOT NULL,
  event_kind     text NOT NULL CHECK (event_kind IN ('opened', 'closed', 'terminated')),
  effective_at   timestamptz NOT NULL,
  event_ref      text NOT NULL CHECK (btrim(event_ref) <> ''),
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, event_ref),
  UNIQUE (tenant_id, store_id, event_kind, effective_at),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

COMMENT ON TABLE billing_store_lifecycle_events IS
  'PLAN_66 BIL-04: append-only store opening/closure/termination facts used for count snapshots.';

CREATE INDEX billing_store_lifecycle_events_lookup_idx
  ON billing_store_lifecycle_events (tenant_id, store_id, effective_at, event_ref);

ALTER TABLE billing_store_lifecycle_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_store_lifecycle_events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON billing_store_lifecycle_events
  FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
GRANT SELECT ON billing_store_lifecycle_events TO app;

-- One immutable input per tenant/period/subscription revision.  This is the
-- durable bridge to BIL-03: its amount_ref is derived from this snapshot, while
-- price/tax/invoice/grace/refund/credit refs remain available for audit.
CREATE TABLE billing_period_charge_inputs (
  input_id             uuid PRIMARY KEY,
  tenant_id            uuid NOT NULL REFERENCES tenants(id),
  billing_period       text NOT NULL CHECK (billing_period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
  billing_revision     bigint NOT NULL CHECK (billing_revision >= 0),
  policy_ref           text NOT NULL CHECK (btrim(policy_ref) <> ''),
  policy_revision      bigint NOT NULL CHECK (policy_revision > 0),
  policy_hash          text NOT NULL CHECK (policy_hash ~ '^[0-9a-f]{64}$'),
  period_start         timestamptz NOT NULL,
  period_end           timestamptz NOT NULL,
  billable_store_ids   uuid[] NOT NULL DEFAULT '{}',
  billable_stores      integer NOT NULL CHECK (billable_stores >= 0),
  amount_ref           text NOT NULL CHECK (btrim(amount_ref) <> ''),
  plan_ref             text NOT NULL CHECK (btrim(plan_ref) <> ''),
  price_ref            text NOT NULL CHECK (btrim(price_ref) <> ''),
  tax_policy_ref       text NOT NULL CHECK (btrim(tax_policy_ref) <> ''),
  invoice_policy_ref   text NOT NULL CHECK (btrim(invoice_policy_ref) <> ''),
  grace_policy_ref     text NOT NULL CHECK (btrim(grace_policy_ref) <> ''),
  refund_policy_ref    text NOT NULL CHECK (btrim(refund_policy_ref) <> ''),
  credit_policy_ref    text NOT NULL CHECK (btrim(credit_policy_ref) <> ''),
  store_count_basis    text NOT NULL CHECK (store_count_basis IN (
    'active_at_period_start', 'active_at_period_end', 'active_anytime'
  )),
  closure_effect       text NOT NULL CHECK (closure_effect IN (
    'stop_at_effective', 'bill_through_period', 'prorate_from_effective',
    'credit_next_period'
  )),
  termination_effect   text NOT NULL CHECK (termination_effect IN (
    'stop_at_effective', 'bill_through_period', 'prorate_from_effective',
    'credit_next_period'
  )),
  billing_cycle        text NOT NULL CHECK (btrim(billing_cycle) <> ''),
  unit_price_minor     bigint NULL CHECK (unit_price_minor >= 0),
  currency             text NULL CHECK (currency ~ '^[A-Z]{3}$'),
  prorated_store_days  numeric NULL CHECK (prorated_store_days IS NULL OR prorated_store_days >= 0),
  subtotal_minor       bigint NULL CHECK (subtotal_minor IS NULL OR subtotal_minor >= 0),
  snapshot_hash        text NOT NULL CHECK (snapshot_hash ~ '^[0-9a-f]{64}$'),
  created_at           timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, billing_period, billing_revision),
  CHECK (period_end > period_start),
  CHECK (array_position(billable_store_ids, NULL) IS NULL),
  CHECK (billable_stores = cardinality(billable_store_ids)),
  CHECK ((unit_price_minor IS NULL) = (currency IS NULL))
);

COMMENT ON TABLE billing_period_charge_inputs IS
  'PLAN_66 BIL-04: immutable period policy/store snapshot; BIL-03 consumes only its derived opaque amount_ref.';
COMMENT ON COLUMN billing_period_charge_inputs.amount_ref IS
  'Opaque stable reference derived from policy revision, period, and store snapshot; not a numeric amount.';

CREATE INDEX billing_period_charge_inputs_tenant_period_idx
  ON billing_period_charge_inputs (tenant_id, period_start, billing_period);

ALTER TABLE billing_period_charge_inputs ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_period_charge_inputs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON billing_period_charge_inputs
  FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
GRANT SELECT ON billing_period_charge_inputs TO app;


-- Policy revisions, lifecycle facts, and period inputs are append-only source
-- evidence. The billing worker creates a new revision or a new lifecycle
-- event for a correction; no role may rewrite or delete an existing fact.
CREATE OR REPLACE FUNCTION app.reject_billing_policy_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'billing policy evidence is append-only' USING ERRCODE = '42501';
END
$$;

CREATE TRIGGER billing_policy_revisions_append_only
  BEFORE UPDATE OR DELETE ON billing_policy_revisions
  FOR EACH ROW EXECUTE FUNCTION app.reject_billing_policy_mutation();
CREATE TRIGGER billing_store_lifecycle_events_append_only
  BEFORE UPDATE OR DELETE ON billing_store_lifecycle_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_billing_policy_mutation();
CREATE TRIGGER billing_period_charge_inputs_append_only
  BEFORE UPDATE OR DELETE ON billing_period_charge_inputs
  FOR EACH ROW EXECUTE FUNCTION app.reject_billing_policy_mutation();

REVOKE ALL ON FUNCTION app.reject_billing_policy_mutation() FROM PUBLIC;
