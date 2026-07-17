-- Durable outbox trace reconciliation.
--
-- The provider effect and driver_call evidence are finalized in the same
-- transaction that creates this trace obligation.  Trace publication is then a
-- separately leased, idempotent delivery step; it must never re-run the provider.

ALTER TABLE outbox
  ADD COLUMN trace_status text NOT NULL DEFAULT 'not_required'
    CHECK (trace_status IN ('not_required','pending','leased','failed','emitted')),
  ADD COLUMN trace_attempts integer NOT NULL DEFAULT 0
    CHECK (trace_attempts >= 0),
  ADD COLUMN trace_lease_owner text NULL
    CHECK (trace_lease_owner IS NULL OR btrim(trace_lease_owner) <> ''),
  ADD COLUMN trace_lease_expires_at timestamptz NULL,
  ADD COLUMN trace_last_error text NULL
    CHECK (
      trace_last_error IS NULL
      OR trace_last_error ~ '^[A-Za-z0-9_.:-]{1,120}$'
    ),
  ADD COLUMN trace_emitted_at timestamptz NULL;

ALTER TABLE outbox ADD CONSTRAINT outbox_trace_emission_state_shape CHECK (
  (
    trace_status = 'not_required'
    AND trace_attempts = 0
    AND trace_lease_owner IS NULL
    AND trace_lease_expires_at IS NULL
    AND trace_last_error IS NULL
    AND trace_emitted_at IS NULL
  ) OR (
    trace_status = 'pending'
    AND trace_attempts = 0
    AND trace_lease_owner IS NULL
    AND trace_lease_expires_at IS NULL
    AND trace_last_error IS NULL
    AND trace_emitted_at IS NULL
  ) OR (
    trace_status = 'leased'
    AND trace_attempts > 0
    AND trace_lease_owner IS NOT NULL
    AND trace_lease_expires_at IS NOT NULL
    AND trace_last_error IS NULL
    AND trace_emitted_at IS NULL
  ) OR (
    trace_status = 'failed'
    AND trace_attempts > 0
    AND trace_lease_owner IS NULL
    AND trace_lease_expires_at IS NULL
    AND trace_last_error IS NOT NULL
    AND trace_emitted_at IS NULL
  ) OR (
    trace_status = 'emitted'
    AND trace_attempts > 0
    AND trace_lease_owner IS NULL
    AND trace_lease_expires_at IS NULL
    AND trace_last_error IS NULL
    AND trace_emitted_at IS NOT NULL
  )
);

CREATE INDEX outbox_trace_emission_queue_idx
  ON outbox (tenant_id, trace_status, created_at)
  WHERE trace_status IN ('pending','failed','leased');

-- outbox already owns a forced tenant RLS policy.  Repeat the enforcement and
-- grants here so a standalone production migration cannot accidentally leave the
-- newly added mutable delivery columns outside the application worker boundary.
ALTER TABLE outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE outbox FORCE ROW LEVEL SECURITY;
GRANT SELECT ON outbox TO app;
GRANT UPDATE (
  trace_status, trace_attempts, trace_lease_owner, trace_lease_expires_at,
  trace_last_error, trace_emitted_at
) ON outbox TO app;

COMMENT ON COLUMN outbox.trace_status IS
  'Durable ref-only trace emission state; independent from provider dispatch status';
COMMENT ON COLUMN outbox.trace_last_error IS
  'Sanitized exception class only; raw sink errors are never persisted';
