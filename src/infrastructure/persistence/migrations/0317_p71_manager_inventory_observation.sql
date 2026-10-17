-- R3-B: the existing manager can observe inventory using the canonical stock reconciliation.
-- This enables read-only assessment and delegated intake, never supplier execution authority.

-- Retired typed-pipeline functions stay absent; only current native contracts follow.

-- Prior contract: 0186_plan70_manager_agent_followups.sql
CREATE OR REPLACE FUNCTION app.require_manager_agent_case_tool_receipt()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.created_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR NOT EXISTS(
      SELECT 1 FROM graph_runs r
      JOIN proactive_service_principals p ON p.tenant_id=r.tenant_id
      JOIN agent_manager_wakeups w ON w.tenant_id=r.tenant_id AND w.run_id=r.run_id
      JOIN manager_cases c ON c.tenant_id=r.tenant_id AND c.case_id=NEW.case_id
      WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id AND r.capability='mgr01'
        AND r.run_version=NEW.producer_run_version AND r.lease_owner=NEW.producer_lease_owner
        AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
        AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
        AND p.active AND r.runtime_identity->>'actor_id'=p.principal_id::text
        AND r.runtime_identity->>'actor_role'='platform_service_account'
        AND r.runtime_identity->>'auth_type'='platform_service_account'
        AND r.runtime_identity->>'store_id'=NEW.store_id::text
        AND r.runtime_identity->>'caller_actor_id'=NEW.acting_for_actor_id::text
        AND r.runtime_identity->'authority_context'->>'manager_stage'='agent'
        AND r.runtime_identity->'authority_context'->>'acting_for_role'=NEW.acting_for_role
        AND r.runtime_identity->'authority_context'->>'service_credential_version'=p.credential_version
        AND r.runtime_identity->'authority_context'->>'service_revocation_epoch'=p.revocation_epoch::text
        AND w.acting_for_actor_id=NEW.acting_for_actor_id AND w.acting_for_role=NEW.acting_for_role
        AND w.store_id=NEW.store_id AND w.expires_at>clock_timestamp()
        AND w.subject_id=NEW.case_id AND w.kind IN ('scheduled','source_receipt')
        AND r.runtime_identity->'authority_context'->>'manager_case_id'=NEW.case_id::text
        AND c.store_id=NEW.store_id AND c.owner_kind='agent' AND c.version=NEW.before_version
        AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring')
        AND (
          NEW.after_version=NEW.before_version+1
          OR (NEW.action IN ('ask_owner','handover') AND c.lifecycle='detected'
              AND NEW.after_version=NEW.before_version+2)
          OR (NEW.action='record_result' AND (c.effect_capability='READ_ONLY'
              OR (c.effect_capability='PROPOSAL_ONLY' AND EXISTS(
                SELECT 1 FROM agent_accepted_intent_snapshots s
                JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id
                  AND l.snapshot_id=s.snapshot_id AND l.case_id=s.case_id
                  AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id
                JOIN agent_intent_commands command ON command.tenant_id=s.tenant_id
                  AND command.command_receipt_id=s.command_receipt_id AND command.actor_id=s.accepted_by
                WHERE s.tenant_id=c.tenant_id AND s.case_id=c.case_id AND s.store_id=c.store_id
                  AND s.accepted_by=NEW.acting_for_actor_id AND s.producer_kind='agent'
                  AND s.expires_at>clock_timestamp() AND s.expires_at>=NEW.expires_at
                  AND c.source_ref='accepted-intent:'||s.snapshot_id::text
                  AND c.feature_id IN ('F03','F05','F06','F07')
                  AND s.payload->'reviewed_payload'->>'feature_id'=c.feature_id
                  AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'kind'
                    IN ('task','check')
                  AND s.payload->'reviewed_payload'->'completion_contract'->'required_internal_writes'='[]'::jsonb
                  AND s.payload->'reviewed_payload'->'completion_contract'->'required_external_receipts'='[]'::jsonb
                  AND s.payload->'reviewed_payload'->'completion_contract'->'required_approvals'='[]'::jsonb)))
              AND NEW.result_case->>'lifecycle'='executing'
              AND NEW.after_version=NEW.before_version+
                CASE c.lifecycle WHEN 'detected' THEN 4 WHEN 'assessing' THEN 3 WHEN 'planned' THEN 2 ELSE 1 END)
        )
        AND NEW.result_case->>'case_id'=c.case_id::text
        AND NEW.result_case->>'tenant_id'=c.tenant_id::text
        AND NEW.result_case->>'store_id'=c.store_id::text
        AND (NEW.result_case->>'version')::integer=NEW.after_version
    ) THEN
    RAISE EXCEPTION 'agent case mutation requires its current source owner and run lease'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

-- Prior contract: 0307_p71_standing_acceptance.sql
CREATE OR REPLACE FUNCTION app.require_standing_acceptance_basis()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  feature text; expected text; ref text; v delegation_policy_versions; granted boolean := false;
BEGIN
  feature := NEW.payload->'reviewed_payload'->>'feature_id';
  expected := CASE feature WHEN 'F03' THEN 'accept_schedule_work'
    WHEN 'F05' THEN 'accept_margin_work' WHEN 'F06' THEN 'accept_grant_work' WHEN 'F07' THEN 'accept_inventory_work' END;
  IF expected IS NULL OR NEW.delegation_action IS DISTINCT FROM expected THEN
    RAISE EXCEPTION 'standing acceptance action differs from its feature' USING ERRCODE='23503';
  END IF;
  FOREACH ref IN ARRAY NEW.delegation_policy_refs LOOP
    IF ref !~ '^delegation-policy:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:v[0-9]+$' THEN
      RAISE EXCEPTION 'standing acceptance policy reference is malformed' USING ERRCODE='23503';
    END IF;
    SELECT * INTO v FROM delegation_policy_versions WHERE tenant_id=NEW.tenant_id
      AND policy_id=split_part(ref,':',2)::uuid AND version=substr(split_part(ref,':',3),2)::integer;
    IF NOT FOUND
      OR (v.store_id IS NOT NULL AND v.store_id<>NEW.store_id)
      OR (v.feature_id IS NOT NULL AND v.feature_id<>feature)
      OR v.effective_from>NEW.accepted_at
      OR (v.expires_at IS NOT NULL AND v.expires_at<=NEW.accepted_at) THEN
      RAISE EXCEPTION 'standing acceptance policy is not active for this store and feature'
        USING ERRCODE='23503';
    END IF;
    -- 같은 흐름에 더 새 판이 있으면 낡은 근거입니다. 정책을 쓰는 쪽은 효과가 끝날 때까지 기다리므로
    -- 커밋된 더 새 판은 접수보다 먼저 확정된 것입니다.
    IF EXISTS(SELECT 1 FROM delegation_policy_versions n WHERE n.tenant_id=v.tenant_id
        AND n.policy_id=v.policy_id AND n.version>v.version) THEN
      RAISE EXCEPTION 'standing acceptance relies on a superseded policy version' USING ERRCODE='23503';
    END IF;
    IF NEW.delegation_action=ANY(v.forbidden_actions) THEN
      RAISE EXCEPTION 'standing acceptance action is prohibited' USING ERRCODE='23503';
    END IF;
    IF NEW.delegation_action=ANY(v.allowed_a0_actions) THEN granted := true; END IF;
  END LOOP;
  IF NOT granted THEN
    RAISE EXCEPTION 'standing acceptance has no granting policy version' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;

-- Prior contract: 0308_p71_derived_task_source.sql
CREATE OR REPLACE FUNCTION app.require_delegation_grants(
  p_tenant uuid,p_store uuid,p_feature text,p_action text,p_refs text[],p_at timestamptz)
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  expected text; ref text; v delegation_policy_versions; granted boolean := false;
BEGIN
  expected := CASE p_feature WHEN 'F03' THEN 'accept_schedule_work'
    WHEN 'F05' THEN 'accept_margin_work' WHEN 'F06' THEN 'accept_grant_work' WHEN 'F07' THEN 'accept_inventory_work' END;
  IF expected IS NULL OR p_action IS DISTINCT FROM expected THEN
    RAISE EXCEPTION 'delegation action differs from its feature' USING ERRCODE='23503';
  END IF;
  FOREACH ref IN ARRAY p_refs LOOP
    IF ref !~ '^delegation-policy:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:v[0-9]+$' THEN
      RAISE EXCEPTION 'delegation policy reference is malformed' USING ERRCODE='23503';
    END IF;
    SELECT * INTO v FROM delegation_policy_versions WHERE tenant_id=p_tenant
      AND policy_id=split_part(ref,':',2)::uuid AND version=substr(split_part(ref,':',3),2)::integer;
    IF NOT FOUND
      OR (v.store_id IS NOT NULL AND v.store_id<>p_store)
      OR (v.feature_id IS NOT NULL AND v.feature_id<>p_feature)
      OR v.effective_from>p_at
      OR (v.expires_at IS NOT NULL AND v.expires_at<=p_at) THEN
      RAISE EXCEPTION 'delegation policy is not active for this store and feature'
        USING ERRCODE='23503';
    END IF;
    IF EXISTS(SELECT 1 FROM delegation_policy_versions n WHERE n.tenant_id=v.tenant_id
        AND n.policy_id=v.policy_id AND n.version>v.version) THEN
      RAISE EXCEPTION 'delegation relies on a superseded policy version' USING ERRCODE='23503';
    END IF;
    IF p_action=ANY(v.forbidden_actions) THEN
      RAISE EXCEPTION 'delegation action is prohibited' USING ERRCODE='23503';
    END IF;
    IF p_action=ANY(v.allowed_a0_actions) THEN granted := true; END IF;
  END LOOP;
  IF NOT granted THEN
    RAISE EXCEPTION 'delegation has no granting policy version' USING ERRCODE='23503';
  END IF;
END $$;

ALTER TABLE agent_manager_derived_tasks
  DROP CONSTRAINT agent_manager_derived_tasks_feature_id_check,
  ADD CONSTRAINT agent_manager_derived_tasks_feature_id_check
    CHECK(feature_id IN ('F03','F05','F06','F07')),
  DROP CONSTRAINT agent_manager_derived_tasks_delegation_action_check,
  ADD CONSTRAINT agent_manager_derived_tasks_delegation_action_check
    CHECK(delegation_action IN ('accept_schedule_work','accept_margin_work','accept_grant_work','accept_inventory_work'));
ALTER TABLE manager_goal_plan_steps
  DROP CONSTRAINT manager_goal_plan_steps_feature_id_check,
  ADD CONSTRAINT manager_goal_plan_steps_feature_id_check
    CHECK(feature_id IN ('F03','F05','F06','F07'));
UPDATE tenant_policies p SET allowed_tools=(
  SELECT jsonb_agg(tool ORDER BY tool) FROM (
    SELECT DISTINCT value AS tool FROM jsonb_array_elements_text(p.allowed_tools)
    UNION SELECT 'manager_inventory_context'
  ) tools
) WHERE p.allowed_tools ?| ARRAY['manager_margin_evidence','manager_grant_context','manager_propose_intents']
  AND NOT p.allowed_tools ? 'manager_inventory_context';
