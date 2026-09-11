-- PLAN_66 BIL-03 — durable recurring charge intent/result ledger.
--
-- The amount is an opaque policy reference.  BIL-04 owns price, tax, invoice,
-- refund and credit semantics.  A charge is uniquely identified by the tenant,
-- billing period and frozen subscription revision; the provider idempotency key
-- is retained so a recovered worker never invents a second attempt.

CREATE TABLE billing_charges (
  charge_id          uuid PRIMARY KEY,
  tenant_id          uuid NOT NULL REFERENCES tenants(id),
  subscription_id    uuid NOT NULL REFERENCES billing_subscriptions(id),
  billing_period     text NOT NULL CHECK (length(btrim(billing_period)) BETWEEN 1 AND 100),
  billing_revision   bigint NOT NULL CHECK (billing_revision >= 0),
  amount_ref         text NOT NULL CHECK (length(btrim(amount_ref)) BETWEEN 1 AND 300),
  plan_ref           text NOT NULL CHECK (length(btrim(plan_ref)) BETWEEN 1 AND 300),
  billable_stores    integer NOT NULL CHECK (billable_stores >= 0),
  idempotency_key    text NOT NULL CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 300),
  status             text NOT NULL CHECK (status IN ('PENDING','SUCCEEDED','DECLINED','UNKNOWN','NOT_SENT')),
  provider_ref       text NULL,
  provider_reason    text NULL CHECK (provider_reason IS NULL OR length(provider_reason) BETWEEN 1 AND 300),
  lease_owner        text NULL CHECK (lease_owner IS NULL OR length(btrim(lease_owner)) BETWEEN 1 AND 200),
  lease_expires_at   timestamptz NULL,
  lease_generation   bigint NOT NULL DEFAULT 0 CHECK (lease_generation >= 0),
  started_at         timestamptz NULL,
  completed_at       timestamptz NULL,
  retry_not_before   timestamptz NULL,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, billing_period, billing_revision),
  UNIQUE (tenant_id, idempotency_key)
);

COMMENT ON TABLE billing_charges IS
  'PLAN_66 BIL-03: one recurring charge intent per tenant/period/subscription revision; UNKNOWN is reconciled by query before retry.';
COMMENT ON COLUMN billing_charges.amount_ref IS
  'Opaque commercial policy reference. BIL-04 owns numeric price, tax and invoice semantics.';
COMMENT ON COLUMN billing_charges.provider_ref IS
  'Opaque provider transaction reference; raw provider responses and card data are not stored.';
COMMENT ON COLUMN billing_charges.lease_generation IS
  'CAS fence for concurrent billing workers and recovered leases.';

ALTER TABLE billing_charges ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_charges FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON billing_charges
  FOR ALL TO app
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

CREATE INDEX billing_charges_due_idx
  ON billing_charges (status, retry_not_before, created_at)
  WHERE status IN ('PENDING', 'UNKNOWN');
CREATE INDEX billing_charges_tenant_idx
  ON billing_charges (tenant_id, created_at DESC);

-- Service-role is the only writer.  The app role may inspect its own tenant's
-- charge evidence but cannot create or mutate a collection intent.
GRANT SELECT ON billing_charges TO app;

CREATE FUNCTION enforce_billing_charge_terminal_state() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF ROW(NEW.tenant_id, NEW.subscription_id, NEW.billing_period,
         NEW.billing_revision, NEW.amount_ref, NEW.plan_ref,
         NEW.billable_stores, NEW.idempotency_key, NEW.charge_id)
     IS DISTINCT FROM
     ROW(OLD.tenant_id, OLD.subscription_id, OLD.billing_period,
         OLD.billing_revision, OLD.amount_ref, OLD.plan_ref,
         OLD.billable_stores, OLD.idempotency_key, OLD.charge_id)
  THEN
    RAISE EXCEPTION 'billing charge intent is immutable' USING ERRCODE = '42501';
  END IF;
  IF OLD.status IN ('SUCCEEDED', 'DECLINED', 'NOT_SENT')
    AND NEW.status <> OLD.status
  THEN
    RAISE EXCEPTION 'billing charge terminal state is immutable' USING ERRCODE = '42501';
  END IF;
  IF OLD.status = 'UNKNOWN'
    AND NEW.status NOT IN ('UNKNOWN', 'SUCCEEDED', 'DECLINED')
  THEN
    RAISE EXCEPTION 'billing charge UNKNOWN may only reconcile' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER billing_charge_terminal_state
  BEFORE UPDATE ON billing_charges
  FOR EACH ROW EXECUTE FUNCTION enforce_billing_charge_terminal_state();

