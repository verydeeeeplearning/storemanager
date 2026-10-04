-- PLAN68 K06 (D68-18): one due wakeup occurrence is claimed by one worker and linked to one
-- run. 0145 stays close-only, so lease/generation/attempts live in this separate claim row.
CREATE TABLE agent_wakeup_claims (
  tenant_id uuid NOT NULL,
  commitment_id uuid NOT NULL,
  status text NOT NULL CHECK(status IN ('claimed','linked','done','attention')),
  claim_generation integer NOT NULL CHECK(claim_generation>0),
  attempts integer NOT NULL CHECK(attempts>0),
  lease_owner text NULL CHECK(lease_owner IS NULL OR length(btrim(lease_owner)) BETWEEN 1 AND 200),
  lease_until timestamptz NULL,
  run_id uuid NULL,
  error_code text NULL CHECK(error_code IS NULL OR error_code ~ '^[a-z][a-z0-9_]{0,63}$'),
  version integer NOT NULL CHECK(version>0),
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,commitment_id)
    REFERENCES agent_wakeup_commitments(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  -- Only an unlinked claim holds a lease; a linked run is owned by the run queue.
  CHECK((status='claimed')=(lease_owner IS NOT NULL AND lease_until IS NOT NULL)),
  CHECK(status='claimed' OR (lease_owner IS NULL AND lease_until IS NULL)),
  CHECK(status NOT IN ('linked','done') OR run_id IS NOT NULL),
  CHECK(status<>'claimed' OR run_id IS NULL),
  CHECK(updated_at>=created_at)
);
-- One run serves one occurrence.
CREATE UNIQUE INDEX agent_wakeup_claim_one_run
  ON agent_wakeup_claims(tenant_id,run_id) WHERE run_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.require_wakeup_claim_start()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.status<>'claimed' OR NEW.claim_generation<>1 OR NEW.attempts<>1 OR NEW.version<>1
      OR NEW.run_id IS NOT NULL THEN
    RAISE EXCEPTION 'a wakeup claim starts claimed at generation 1' USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments c
      WHERE c.tenant_id=NEW.tenant_id AND c.commitment_id=NEW.commitment_id
        AND c.status='active' AND c.due_at<=clock_timestamp()) THEN
    RAISE EXCEPTION 'only a due active commitment can be claimed' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER wakeup_claim_start BEFORE INSERT ON agent_wakeup_claims
  FOR EACH ROW EXECUTE FUNCTION app.require_wakeup_claim_start();

-- Allowed moves mirror src/domain/entities/wakeup_claim.py. A run, once linked, never changes.
CREATE OR REPLACE FUNCTION app.restrict_wakeup_claim_update()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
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
CREATE TRIGGER wakeup_claim_transition BEFORE UPDATE OR DELETE ON agent_wakeup_claims
  FOR EACH ROW EXECUTE FUNCTION app.restrict_wakeup_claim_update();

ALTER TABLE agent_wakeup_claims ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_wakeup_claims FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_wakeup_claims FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
REVOKE ALL ON agent_wakeup_claims FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT,UPDATE ON agent_wakeup_claims TO app;
REVOKE ALL ON FUNCTION app.require_wakeup_claim_start(),app.restrict_wakeup_claim_update()
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_wakeup_claim_start(),app.restrict_wakeup_claim_update()
  TO app;
COMMENT ON TABLE agent_wakeup_claims IS
  'PLAN68 K06 claim per due wakeup occurrence: lease/generation/attempts and the one linked run.';

-- A monitoring recheck keeps the case in monitoring with a new next check. 0051 forbade every
-- monitoring self-update; this re-applies the 0051 body unchanged except for one narrow branch:
-- only next_check_at moves (to a non-null time), run_refs/evidence_refs may only grow, and every
-- other column stays equal. Nothing else may use a monitoring self-update.
CREATE OR REPLACE FUNCTION app.restrict_manager_case_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.case_id IS DISTINCT FROM OLD.case_id
     OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.store_id IS DISTINCT FROM OLD.store_id
     OR NEW.kind IS DISTINCT FROM OLD.kind
     OR NEW.feature_id IS DISTINCT FROM OLD.feature_id
     OR NEW.primary_capability_id IS DISTINCT FROM OLD.primary_capability_id
     OR NEW.source_type IS DISTINCT FROM OLD.source_type
     OR NEW.source_ref IS DISTINCT FROM OLD.source_ref
     OR NEW.source_fingerprint IS DISTINCT FROM OLD.source_fingerprint
     OR NEW.goal_ref IS DISTINCT FROM OLD.goal_ref
     OR NEW.opened_at IS DISTINCT FROM OLD.opened_at
  THEN
    RAISE EXCEPTION 'manager case identity and source are immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.version <> OLD.version + 1 THEN
    RAISE EXCEPTION 'manager case update requires version CAS' USING ERRCODE='40001';
  END IF;
  -- canonical_refs is the *current* plan/fact set, not an audit link: revise-plan
  -- swaps a superseded plan ref out (and preserves it in evidence_refs), so it is
  -- deliberately excluded from the append-only guarantee below.
  IF NOT OLD.run_refs <@ NEW.run_refs
     OR NOT OLD.approval_refs <@ NEW.approval_refs
     OR NOT OLD.outbox_refs <@ NEW.outbox_refs
     OR NOT OLD.receipt_refs <@ NEW.receipt_refs
     OR NOT OLD.evidence_refs <@ NEW.evidence_refs
  THEN
    RAISE EXCEPTION 'manager case authority and evidence links are append-only'
      USING ERRCODE='42501';
  END IF;
  IF NOT (CASE OLD.lifecycle
    WHEN 'detected' THEN NEW.lifecycle IN ('assessing','cancelled')
    WHEN 'assessing' THEN NEW.lifecycle IN ('planned','cancelled','failed','needs_takeover')
    -- 'planned' self-transition is revise-plan superseding the current plan.
    WHEN 'planned' THEN NEW.lifecycle IN (
      'planned','awaiting_approval','executing','monitoring','cancelled','failed',
      'needs_takeover'
    )
    WHEN 'awaiting_approval' THEN NEW.lifecycle IN (
      'executing','cancelled','failed','needs_takeover'
    )
    WHEN 'executing' THEN NEW.lifecycle IN ('monitoring','resolved','failed','needs_takeover')
    WHEN 'monitoring' THEN NEW.lifecycle IN ('executing','resolved','failed','needs_takeover')
      -- PLAN68 K06: the recheck's next round, nothing else.
      OR (NEW.lifecycle = 'monitoring'
        AND NEW.next_check_at IS NOT NULL
        AND NEW.next_check_at IS DISTINCT FROM OLD.next_check_at
        AND (to_jsonb(NEW) - ARRAY['version','updated_at','next_check_at','run_refs',
                                   'evidence_refs'])
          = (to_jsonb(OLD) - ARRAY['version','updated_at','next_check_at','run_refs',
                                   'evidence_refs']))
    -- After a takeover stopped automation the owner may either resume read-only
    -- monitoring ('monitoring', no external effect) or supersede the remaining
    -- plan via revise-plan ('planned'); both are exposed by _available_actions.
    WHEN 'needs_takeover' THEN NEW.lifecycle IN (
      'assessing','cancelled','monitoring','planned'
    )
    WHEN 'failed' THEN NEW.lifecycle = 'needs_takeover'
    WHEN 'resolved' THEN NEW.lifecycle = 'assessing'
    WHEN 'cancelled' THEN false
    ELSE false
  END) THEN
    RAISE EXCEPTION 'invalid manager case lifecycle transition' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;

-- K05 invariant kept: no writer may move a monitoring case's next check under the ledger. A
-- monitoring self-update must, by commit time, leave exactly the ledger's active commitment at
-- the case's current next_check_at (the recheck supersedes it in the same transaction).
CREATE OR REPLACE FUNCTION app.require_recheck_commitment()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM manager_cases mc
      JOIN agent_wakeup_commitments w
        ON w.tenant_id=mc.tenant_id AND w.subject_kind='manager_case'
       AND w.subject_id=mc.case_id AND w.purpose='case_monitoring_recheck'
       AND w.status='active' AND w.due_at=mc.next_check_at
      WHERE mc.tenant_id=NEW.tenant_id AND mc.case_id=NEW.case_id) THEN
    RAISE EXCEPTION 'a monitoring next check must match the active wakeup commitment'
      USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER manager_case_recheck_matches_ledger
  AFTER UPDATE OF next_check_at ON manager_cases
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW
  WHEN (OLD.lifecycle='monitoring' AND NEW.lifecycle='monitoring'
    AND OLD.next_check_at IS DISTINCT FROM NEW.next_check_at)
  EXECUTE FUNCTION app.require_recheck_commitment();
REVOKE ALL ON FUNCTION app.require_recheck_commitment() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_recheck_commitment() TO app;
