-- PLAN_66 POS-02: versioned webhook envelope and immutable duplicate binding.
--
-- Existing connections are explicitly legacy until an operator/provider migration
-- has recorded that the v2 contract is active.  The runtime never falls back to v1.
ALTER TABLE pos_connections
  ADD COLUMN contract_version text NOT NULL DEFAULT 'v1'
    CHECK (contract_version IN ('v1', 'v2')),
  ADD COLUMN contract_migration_state text NOT NULL DEFAULT 'legacy'
    CHECK (contract_migration_state IN ('legacy', 'pending', 'active', 'retired'));

ALTER TABLE pos_webhook_events
  ADD COLUMN contract_version text NOT NULL DEFAULT 'v1'
    CHECK (contract_version IN ('v1', 'v2')),
  ADD COLUMN occurred_at timestamptz NULL,
  ADD COLUMN envelope_hash text NULL
    CHECK (envelope_hash IS NULL OR envelope_hash ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT pos_webhook_events_v2_envelope_fields_check
    CHECK (
      contract_version = 'v1'
      OR (occurred_at IS NOT NULL AND envelope_hash IS NOT NULL)
    );

COMMENT ON COLUMN pos_connections.contract_version IS
  'Signed POS contract expected from this connection; v1 is retained only as legacy metadata.';
COMMENT ON COLUMN pos_connections.contract_migration_state IS
  'Operator/provider transition state; webhook ingestion requires active for v2.';
COMMENT ON COLUMN pos_webhook_events.envelope_hash IS
  'SHA-256 of canonical Store OS v2 metadata plus provider payload; opaque duplicate binding.';

CREATE INDEX pos_webhook_events_envelope_hash_idx
  ON pos_webhook_events (tenant_id, provider, envelope_hash)
  WHERE envelope_hash IS NOT NULL;
