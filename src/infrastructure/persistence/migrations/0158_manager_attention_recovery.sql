-- Q03: bounded pre-handover admissions on the existing closed attention claim.
-- Legacy rows keep count=0/NULL. No status, run fact, lease, principal, RLS or grant changes.
ALTER TABLE agent_wakeup_claims
  ADD COLUMN attention_attempts integer NOT NULL DEFAULT 0,
  ADD COLUMN attention_retry_at timestamptz NULL,
  ADD CONSTRAINT wakeup_attention_recovery_metadata CHECK (
    attention_attempts BETWEEN 0 AND 20
    AND ((attention_attempts=0 AND attention_retry_at IS NULL)
      OR (attention_attempts>0 AND attention_retry_at IS NOT NULL))
    AND (status='attention' OR attention_attempts=0)
  );

COMMENT ON COLUMN agent_wakeup_claims.attention_attempts IS
  'Q03 durable handover admissions, distinct from original run attempts; exhausted stays unresolved.';
COMMENT ON COLUMN agent_wakeup_claims.attention_retry_at IS
  'Q03 next automatic handover eligibility; metadata never reopens the claim or grants run authority.';

-- Preserve 0147 moves. Only OLD attention gains a narrow, same-status metadata CAS.
CREATE OR REPLACE FUNCTION app.restrict_wakeup_claim_update()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  now_at timestamptz := clock_timestamp();
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'wakeup claims are kept' USING ERRCODE='42501';
  END IF;
  IF (NEW.tenant_id,NEW.commitment_id,NEW.created_at)
      IS DISTINCT FROM (OLD.tenant_id,OLD.commitment_id,OLD.created_at)
     OR NEW.version<>OLD.version+1 OR NEW.updated_at<OLD.updated_at
     OR (OLD.run_id IS NOT NULL AND NEW.run_id IS DISTINCT FROM OLD.run_id) THEN
    RAISE EXCEPTION 'wakeup claim identity, version or run changed' USING ERRCODE='42501';
  END IF;
  IF OLD.status='attention' THEN
    IF (NEW.status='attention'
        AND NEW.attention_attempts=OLD.attention_attempts+1
        AND NEW.attention_attempts<=20
        AND (OLD.attention_retry_at IS NULL OR OLD.attention_retry_at<=now_at)
        AND NEW.updated_at<=now_at
        AND NEW.attention_retry_at>now_at
        AND NEW.attention_retry_at<=now_at+interval '3600 seconds'
        AND (to_jsonb(NEW)-ARRAY['version','updated_at','attention_attempts','attention_retry_at'])
          = (to_jsonb(OLD)-ARRAY['version','updated_at','attention_attempts','attention_retry_at']))
        IS NOT TRUE THEN
      RAISE EXCEPTION 'invalid attention handover admission' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  IF (NEW.attention_attempts,NEW.attention_retry_at)
      IS DISTINCT FROM (OLD.attention_attempts,OLD.attention_retry_at) THEN
    RAISE EXCEPTION 'only attention admission changes retry metadata' USING ERRCODE='23514';
  END IF;
  IF NOT (CASE OLD.status
    -- reclaim (generation+1, attempts+1), release (same generation), link, attention
    WHEN 'claimed' THEN
      (NEW.status='claimed' AND (
        (NEW.claim_generation=OLD.claim_generation+1 AND NEW.attempts=OLD.attempts+1
          AND OLD.lease_until<=clock_timestamp())
        OR (NEW.claim_generation=OLD.claim_generation AND NEW.attempts=OLD.attempts
          AND NEW.lease_owner=OLD.lease_owner AND NEW.lease_until<=OLD.lease_until)))
      OR (NEW.status='linked' AND NEW.claim_generation=OLD.claim_generation
          AND NEW.attempts=OLD.attempts AND NEW.run_id IS NOT NULL
          AND OLD.lease_until>clock_timestamp())
      OR (NEW.status='attention' AND NEW.claim_generation=OLD.claim_generation
          AND NEW.attempts=OLD.attempts)
    WHEN 'linked' THEN NEW.status IN ('done','attention')
      AND NEW.claim_generation=OLD.claim_generation AND NEW.attempts=OLD.attempts
    ELSE false
  END) THEN
    RAISE EXCEPTION 'invalid wakeup claim transition' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
