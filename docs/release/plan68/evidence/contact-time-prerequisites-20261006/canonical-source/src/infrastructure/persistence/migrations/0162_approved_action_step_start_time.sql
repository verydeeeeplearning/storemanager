-- Explicit reviewed start time on the existing immutable approved-step journal.
-- NULL keeps all legacy envelopes/hashes/claim behavior; no new effect queue or role.
ALTER TABLE approved_action_steps ADD COLUMN not_before timestamptz NULL,
  ADD CONSTRAINT approved_action_step_start_window CHECK (
    not_before IS NULL OR not_before < execute_before
  );

CREATE OR REPLACE FUNCTION app.guard_approved_action_step_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(NEW.tenant_id, NEW.approval_request_id, NEW.aggregate_outbox_id,
         NEW.step_index, NEW.step_id, NEW.step_kind, NEW.tool_name,
         NEW.tool_schema_hash, NEW.risk_tier, NEW.target_ref, NEW.payload_ref,
         NEW.payload_hash, NEW.idempotency_key, NEW.precondition_step_ids,
         NEW.compensation_ref, NEW.execute_before, NEW.max_attempts,
         NEW.timeout_seconds, NEW.not_before, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.tenant_id, OLD.approval_request_id, OLD.aggregate_outbox_id,
         OLD.step_index, OLD.step_id, OLD.step_kind, OLD.tool_name,
         OLD.tool_schema_hash, OLD.risk_tier, OLD.target_ref, OLD.payload_ref,
         OLD.payload_hash, OLD.idempotency_key, OLD.precondition_step_ids,
         OLD.compensation_ref, OLD.execute_before, OLD.max_attempts,
         OLD.timeout_seconds, OLD.not_before, OLD.created_at)
  THEN
    RAISE EXCEPTION 'approved action step envelope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.status IN ('completed','cancelled','outcome_unknown') THEN
    RAISE EXCEPTION 'approved action step terminal state is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
    (OLD.status = 'pending' AND NEW.status IN ('leased','cancelled'))
    OR (OLD.status = 'failed' AND NEW.status IN ('leased','cancelled'))
    OR (OLD.status = 'leased' AND NEW.status IN (
      'completed','failed','cancelled','outcome_unknown'
    ))
  ) THEN
    RAISE EXCEPTION 'invalid approved action step transition'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;
