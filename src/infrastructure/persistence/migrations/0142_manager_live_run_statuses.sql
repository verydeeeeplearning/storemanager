-- PLAN68 K04: a manager run is live while the tick drives it, in every live status.
-- The run factory creates runs as 'created' and the tick claim keeps that status while it
-- drives the first step. These three guards only accepted 'planning'/'running' (the shape
-- of earlier controlled test allocations), so a real factory run was rejected as stale.
-- The live set now matches the kernel definition used since 0033/0047. Only that status
-- condition changes; each body is otherwise the 0140 definition (diff-checked).

CREATE OR REPLACE FUNCTION app.validate_accepted_decision_handoff()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s JOIN graph_runs g
      ON g.tenant_id=s.tenant_id AND g.run_id=s.producer_run_id
      JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id
      JOIN agent_manager_events e ON e.tenant_id=NEW.tenant_id AND e.event_id=NEW.event_id
      WHERE s.tenant_id=NEW.tenant_id AND s.snapshot_id=(NEW.payload->>'producer_handoff_ref')::uuid
        AND NEW.subject_kind='case' AND NEW.subject_id=s.case_id AND NEW.store_id=s.store_id
        AND NEW.producer_run_id=s.producer_run_id AND NEW.producer_run_version=s.producer_run_version
        AND NEW.payload->>'supersedes_decision_id'=s.initial_decision_id::text
        AND g.snapshot_schema_version=4 AND (
          (g.capability<>'mgr01' AND g.run_version=s.producer_run_version) OR
          (g.capability='mgr01' AND g.stop_requested_at IS NULL AND (
            (g.status IN ('created','context_loading','planning','running','resuming') AND g.run_version=s.producer_run_version
              AND g.lease_owner IS NOT NULL AND g.lease_expires_at>clock_timestamp()) OR
            (g.status='completed' AND g.termination_reason='completed'
              AND g.lease_owner IS NULL AND g.lease_expires_at IS NULL
              AND g.run_version>=s.producer_run_version))))
        AND g.runtime_identity->'authority_context'->>'manager_subject_kind'='intent_draft'
        AND g.runtime_identity->'authority_context'->>'manager_subject_id'=s.intent_id::text
        AND g.runtime_identity->'authority_context'->>'manager_draft_preview_hash'=s.review_hash
        AND g.runtime_identity->>'actor_id'=s.accepted_by::text
        AND c.source_type='manager_intent' AND c.goal_ref='accepted-intent:'||s.snapshot_id::text
        AND NEW.payload->'policy'=s.payload->'reviewed_payload'->'policy'
        AND NEW.payload->>'compiled_authorization_digest'=s.payload->'reviewed_payload'->>'compiled_authorization_digest'
        AND e.store_id=NEW.store_id AND e.event_type='decision.accepted'
        AND e.aggregate_ref='decision:'||NEW.decision_id::text AND e.aggregate_version=NEW.decision_version
        AND e.payload_ref='decision:'||NEW.decision_id::text AND e.payload_hash=NEW.payload_hash
        AND e.policy_ref=NEW.payload->'policy'->>'policy_ref' AND e.occurred_at=(NEW.payload->>'created_at')::timestamptz
        AND e.actor_ref=app.current_actor_id() AND e.recorded_by=app.current_actor_id()
        AND e.recorded_by_kind=current_setting('app.manager_principal_kind',true)
        AND e.actor_kind=CASE WHEN current_setting('app.manager_principal_kind',true)='human' THEN 'product_user' ELSE 'platform_service' END) THEN
    RAISE EXCEPTION 'accepted producer handoff/audit differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app.require_manager_interpretation_claim()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  item jsonb;
  target text;
  prepared_at timestamptz;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_message_processing p
      JOIN agent_conversation_messages m ON m.tenant_id=p.tenant_id AND m.message_id=p.message_id
      JOIN agent_conversation_contents content ON content.tenant_id=m.tenant_id AND content.content_id=m.content_id
      JOIN agent_conversations c ON c.tenant_id=m.tenant_id AND c.conversation_id=m.conversation_id
      JOIN graph_runs r ON r.tenant_id=p.tenant_id AND r.run_id=NEW.producer_run_id
      WHERE p.tenant_id=NEW.tenant_id AND p.message_id=NEW.message_id
        AND p.status='processing' AND p.claim_generation=NEW.claim_generation
        AND p.lease_until>clock_timestamp() AND m.role='user'
        AND c.conversation_id=NEW.conversation_id AND c.owner_actor_id=NEW.owner_actor_id
        AND c.status='active' AND content.expires_at>clock_timestamp()
        AND NEW.created_at>=m.created_at AND NEW.created_at<=clock_timestamp()
        AND NEW.expires_at<=LEAST(c.expires_at,content.expires_at)
        AND r.capability='mgr01' AND r.status IN ('created','context_loading','planning','running','resuming') AND r.snapshot_schema_version=4
        AND r.run_version=NEW.producer_run_version AND r.lease_owner IS NOT NULL
        AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
        AND r.runtime_identity->>'tenant_id'=NEW.tenant_id::text
        AND r.runtime_identity->>'run_id'=NEW.producer_run_id::text
        AND r.runtime_identity->>'actor_id'=NEW.owner_actor_id::text
        AND r.runtime_identity->>'caller_actor_id'=NEW.owner_actor_id::text
        AND r.runtime_identity->>'auth_type'='on_behalf_of'
        AND r.runtime_identity->>'actor_role' IN ('owner','hq_admin','store_manager')
        AND (r.runtime_identity->>'store_id') IS NOT DISTINCT FROM (NEW.payload->'scope'->>'store_id')
        AND r.runtime_identity->'authority_context'->>'manager_stage'='interpret'
        AND r.runtime_identity->'authority_context'->>'manager_instruction_ref'='manager.intake.v1'
        AND r.runtime_identity->'authority_context'->>'manager_feature_id' IS NULL
        AND r.runtime_identity->'authority_context'->>'manager_message_id'=NEW.message_id::text
        AND (r.runtime_identity->'authority_context'->>'manager_claim_generation')::integer=NEW.claim_generation
        AND r.runtime_identity->'authority_context'->>'manager_input_sha256'=NEW.input_sha256
        AND r.runtime_identity->'authority_context'->>'manager_processor_owner'=p.lease_owner
        AND (r.runtime_identity->'authority_context'->>'manager_input_expires_at')::timestamptz=NEW.expires_at
        AND ((NEW.payload->'scope'->>'store_id') IS NULL OR EXISTS(
          SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=NEW.tenant_id
            AND s.conversation_id=NEW.conversation_id
            AND s.store_id::text=NEW.payload->'scope'->>'store_id'))
        AND r.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1'
        AND r.policy_snapshot->>'trace_policy_ref'='metrics-only-v1'
        AND r.policy_snapshot->>'delegation_policy_ref'='delegation-policy:not-a-delegated-run'
        AND r.policy_snapshot->'allowed_tools'='{}'::jsonb
        AND r.policy_snapshot->'allowed_a0_actions'='[]'::jsonb) THEN
    RAISE EXCEPTION 'classification requires live private source and interpretation producer' USING ERRCODE='40001';
  END IF;
  SELECT (r.runtime_identity->'authority_context'->>'manager_input_prepared_at')::timestamptz
    INTO prepared_at FROM graph_runs r WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.producer_run_id;
  FOR item IN SELECT jsonb_array_elements(NEW.payload->'items') LOOP
    IF NOT COALESCE(jsonb_typeof(item)='object'
        AND item-ARRAY['kind','workload','work_summary','target_refs','ambiguity_codes','due_at','business_date']='{}'::jsonb
        AND item->>'kind' IN ('question','task','responsibility','change','stop')
        AND item->>'workload' IN ('staffing','margin','grants','unsupported')
        AND jsonb_typeof(item->'work_summary')='string'
        AND octet_length(item->>'work_summary') BETWEEN 1 AND 2000
        AND btrim(item->>'work_summary')<>''
        AND jsonb_typeof(item->'target_refs')='array'
        AND jsonb_array_length(item->'target_refs')<=100
        AND jsonb_typeof(item->'ambiguity_codes')='array'
        AND jsonb_array_length(item->'ambiguity_codes')<=20
        AND (NOT item ? 'business_date' OR item->'business_date'='null'::jsonb OR (jsonb_typeof(item->'business_date')='string' AND item->>'business_date' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND (item->>'business_date')::date IS NOT NULL))
        AND (item->'due_at'='null'::jsonb OR (jsonb_typeof(item->'due_at')='string'
          AND item->>'due_at' ~ '(Z|[+-][0-9]{2}:[0-9]{2})$'
          AND (item->>'due_at')::timestamptz>prepared_at)),false) THEN
      RAISE EXCEPTION 'classification item requires bounded typed fields' USING ERRCODE='23503';
    END IF;
    IF EXISTS(SELECT 1 FROM jsonb_array_elements(item->'ambiguity_codes') code
        WHERE jsonb_typeof(code)<>'string' OR code#>>'{}' !~ '^[a-z][a-z0-9_.]{0,63}$')
      OR (SELECT count(DISTINCT code) FROM jsonb_array_elements(item->'ambiguity_codes') code)
        <>jsonb_array_length(item->'ambiguity_codes')
      OR (SELECT count(DISTINCT ref) FROM jsonb_array_elements(item->'target_refs') ref)
        <>jsonb_array_length(item->'target_refs') THEN
      RAISE EXCEPTION 'classification item references must be bounded and unique' USING ERRCODE='23503';
    END IF;
    -- Canonical interpretation inputs currently expose only these private store options.
    -- New menu/staff/case source options need an explicit forward contract change.
    FOR target IN SELECT jsonb_array_elements_text(item->'target_refs') LOOP
      IF NOT EXISTS(SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=NEW.tenant_id
          AND s.conversation_id=NEW.conversation_id AND target='store:'||s.store_id::text
          AND ((NEW.payload->'scope'->>'store_id') IS NULL
            OR s.store_id::text=NEW.payload->'scope'->>'store_id')) THEN
        RAISE EXCEPTION 'classification item target differs from its prepared private scope' USING ERRCODE='23503';
      END IF;
    END LOOP;
  END LOOP;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app.require_manager_plan_result_claim()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  authority jsonb;
  policy jsonb;
  ref text;
  feature text;
  expected_result text;
  prepared_at timestamptz;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM graph_runs r JOIN agent_message_processing p
      ON p.tenant_id=r.tenant_id AND p.message_id=NEW.message_id
      WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id
        AND r.capability='mgr01' AND r.status IN ('created','context_loading','planning','running','resuming')
        AND r.run_version=NEW.producer_run_version AND r.lease_owner IS NOT NULL
        AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
        AND p.conversation_id=NEW.conversation_id AND p.status='processing'
        AND p.claim_generation=NEW.claim_generation AND p.lease_until>clock_timestamp()
        AND r.runtime_identity->>'actor_id'=NEW.owner_actor_id::text
        AND r.runtime_identity->>'auth_type'='on_behalf_of'
        AND r.runtime_identity->'authority_context'->>'manager_stage'='plan'
        AND r.runtime_identity->'authority_context'->>'manager_message_id'=NEW.message_id::text
        AND r.runtime_identity->'authority_context'->>'manager_processor_owner'=p.lease_owner
        AND (r.runtime_identity->'authority_context'->>'manager_claim_generation')::integer=NEW.claim_generation
        AND r.runtime_identity->'authority_context'->>'manager_input_sha256'=NEW.input_sha256
        AND r.runtime_identity->'authority_context'->>'manager_draft_preview_hash'=NEW.preview_hash
        AND (r.runtime_identity->'authority_context'->>'manager_input_expires_at')::timestamptz=NEW.expires_at
        AND r.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1'
        AND r.policy_snapshot->>'trace_policy_ref'='metrics-only-v1') THEN
    RAISE EXCEPTION 'private plan result requires live producer and message claim' USING ERRCODE='40001';
  END IF;
  SELECT r.runtime_identity->'authority_context',r.policy_snapshot INTO authority,policy
    FROM graph_runs r WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id;
  feature:=authority->>'manager_feature_id';
  SELECT e.observed_at INTO prepared_at
    FROM agent_manager_work_evidence e
    WHERE e.tenant_id=NEW.tenant_id AND e.evidence_id::text=authority->>'manager_evidence_id'
      AND e.message_id=NEW.message_id AND e.owner_actor_id=NEW.owner_actor_id;
  IF NOT COALESCE(
      NEW.payload ?& ARRAY['action_kind','basis_refs','tool_name','arguments','expected_result_ref',
        'reason_code','confidence_basis','missing_inputs','wait_condition','next_check_at']
      AND NEW.payload-ARRAY['action_kind','basis_refs','tool_name','arguments','expected_result_ref',
        'reason_code','confidence_basis','missing_inputs','wait_condition','next_check_at']='{}'::jsonb
      AND jsonb_typeof(NEW.payload->'missing_inputs')='array'
      AND jsonb_typeof(NEW.payload->'basis_refs')='array',false) THEN
    RAISE EXCEPTION 'private plan candidate requires exact typed envelope' USING ERRCODE='23503';
  END IF;
  expected_result:=CASE feature WHEN 'F03' THEN 'result:staffing_assessment'
    WHEN 'F05' THEN 'result:margin_assessment' WHEN 'F06' THEN 'result:grant_assessment' END;
  IF NOT COALESCE(expected_result IS NOT NULL
      AND NEW.payload->>'expected_result_ref'=expected_result
      AND NEW.payload->>'action_kind' IN ('read','compute','request_missing_input','propose_action','wait','recheck','escalate','completion_candidate')
      AND jsonb_typeof(NEW.payload->'basis_refs')='array'
      AND jsonb_array_length(NEW.payload->'basis_refs') BETWEEN 1 AND 100
      AND NEW.payload->'arguments'='{}'::jsonb
      AND NEW.payload->>'reason_code' IN ('need_evidence','missing_input','await_event','review_needed','evidence_complete','unsupported','conflict','human_decision','recheck_due')
      AND NEW.payload->>'confidence_basis' IN ('observed','partial','missing'),false) THEN
    RAISE EXCEPTION 'private plan candidate violates its bounded source/options' USING ERRCODE='23503';
  END IF;
  IF (SELECT count(DISTINCT refs.value)
      FROM jsonb_array_elements(NEW.payload->'basis_refs') AS refs(value))
      <>jsonb_array_length(NEW.payload->'basis_refs')
    OR (SELECT count(DISTINCT inputs.value)
      FROM jsonb_array_elements(NEW.payload->'missing_inputs') AS inputs(value))
      <>jsonb_array_length(NEW.payload->'missing_inputs')
    OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.payload->'missing_inputs') AS inputs(value)
      WHERE jsonb_typeof(inputs.value)<>'string' OR inputs.value#>>'{}' NOT IN
        ('input:cost_coverage','input:sales_coverage','input:staff_response','input:date',
         'input:target','input:grant_source','input:human_decision'))
    OR (NEW.payload->>'action_kind'='request_missing_input'
      AND jsonb_array_length(NEW.payload->'missing_inputs')=0) THEN
    RAISE EXCEPTION 'private plan candidate references must be bounded and unique' USING ERRCODE='23503';
  END IF;
  IF NOT COALESCE(
      (NEW.payload->>'action_kind'='wait' AND jsonb_typeof(NEW.payload->'wait_condition')='string'
        AND NEW.payload->>'wait_condition' IN ('new_evidence','human_reply'))
      OR (NEW.payload->>'action_kind'<>'wait' AND NEW.payload->'wait_condition'='null'::jsonb),false) THEN
    RAISE EXCEPTION 'private plan wait requires its bounded condition' USING ERRCODE='23503';
  END IF;
  IF NEW.payload->>'action_kind'='recheck' THEN
    IF NOT COALESCE(jsonb_typeof(NEW.payload->'next_check_at')='string'
      AND NEW.payload->>'next_check_at' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?(Z|[+-][0-9]{2}:[0-9]{2})$'
      AND prepared_at IS NOT NULL,false) THEN
      RAISE EXCEPTION 'private plan recheck requires an aware time' USING ERRCODE='23503';
    END IF;
    IF (NEW.payload->>'next_check_at')::timestamptz<=prepared_at THEN
      RAISE EXCEPTION 'private plan recheck must follow its prepared evidence' USING ERRCODE='23503';
    END IF;
  ELSIF NEW.payload->'next_check_at' IS DISTINCT FROM 'null'::jsonb THEN
    RAISE EXCEPTION 'only recheck can carry a next check time' USING ERRCODE='23503';
  END IF;
  FOR ref IN SELECT jsonb_array_elements_text(NEW.payload->'basis_refs') LOOP
    IF NOT COALESCE(ref='manager-message:'||NEW.message_id::text
      OR ref='manager-work-evidence:'||(authority->>'manager_evidence_id'),false) THEN
      RAISE EXCEPTION 'private plan candidate invented basis' USING ERRCODE='23503';
    END IF;
  END LOOP;
  IF NEW.payload->>'action_kind' IN ('read','compute') THEN
    IF NOT COALESCE(jsonb_typeof(NEW.payload->'tool_name')='string'
      AND (policy->'allowed_tools'->>(NEW.payload->>'tool_name'))=
      CASE NEW.payload->>'action_kind' WHEN 'read' THEN 'R0' ELSE 'R2' END
      AND ((feature='F03' AND NEW.payload->>'tool_name'='manager_schedule_context')
        OR (feature='F05' AND NEW.payload->>'tool_name' IN ('manager_margin_evidence','manager_margin_compute'))
        OR (feature='F06' AND NEW.payload->>'tool_name'='manager_grant_context')),false) THEN
      RAISE EXCEPTION 'private plan candidate exceeds frozen tools' USING ERRCODE='23503';
    END IF;
  ELSIF NEW.payload->'tool_name' IS DISTINCT FROM 'null'::jsonb THEN
    RAISE EXCEPTION 'non-tool private plan candidate carries tool' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
