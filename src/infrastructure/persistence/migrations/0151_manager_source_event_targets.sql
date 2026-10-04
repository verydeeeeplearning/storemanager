-- PLAN68 K07: which cases a source receipt reaches, and the data-waiting monitoring switch.
--
-- 1. The inbox stage of the tick runs as the tenant's app role with no human GUC. It cannot read
--    the accepted-intent snapshot or the owner-only work evidence that fixes a case's business
--    date. This lookup answers only that session and returns only what routing needs: the case,
--    its intent, its business date, lifecycle, owner kind, version, the active commitment and
--    whether a recheck round is running now. No source values or snapshot payload leave it.
-- 2. User decision 2026-10-05: when data arrives for an agent-owned case that is detected or
--    assessing, the case starts data-waiting monitoring. 0147's guard is re-applied unchanged
--    except for one narrow branch per state (planned -> monitoring was already allowed): only
--    lifecycle, next_check_at (to a non-null time) and appended evidence_refs change. A deferred
--    trigger requires the ledger's active commitment at that next check by commit time.

CREATE OR REPLACE FUNCTION app.manager_source_event_targets(
  p_tenant uuid, p_store uuid, p_business_date date)
RETURNS TABLE(case_id uuid, intent_id uuid, store_id uuid, business_date date, lifecycle text,
  owner_kind text, version integer, active_commitment_id uuid, round_state text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
#variable_conflict use_column
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'source event target lookup is for the tenant inbox worker only'
      USING ERRCODE='42501';
  END IF;
  RETURN QUERY
  WITH accepted AS (
    SELECT mc.case_id, s.intent_id, s.store_id, s.accepted_by, s.payload, mc.lifecycle,
      mc.owner_kind, mc.version
    FROM manager_cases mc
    JOIN agent_accepted_intent_snapshots s ON s.tenant_id=mc.tenant_id AND s.case_id=mc.case_id
    WHERE mc.tenant_id=p_tenant AND mc.store_id=p_store AND mc.feature_id='F05'
      AND mc.source_type='manager_intent'
      AND mc.source_ref='accepted-intent:'||s.snapshot_id::text
      AND mc.lifecycle NOT IN ('resolved','cancelled','failed')
      AND s.store_id=p_store AND s.expires_at>statement_timestamp()
  ), named AS (
    -- Same rule as work_evidence_business_dates: every bound evidence version must exist and
    -- name the same single date, otherwise the case has no business date. The evidence must
    -- also be what the acceptor can still read (owner and expiry, as in the 0140 RLS), so a
    -- receipt never advances a round that the K06 recheck could not date.
    SELECT a.case_id, e.payload->>'business_date' AS day
    FROM accepted a
    CROSS JOIN LATERAL jsonb_array_elements(a.payload->'reviewed_payload'->'basis') b
    LEFT JOIN agent_manager_work_evidence e
      ON e.tenant_id=p_tenant
     AND e.evidence_id::text=substr(b->>'evidence_ref',length('manager-work-evidence:')+1)
     AND e.evidence_version=(b->>'version')::integer
     AND e.owner_actor_id=a.accepted_by AND e.expires_at>statement_timestamp()
    WHERE starts_with(b->>'evidence_ref','manager-work-evidence:')
  ), dated AS (
    SELECT n.case_id, min(n.day)::date AS day FROM named n GROUP BY n.case_id
    HAVING bool_and(n.day IS NOT NULL) AND count(DISTINCT n.day)=1
  )
  SELECT a.case_id, a.intent_id, a.store_id, d.day, a.lifecycle, a.owner_kind, a.version,
    w.commitment_id,
    CASE
      WHEN k.status='attention' THEN 'attention'
      WHEN k.status='claimed' THEN 'in_progress'
      WHEN k.status='linked' AND NOT EXISTS(SELECT 1 FROM graph_runs r
          WHERE r.tenant_id=k.tenant_id AND r.run_id=k.run_id
            AND r.status IN ('completed','failed','timed_out','budget_exhausted','cancelled',
              'approval_rejected','policy_denied','model_blocked','policy_drift'))
        THEN 'in_progress'
      WHEN k.status='linked' THEN 'attention'
      ELSE 'none'
    END
  FROM accepted a
  JOIN dated d ON d.case_id=a.case_id AND d.day=p_business_date
  LEFT JOIN agent_wakeup_commitments w
    ON w.tenant_id=p_tenant AND w.subject_kind='manager_case' AND w.subject_id=a.case_id
   AND w.purpose='case_monitoring_recheck' AND w.status='active'
  LEFT JOIN agent_wakeup_claims k ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id
  ORDER BY a.case_id;
END $$;
REVOKE ALL ON FUNCTION app.manager_source_event_targets(uuid,uuid,date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_source_event_targets(uuid,uuid,date) TO app;

CREATE OR REPLACE FUNCTION app.restrict_manager_case_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app, pg_temp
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
      -- PLAN68 K07: data-waiting monitoring of an agent-owned case, nothing else.
      OR (NEW.lifecycle = 'monitoring' AND OLD.owner_kind = 'agent'
        AND NEW.next_check_at IS NOT NULL
        AND (to_jsonb(NEW) - ARRAY['version','updated_at','lifecycle','next_check_at',
                                   'evidence_refs'])
          = (to_jsonb(OLD) - ARRAY['version','updated_at','lifecycle','next_check_at',
                                   'evidence_refs']))
    WHEN 'assessing' THEN NEW.lifecycle IN ('planned','cancelled','failed','needs_takeover')
      -- PLAN68 K07: the same data-waiting switch.
      OR (NEW.lifecycle = 'monitoring' AND OLD.owner_kind = 'agent'
        AND NEW.next_check_at IS NOT NULL
        AND (to_jsonb(NEW) - ARRAY['version','updated_at','lifecycle','next_check_at',
                                   'evidence_refs'])
          = (to_jsonb(OLD) - ARRAY['version','updated_at','lifecycle','next_check_at',
                                   'evidence_refs']))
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
      -- PLAN68 K06: the recheck's next round, nothing else. K07 moves it earlier the same way.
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

-- The data-waiting switch must leave the ledger's active commitment at the new next check by
-- commit time, exactly like the K06 monitoring self-update.
CREATE CONSTRAINT TRIGGER manager_case_source_wait_matches_ledger
  AFTER UPDATE OF lifecycle ON manager_cases
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW
  WHEN (OLD.lifecycle IN ('detected','assessing') AND NEW.lifecycle='monitoring')
  EXECUTE FUNCTION app.require_recheck_commitment();
