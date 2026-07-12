-- Runtime approval decision must carry the exact preview/payload later sent by outbox.
-- Existing pending rows predate this contract and remain unapprovable (fail-closed).
ALTER TABLE approval_requests
  ADD COLUMN preview_ref text,
  ADD COLUMN payload_ref text,
  ADD COLUMN payload_hash text,
  ADD COLUMN outbox_job_type text,
  ADD COLUMN outbox_idempotency_key text;

CREATE OR REPLACE FUNCTION app.restrict_approval_envelope_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(NEW.id, NEW.tenant_id, NEW.store_id, NEW.run_id, NEW.tool_call_id,
         NEW.requester_actor_id, NEW.required_role, NEW.action_risk_tier,
         NEW.target_kind, NEW.target_id, NEW.action_hash, NEW.preview_hash,
         NEW.preview_ref, NEW.payload_ref, NEW.payload_hash, NEW.outbox_job_type,
         NEW.outbox_idempotency_key, NEW.idempotency_key, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.id, OLD.tenant_id, OLD.store_id, OLD.run_id, OLD.tool_call_id,
         OLD.requester_actor_id, OLD.required_role, OLD.action_risk_tier,
         OLD.target_kind, OLD.target_id, OLD.action_hash, OLD.preview_hash,
         OLD.preview_ref, OLD.payload_ref, OLD.payload_hash, OLD.outbox_job_type,
         OLD.outbox_idempotency_key, OLD.idempotency_key, OLD.created_at)
  THEN
    RAISE EXCEPTION 'approval request envelope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app.restrict_outbox_envelope_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(NEW.tenant_id, NEW.approval_request_id, NEW.idempotency_key,
         NEW.job_type, NEW.payload_ref, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.tenant_id, OLD.approval_request_id, OLD.idempotency_key,
         OLD.job_type, OLD.payload_ref, OLD.created_at)
  THEN
    RAISE EXCEPTION 'outbox envelope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION app.restrict_outbox_envelope_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.restrict_outbox_envelope_update() TO app;
DROP TRIGGER IF EXISTS restrict_outbox_envelope_update ON outbox;
CREATE TRIGGER restrict_outbox_envelope_update
  BEFORE UPDATE ON outbox
  FOR EACH ROW EXECUTE FUNCTION app.restrict_outbox_envelope_update();
