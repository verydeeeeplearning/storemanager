-- Internal assignment of recorded arrivals has its own current standing grant.
-- Intake permission does not grant this write, and this write never grants ordering.
ALTER TABLE agent_manager_action_choices
  DROP CONSTRAINT agent_manager_action_choices_tool_name_check,
  ADD CONSTRAINT agent_manager_action_choices_tool_name_check CHECK(tool_name IN (
    'manager_schedule_context','manager_margin_evidence','manager_margin_compute',
    'manager_grant_context','manager_inventory_context','schedule_check','record_result',
    'complete_case','ask_owner','handover'));
DO $$
DECLARE installed text; anchor text:='''manager_grant_context'') THEN ''R0''';
BEGIN
  SELECT pg_get_functiondef('app.require_manager_action_choice()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'inventory action-choice guard anchor differs from its installed definition';
  END IF;
  EXECUTE replace(installed,anchor,'''manager_grant_context'',''manager_inventory_context'') THEN ''R0''');
END $$;

ALTER TABLE inventory_supply_apportionments
  ADD COLUMN authority_basis text NOT NULL DEFAULT 'human_command',
  ADD COLUMN case_id uuid,
  ADD COLUMN producer_run_version integer,
  ADD COLUMN producer_lease_owner text,
  ADD COLUMN tool_call_ref text,
  ADD COLUMN delegation_policy_refs text[] NOT NULL DEFAULT '{}',
  ADD COLUMN authorization_digest text,
  ADD FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  ADD CONSTRAINT inventory_apportionment_authority_shape CHECK(
    (authority_basis='human_command' AND created_by_run_id IS NULL AND case_id IS NULL
      AND producer_run_version IS NULL AND producer_lease_owner IS NULL AND tool_call_ref IS NULL
      AND cardinality(delegation_policy_refs)=0 AND authorization_digest IS NULL)
    OR (authority_basis='standing_delegation' AND created_by_run_id IS NOT NULL AND case_id IS NOT NULL
      AND producer_run_version IS NOT NULL AND producer_run_version>=1
      AND producer_lease_owner IS NOT NULL AND length(btrim(producer_lease_owner))>0
      AND tool_call_ref IS NOT NULL AND length(btrim(tool_call_ref)) BETWEEN 1 AND 200
      AND cardinality(delegation_policy_refs)>0 AND authorization_digest IS NOT NULL
      AND authorization_digest ~ '^sha256:[a-f0-9]{64}$')
  );
CREATE UNIQUE INDEX inventory_apportionment_native_call
  ON inventory_supply_apportionments(tenant_id,created_by_run_id,tool_call_ref)
  WHERE created_by_run_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.require_inventory_apportionment_authority() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE v delegation_policy_versions; granted boolean:=false; refs text[]:='{}';
  key text; run graph_runs; action text:='inventory_received_stock_apportion';
BEGIN
  IF NEW.authority_basis='human_command' THEN RETURN NEW; END IF;
  -- The same sorted serialization keys as compile_for_effect_from_cursor.
  FOR key IN SELECT k FROM unnest(ARRAY[
    NEW.tenant_id::text||':TENANT:*:*',
    NEW.tenant_id::text||':STORE:'||NEW.store_id::text||':*',
    NEW.tenant_id::text||':FEATURE:*:F07',
    NEW.tenant_id::text||':STORE_FEATURE:'||NEW.store_id::text||':F07',
    NEW.tenant_id::text||':delegation-revocation']) k ORDER BY k LOOP
    PERFORM pg_advisory_xact_lock_shared(hashtextextended(key,0));
  END LOOP;
  PERFORM 1 FROM manager_cases c WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.case_id
    AND c.store_id=NEW.store_id AND c.feature_id='F07' AND c.owner_kind='agent'
    AND c.effect_capability='INTERNAL_WRITE' AND c.source_type='manager_derived_task'
    AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring') FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'inventory assignment requires its current agent-owned inventory Case' USING ERRCODE='42501';
  END IF;
  SELECT * INTO run FROM graph_runs WHERE tenant_id=NEW.tenant_id AND run_id=NEW.created_by_run_id FOR SHARE;
  IF NOT FOUND OR run.capability<>'mgr01' OR run.run_version<>NEW.producer_run_version
    OR run.lease_owner IS DISTINCT FROM NEW.producer_lease_owner
    OR run.lease_expires_at IS NULL OR run.lease_expires_at<=clock_timestamp()
    OR run.stop_requested_at IS NOT NULL
    OR run.status NOT IN ('created','context_loading','planning','running','resuming','dispatching')
    OR run.runtime_identity->>'store_id' IS DISTINCT FROM NEW.store_id::text
    OR run.runtime_identity->>'caller_actor_id' IS DISTINCT FROM NEW.created_by
    OR run.runtime_identity->'authority_context'->>'manager_case_id' IS DISTINCT FROM NEW.case_id::text
    OR run.runtime_identity->'authority_context'->>'manager_stage' IS DISTINCT FROM 'agent'
    OR run.runtime_identity->'authority_context'->>'acting_for_role' IS DISTINCT FROM app.current_actor_role()
    OR NOT EXISTS(SELECT 1 FROM agent_manager_case_run_bindings b
      JOIN agent_manager_wakeups w ON w.tenant_id=b.tenant_id AND w.run_id=b.run_id
      JOIN agent_manager_derived_tasks task ON task.tenant_id=b.tenant_id AND task.task_id=b.derived_task_id
      WHERE b.tenant_id=NEW.tenant_id AND b.run_id=NEW.created_by_run_id AND b.case_id=NEW.case_id
        AND b.store_id=NEW.store_id AND b.expires_at>clock_timestamp()
        AND task.child_case_id=NEW.case_id AND task.acting_for_actor_id::text=NEW.created_by
        AND task.expires_at>clock_timestamp() AND w.kind='derived_task'
        AND w.subject_id=NEW.case_id AND w.source_id=task.task_id
        AND w.acting_for_actor_id::text=NEW.created_by AND w.acting_for_role=app.current_actor_role()
        AND w.expires_at>clock_timestamp())
    OR NOT EXISTS(SELECT 1 FROM proactive_service_principals p WHERE p.tenant_id=NEW.tenant_id
      AND p.active AND run.runtime_identity->>'actor_id'=p.principal_id::text
      AND run.runtime_identity->>'actor_role'='platform_service_account'
      AND run.runtime_identity->>'auth_type'='platform_service_account'
      AND run.runtime_identity->'authority_context'->>'service_credential_version'=p.credential_version
      AND run.runtime_identity->'authority_context'->>'service_revocation_epoch'=p.revocation_epoch::text) THEN
    RAISE EXCEPTION 'inventory assignment requires its exact current service lease' USING ERRCODE='42501';
  END IF;
  FOR v IN SELECT * FROM (
    SELECT DISTINCT ON (scope_kind,store_id,feature_id) * FROM delegation_policy_versions
      WHERE tenant_id=NEW.tenant_id AND effective_from<=clock_timestamp()
      ORDER BY scope_kind,store_id,feature_id,version DESC
    ) current WHERE (store_id IS NULL OR store_id=NEW.store_id)
      AND (feature_id IS NULL OR feature_id='F07')
      AND (expires_at IS NULL OR expires_at>clock_timestamp()) LOOP
    refs:=array_append(refs,'delegation-policy:'||v.policy_id::text||':v'||v.version::text);
    IF action=ANY(v.forbidden_actions) THEN
      RAISE EXCEPTION 'inventory assignment is currently prohibited' USING ERRCODE='42501';
    END IF;
    IF action=ANY(v.allowed_a0_actions) THEN granted:=true; END IF;
  END LOOP;
  IF NOT granted OR NOT (refs @> NEW.delegation_policy_refs AND refs <@ NEW.delegation_policy_refs)
    OR EXISTS(SELECT 1 FROM (SELECT forbidden_actions FROM delegation_policy_revocations
      WHERE tenant_id=NEW.tenant_id ORDER BY revocation_epoch DESC LIMIT 1) overlay
      WHERE action=ANY(overlay.forbidden_actions)) THEN
    RAISE EXCEPTION 'inventory assignment requires all current delegation evidence' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_supply_apportionment_authority BEFORE INSERT ON inventory_supply_apportionments
  FOR EACH ROW EXECUTE FUNCTION app.require_inventory_apportionment_authority();
REVOKE ALL ON FUNCTION app.require_inventory_apportionment_authority() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_inventory_apportionment_authority() TO app;

UPDATE tenant_policies p SET allowed_tools=(
  SELECT jsonb_agg(tool ORDER BY tool) FROM (
    SELECT DISTINCT value AS tool FROM jsonb_array_elements_text(p.allowed_tools)
    UNION SELECT 'manager_apportion_received_stock'
  ) tools
) WHERE p.allowed_tools ? 'manager_inventory_context'
  AND NOT p.allowed_tools ? 'manager_apportion_received_stock';

-- A recorded native inventory effect can enter result recording, without claiming goal success.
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
        AND w.subject_id=NEW.case_id
        AND w.kind IN ('scheduled','source_receipt','responsibility_round','morning_check','derived_task')
        AND r.runtime_identity->'authority_context'->>'manager_case_id'=NEW.case_id::text
        AND c.store_id=NEW.store_id AND c.owner_kind='agent' AND c.version=NEW.before_version
        AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring')
        AND (
          NEW.after_version=NEW.before_version+1
          OR (NEW.action IN ('ask_owner','handover') AND c.lifecycle='detected'
              AND NEW.after_version=NEW.before_version+2)
          OR (NEW.action='record_result' AND ((c.effect_capability='READ_ONLY' OR (c.effect_capability='INTERNAL_WRITE'
              AND c.feature_id='F07' AND c.source_type='manager_derived_task' AND EXISTS(
                SELECT 1 FROM inventory_supply_apportionments inventory
                WHERE inventory.tenant_id=c.tenant_id AND inventory.case_id=c.case_id
                  AND inventory.created_by_run_id=NEW.run_id
                  AND inventory.authority_basis='standing_delegation')))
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
