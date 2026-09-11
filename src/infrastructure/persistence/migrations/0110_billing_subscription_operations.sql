-- PLAN_66 BIL-02 — durable subscription operation identity and compare-and-swap state.
--
-- A provider call may finish after a cancellation (or after a newer registration)
-- has won the local race.  The subscription row therefore carries the current
-- revision/pointer, while this table retains every operation and its provider
-- outcome.  The service role is the only writer; the app role remains read-only
-- on billing data as established by 0074.

ALTER TABLE billing_subscriptions
  ADD COLUMN revision bigint NOT NULL DEFAULT 0,
  ADD COLUMN operation_id uuid NULL,
  ADD COLUMN operation_kind text NULL,
  ADD COLUMN operation_state text NOT NULL DEFAULT 'IDLE',
  ADD COLUMN operation_error text NULL;

ALTER TABLE billing_subscriptions
  ADD CONSTRAINT billing_subscriptions_revision_check CHECK (revision >= 0),
  ADD CONSTRAINT billing_subscriptions_operation_kind_check CHECK (
    operation_kind IS NULL OR operation_kind IN (
      'SUBSCRIPTION_REGISTER', 'METHOD_REGISTER', 'SUBSCRIPTION_CANCEL'
    )
  ),
  ADD CONSTRAINT billing_subscriptions_operation_state_check CHECK (
    operation_state IN ('IDLE', 'PENDING', 'SUCCEEDED', 'DECLINED', 'UNKNOWN')
  );

CREATE TABLE billing_subscription_operations (
  operation_id       uuid PRIMARY KEY,
  tenant_id          uuid NOT NULL REFERENCES tenants,
  subscription_id    uuid NOT NULL REFERENCES billing_subscriptions(id) ON DELETE CASCADE,
  revision           bigint NOT NULL CHECK (revision > 0),
  operation_kind     text NOT NULL CHECK (operation_kind IN (
    'SUBSCRIPTION_REGISTER', 'METHOD_REGISTER', 'SUBSCRIPTION_CANCEL'
  )),
  status             text NOT NULL DEFAULT 'PENDING' CHECK (
    status IN ('PENDING', 'SUCCEEDED', 'DECLINED', 'UNKNOWN')
  ),
  requested_plan_ref text NULL,
  provider_ref       text NULL,
  provider_reason    text NULL,
  created_at         timestamptz NOT NULL DEFAULT now(),
  completed_at       timestamptz NULL,
  UNIQUE (tenant_id, revision)
);

COMMENT ON TABLE billing_subscription_operations IS
  'PLAN_66 BIL-02: one durable operation per subscription revision. Provider-unknown is retained for reconciliation.';
COMMENT ON COLUMN billing_subscription_operations.provider_ref IS
  'Provider billing key/reference returned for this operation. It is service data and never an API response field.';
COMMENT ON COLUMN billing_subscription_operations.provider_reason IS
  'Stable provider code or reconciliation reason; provider response prose is not persisted.';

ALTER TABLE billing_subscription_operations ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_subscription_operations FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON billing_subscription_operations
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

CREATE INDEX ix_billing_subscription_operations_tenant
  ON billing_subscription_operations (tenant_id, created_at DESC);
