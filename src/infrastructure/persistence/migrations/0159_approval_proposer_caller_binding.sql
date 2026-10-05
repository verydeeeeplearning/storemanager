-- SPEC_에이전트_대화표면_v2 §9 / PLAN_08: agent authorship is distinct
-- from frozen caller authority. Existing immutable envelopes are not relabelled.
-- This reserves authorship only; it creates no credential, role or grant.
ALTER TABLE approval_requests
  ADD COLUMN caller_actor_id uuid,
  ADD COLUMN auth_type text;

ALTER TABLE approval_requests ADD CONSTRAINT approval_proposer_caller_binding CHECK (
  (auth_type IS NULL AND caller_actor_id IS NULL
   AND requester_actor_id <> 'b6d8da0e-6bea-533c-a9d9-65b19d2fd797'::uuid)
  OR
  (auth_type IS NOT NULL AND auth_type = 'on_behalf_of' AND caller_actor_id IS NOT NULL
   AND caller_actor_id <> 'b6d8da0e-6bea-533c-a9d9-65b19d2fd797'::uuid
   AND requester_actor_id IN (caller_actor_id, 'b6d8da0e-6bea-533c-a9d9-65b19d2fd797'::uuid))
  OR
  (auth_type IS NOT NULL AND auth_type = 'platform_service_account' AND caller_actor_id IS NULL
   AND requester_actor_id <> 'b6d8da0e-6bea-533c-a9d9-65b19d2fd797'::uuid)
);
ALTER TABLE approval_requests ADD CONSTRAINT approval_agent_cannot_approve CHECK (
  decided_by IS NULL OR decided_by <> 'b6d8da0e-6bea-533c-a9d9-65b19d2fd797'::uuid
);

-- User ids are text in Store OS (including legacy synthetic identifiers). Normalize
-- the UUID's permitted textual forms without casting arbitrary identifiers to uuid.
ALTER TABLE tenant_memberships ADD CONSTRAINT membership_excludes_agent_proposer CHECK (
  lower(regexp_replace(btrim(user_id), '[{}-]', '', 'g'))
  <> 'b6d8da0e6bea533ca9d965b19d2fd797'
);
ALTER TABLE staff ADD CONSTRAINT staff_excludes_agent_proposer CHECK (
  lower(regexp_replace(btrim(staff_id), '[{}-]', '', 'g'))
  <> 'b6d8da0e6bea533ca9d965b19d2fd797'
);

-- Extend the immutable envelope without replacing its existing saga/contact guards.
CREATE OR REPLACE FUNCTION app.restrict_approval_caller_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(NEW.auth_type, NEW.caller_actor_id)
     IS DISTINCT FROM ROW(OLD.auth_type, OLD.caller_actor_id)
  THEN
    RAISE EXCEPTION 'approval caller envelope is immutable'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION app.restrict_approval_caller_update() FROM PUBLIC;
CREATE TRIGGER restrict_approval_caller_update
  BEFORE UPDATE ON approval_requests
  FOR EACH ROW EXECUTE FUNCTION app.restrict_approval_caller_update();
