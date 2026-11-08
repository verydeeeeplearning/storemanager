-- Persist the old key before committing activation of its replacement.
-- Existing historical unknown reasons cannot identify a target safely and are not backfilled.
ALTER TABLE billing_subscription_operations
  ADD COLUMN replaced_provider_ref text,
  ADD COLUMN replaced_key_revoke_status text,
  ADD COLUMN replaced_key_revoke_attempts integer NOT NULL DEFAULT 0,
  ADD COLUMN replaced_key_retry_at timestamptz,
  ADD CONSTRAINT billing_replaced_key_revoke_check CHECK (
    replaced_key_revoke_attempts >= 0 AND (
      (replaced_provider_ref IS NULL AND replaced_key_revoke_status IS NULL
        AND replaced_key_retry_at IS NULL AND replaced_key_revoke_attempts=0)
      OR
      (replaced_provider_ref IS NOT NULL
        AND replaced_key_revoke_status IN ('PENDING','UNKNOWN','SUCCEEDED')
        AND ((replaced_key_revoke_status='SUCCEEDED' AND replaced_key_retry_at IS NULL)
          OR (replaced_key_revoke_status IN ('PENDING','UNKNOWN')
            AND replaced_key_retry_at IS NOT NULL)))
    )
  );
COMMENT ON COLUMN billing_subscription_operations.replaced_provider_ref IS
  'Service-only prior billing key. Never include in API, logs or tenant return artifacts.';
CREATE INDEX ix_billing_key_revocation_due
  ON billing_subscription_operations(replaced_key_retry_at,operation_id)
  WHERE replaced_key_revoke_status IN ('PENDING','UNKNOWN');
CREATE INDEX ix_billing_key_revocation_target
  ON billing_subscription_operations(tenant_id,replaced_provider_ref)
  WHERE replaced_provider_ref IS NOT NULL;

