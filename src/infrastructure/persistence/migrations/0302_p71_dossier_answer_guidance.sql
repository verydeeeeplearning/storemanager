-- Preserve the 0186 guard and admit only current dossier-answer guidance refresh.
CREATE OR REPLACE FUNCTION app.restrict_manager_case_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app, pg_temp
AS $$
BEGIN
  -- Only receipt-proven native observations may append refs without changing lifecycle.
  IF NEW.lifecycle=OLD.lifecycle AND NEW.version=OLD.version+1
    AND OLD.run_refs <@ NEW.run_refs AND OLD.evidence_refs <@ NEW.evidence_refs
    AND (to_jsonb(NEW)-ARRAY['version','updated_at','run_refs','evidence_refs'])
      = (to_jsonb(OLD)-ARRAY['version','updated_at','run_refs','evidence_refs'])
    AND EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t
      WHERE t.tenant_id=OLD.tenant_id AND t.case_id=OLD.case_id AND t.store_id=OLD.store_id
        AND t.action='record_result' AND t.before_version<=OLD.version AND t.after_version=NEW.version
        AND t.result_ref=ANY(NEW.evidence_refs) AND t.created_at=NEW.updated_at) THEN
    RETURN NEW;
  END IF;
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
  -- F031 answer refresh changes guidance only, bound to the locked current source.
  IF OLD.source_type='grant_dossier' AND OLD.feature_id='F06'
    AND OLD.effect_capability='PROPOSAL_ONLY' AND NEW.lifecycle=OLD.lifecycle
    AND OLD.lifecycle NOT IN ('resolved','cancelled')
    AND (to_jsonb(NEW)-ARRAY['version','updated_at','next_user_action','freshness','evidence_refs'])
      = (to_jsonb(OLD)-ARRAY['version','updated_at','next_user_action','freshness','evidence_refs'])
    AND (NEW.next_user_action-ARRAY['kind','label'])=(OLD.next_user_action-ARRAY['kind','label'])
    AND (NEW.freshness-ARRAY['observed_at','source_watermark'])=(OLD.freshness-ARRAY['observed_at','source_watermark'])
    AND EXISTS(SELECT 1 FROM grant_dossier_cases c
      WHERE c.tenant_id=OLD.tenant_id AND c.store_id=OLD.store_id
        AND OLD.source_ref='grant-dossier:'||c.case_id::text
        AND c.state IN ('facts_needed','matched_candidate')
        AND c.retention_until>now() AND c.deadline>=now()
        AND EXISTS(SELECT 1 FROM grants_catalog catalog WHERE catalog.id=c.opportunity_id
          AND (catalog.tenant_id IS NULL OR catalog.tenant_id=c.tenant_id)
          AND (catalog.revised_at IS NULL OR catalog.revised_at<=c.created_at))
        AND NOT EXISTS(SELECT 1 FROM grant_dossier_preparations p
          WHERE p.tenant_id=c.tenant_id AND p.parent_case_id=c.case_id)
        AND EXISTS(SELECT 1 FROM current_consent_records consent
          WHERE consent.tenant_id=c.tenant_id AND consent.id=c.consent_record_id
            AND consent.purpose=c.purpose AND consent.channel='product' AND consent.status='granted')
        AND EXISTS(SELECT 1 FROM tenant_memberships creator WHERE creator.tenant_id=c.tenant_id
          AND creator.user_id=c.created_by AND creator.status='active'
          AND creator.role IN ('owner','hq_admin','store_manager')
          AND (creator.store_id=c.store_id OR (creator.store_id IS NULL AND creator.role IN ('owner','hq_admin'))))
        AND NEW.freshness->>'source_watermark'='grant-dossier-v'||c.version::text||':'||c.opportunity_version
        AND (NEW.freshness->>'observed_at')::timestamptz=c.updated_at
        AND NEW.updated_at=greatest(OLD.updated_at,c.updated_at)
        AND EXISTS(SELECT 1 FROM grant_dossier_answers a WHERE a.tenant_id=c.tenant_id AND a.case_id=c.case_id)
        AND EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=c.tenant_id
          AND m.user_id=app.current_actor_id() AND m.status='active'
          AND m.role=app.current_actor_role() AND m.role IN ('owner','hq_admin','store_manager')
          AND (m.store_id=c.store_id OR (m.store_id IS NULL AND m.role IN ('owner','hq_admin'))))
        AND NEW.next_user_action->>'kind'=CASE WHEN c.state='facts_needed' THEN 'PROVIDE_FACTS' ELSE 'REVIEW' END
        AND NEW.next_user_action->>'label'=CASE WHEN c.state='facts_needed' THEN '필요 사실 제공' ELSE '신청 자료 검토' END
        AND NOT EXISTS(SELECT 1 FROM unnest(NEW.evidence_refs) ref WHERE NOT ref=ANY(OLD.evidence_refs)
          AND ref<>c.source_ref AND NOT EXISTS(SELECT 1 FROM grant_dossier_document_selections d
            WHERE d.tenant_id=c.tenant_id AND d.case_id=c.case_id AND d.document_ref=ref))) THEN
    RETURN NEW;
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
