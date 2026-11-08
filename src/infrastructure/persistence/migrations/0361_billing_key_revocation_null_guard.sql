-- CHECK accepts UNKNOWN; explicitly reject a non-null target with a null status.
ALTER TABLE billing_subscription_operations
  ADD CONSTRAINT billing_replaced_key_status_presence_check
  CHECK ((replaced_provider_ref IS NULL) = (replaced_key_revoke_status IS NULL));
