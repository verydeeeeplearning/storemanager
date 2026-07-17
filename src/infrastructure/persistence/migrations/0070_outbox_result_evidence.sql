-- Outbox provider-outcome evidence (PLAN_40A §743, PLAN_40B §195).
--
-- `outcome_unknown` means exactly one thing: we have **no evidence** of the provider
-- outcome, so we must not presume success or retry ("근거가 없으면 성공/재시도를
-- 추정하지 않고 outcome_unknown"). A provider call that already returned is therefore
-- NOT unknown, even when the worker crashed before the terminal CAS.
--
-- `result_recorded_at` is stamped immediately after the provider returns and before
-- both the result audit and the terminal CAS. That ordering leaves no window in which
-- a known outcome looks unknown:
--   * crash while the provider call is in flight -> no evidence -> outcome_unknown
--   * crash after the provider returned          -> evidence    -> finalize, never replay
--
-- Recovery finalizes from this recorded result instead of calling the provider again,
-- so a lost lease can never turn one approved effect into two external effects.
ALTER TABLE outbox
  ADD COLUMN result_ref text NULL,
  ADD COLUMN result_recorded_at timestamptz NULL,
  -- Evidence is a pair: a recorded outcome always carries the provider reference.
  ADD CONSTRAINT outbox_result_evidence_pair
    CHECK ((result_ref IS NULL) = (result_recorded_at IS NULL)),
  -- An outcome cannot predate the provider boundary that produced it.
  ADD CONSTRAINT outbox_result_after_dispatch_start
    CHECK (result_recorded_at IS NULL OR dispatch_started_at IS NOT NULL);

-- Recovery claim path: leased rows whose lease expired but whose outcome is known.
CREATE INDEX outbox_result_recovery_idx
  ON outbox (tenant_id, lease_expires_at)
  WHERE status = 'leased' AND result_recorded_at IS NOT NULL;

GRANT UPDATE (result_ref, result_recorded_at) ON outbox TO app;

COMMENT ON COLUMN outbox.result_ref IS
  'Provider response reference captured at the moment the provider returned';
COMMENT ON COLUMN outbox.result_recorded_at IS
  'Outcome evidence stamp. Set after the provider returned and before the audit/CAS; '
  'its absence is what makes a lost lease genuinely outcome_unknown. Recovery '
  'finalizes from this evidence and never replays the external effect.';
