-- PLAN_66 BIL-03 production caller: FIN-approved exact snapshot collection input.
-- No production price, VAT, invoice, grace or refund default is introduced.
CREATE TABLE billing_collection_authorizations (
  tenant_id uuid NOT NULL,
  billing_period text NOT NULL,
  billing_revision bigint NOT NULL,
  snapshot_hash text NOT NULL CHECK (snapshot_hash ~ '^[0-9a-f]{64}$'),
  currency text NOT NULL CHECK (currency = 'KRW'),
  amount_minor bigint NOT NULL CHECK (amount_minor > 0),
  tax_free_amount_minor bigint NOT NULL CHECK (tax_free_amount_minor >= 0),
  tax_exemption_amount_minor bigint NOT NULL CHECK (tax_exemption_amount_minor >= 0),
  approval_ref text NOT NULL CHECK (length(btrim(approval_ref)) BETWEEN 1 AND 300),
  order_name text NOT NULL CHECK (length(btrim(order_name)) BETWEEN 1 AND 100),
  due_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id,billing_period,billing_revision),
  -- A new subscription revision must never authorize a second collection for
  -- the same period. Corrections/refunds require a separate agreed workflow.
  UNIQUE (tenant_id,billing_period),
  FOREIGN KEY (tenant_id,billing_period,billing_revision)
    REFERENCES billing_period_charge_inputs(tenant_id,billing_period,billing_revision),
  CHECK (tax_free_amount_minor + tax_exemption_amount_minor <= amount_minor)
);
ALTER TABLE billing_collection_authorizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_collection_authorizations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON billing_collection_authorizations FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
GRANT SELECT ON billing_collection_authorizations TO app;
CREATE TRIGGER immutable_collection_authorization
  BEFORE UPDATE OR DELETE ON billing_collection_authorizations
  FOR EACH ROW EXECUTE FUNCTION app.reject_billing_policy_mutation();
CREATE INDEX billing_collection_due_idx ON billing_collection_authorizations(due_at);
