-- PLAN68 M1 gate (2026-10-04): confident question, responsibility, change and stop items have no
-- owner yet, and their missing item result kept the whole message (and its supported task)
-- waiting forever. They now close with the explicit reason 'owner_not_wired'.
-- The function body is 0143's with one added branch; keep both in step with
-- src/domain/entities/manager_message_item_result.py and manager_message_item_results.py.
ALTER TABLE agent_manager_message_item_results
  DROP CONSTRAINT agent_manager_message_item_results_reason_code_check;
ALTER TABLE agent_manager_message_item_results
  ADD CONSTRAINT agent_manager_message_item_results_reason_code_check CHECK(reason_code IN
    ('unsupported','owner_not_wired','target_required','details_required','evidence_required'));

CREATE OR REPLACE FUNCTION app.require_manager_message_item_result()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE item jsonb; valid_reason boolean;
BEGIN
  SELECT i.payload->'items'->NEW.item_index INTO item FROM agent_message_interpretations i
    JOIN agent_message_processing p ON p.tenant_id=i.tenant_id AND p.message_id=i.message_id
    JOIN graph_runs r ON r.tenant_id=i.tenant_id AND r.run_id=NEW.producer_run_id
    WHERE i.tenant_id=NEW.tenant_id AND i.message_id=NEW.message_id AND i.claim_generation=NEW.claim_generation
      AND i.conversation_id=NEW.conversation_id AND i.owner_actor_id=NEW.owner_actor_id
      AND i.input_sha256=NEW.input_sha256 AND i.producer_run_id=NEW.producer_run_id
      AND i.expires_at=NEW.expires_at AND NEW.created_at>=i.created_at AND NEW.created_at<=clock_timestamp()
      AND i.expires_at>clock_timestamp() AND p.status='processing' AND p.claim_generation=NEW.claim_generation
      AND p.lease_until>clock_timestamp() AND r.capability='mgr01' AND r.snapshot_schema_version=4
      AND r.status='completed' AND r.termination_reason='completed' AND r.stop_requested_at IS NULL
      AND r.lease_owner IS NULL AND r.lease_expires_at IS NULL AND r.run_version>=NEW.producer_run_version
      AND NEW.producer_run_version>=i.producer_run_version
      AND r.runtime_identity->>'actor_id'=NEW.owner_actor_id::text
      AND r.runtime_identity->>'caller_actor_id'=NEW.owner_actor_id::text
      AND r.runtime_identity->>'auth_type'='on_behalf_of'
      AND r.runtime_identity->'authority_context'->>'manager_stage'='interpret'
      AND r.runtime_identity->'authority_context'->>'manager_input_sha256'=NEW.input_sha256
      AND r.runtime_identity->'authority_context'->>'manager_processor_owner'=p.lease_owner
      AND r.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1'
      AND r.policy_snapshot->>'trace_policy_ref'='metrics-only-v1'
      AND r.policy_snapshot->>'delegation_policy_ref'='delegation-policy:not-a-delegated-run'
      AND r.policy_snapshot->'allowed_tools'='{}'::jsonb AND r.policy_snapshot->'allowed_a0_actions'='[]'::jsonb
      AND app.manager_conversation_visible(NEW.tenant_id,NEW.conversation_id);
  IF item IS NULL OR NEW.payload->>'kind' IS DISTINCT FROM item->>'kind'
      OR NEW.payload->>'workload' IS DISTINCT FROM item->>'workload'
      OR NEW.payload-ARRAY['tenant_id','conversation_id','message_id','owner_actor_id','claim_generation','item_index',
         'kind','workload','disposition','reason_code','missing_inputs','basis','input_sha256',
         'producer_run_id','producer_run_version','evidence_id','created_at','expires_at']<>'{}'::jsonb THEN
    RAISE EXCEPTION 'item result requires current private completed classification' USING ERRCODE='40001';
  END IF;
  IF EXISTS(SELECT 1 FROM jsonb_array_elements_text(NEW.missing_inputs) code
      WHERE code NOT IN ('input:cost_coverage','input:sales_coverage','input:staff_response','input:date','input:target','input:grant_source','input:human_decision'))
      OR (SELECT count(DISTINCT code) FROM jsonb_array_elements_text(NEW.missing_inputs) code)<>jsonb_array_length(NEW.missing_inputs) THEN
    RAISE EXCEPTION 'item result missing inputs must be bounded canonical codes' USING ERRCODE='23503';
  END IF;
  valid_reason := (NEW.disposition='unsupported' AND NEW.reason_code='unsupported'
      AND item->>'workload'='unsupported' AND NEW.evidence_id IS NULL AND NEW.missing_inputs='[]'::jsonb)
    -- 0146: a confident non-task item whose owner is not wired yet closes on its own.
    OR (NEW.disposition='unsupported' AND NEW.reason_code='owner_not_wired'
      AND item->>'kind' IN ('question','responsibility','change','stop')
      AND item->>'workload'<>'unsupported' AND NEW.evidence_id IS NULL AND NEW.missing_inputs='[]'::jsonb
      AND jsonb_array_length(item->'ambiguity_codes')=0 AND jsonb_array_length(item->'target_refs')=1
      AND NOT (item->>'kind' IN ('change','stop') AND NOT EXISTS(SELECT 1
        FROM jsonb_array_elements_text(item->'target_refs') ref WHERE ref LIKE 'case:%')))
    OR (NEW.disposition='clarification' AND NEW.reason_code='target_required'
      AND NEW.evidence_id IS NULL AND NEW.missing_inputs='["input:target"]'::jsonb
      AND (jsonb_array_length(item->'target_refs')<>1 OR (
        item->>'kind' IN ('change','stop') AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements_text(item->'target_refs') ref WHERE ref LIKE 'case:%'))))
    OR (NEW.disposition='clarification' AND NEW.reason_code='details_required' AND NEW.evidence_id IS NULL
      AND NEW.missing_inputs='["input:human_decision"]'::jsonb AND jsonb_array_length(item->'ambiguity_codes')>0)
    OR (NEW.disposition='clarification' AND NEW.reason_code='evidence_required' AND item->>'kind'='question'
      AND jsonb_array_length(NEW.missing_inputs)>0 AND EXISTS(SELECT 1 FROM agent_manager_work_evidence e
        WHERE e.tenant_id=NEW.tenant_id AND e.message_id=NEW.message_id AND e.claim_generation=NEW.claim_generation
          AND e.item_index=NEW.item_index AND e.evidence_id=NEW.evidence_id AND e.expires_at>clock_timestamp()
          AND e.evidence_version=(SELECT max(e2.evidence_version) FROM agent_manager_work_evidence e2
            WHERE e2.tenant_id=e.tenant_id AND e2.message_id=e.message_id AND e2.claim_generation=e.claim_generation AND e2.item_index=e.item_index)
          AND (e.payload->>'projection_json')::jsonb->'missing_inputs'=NEW.missing_inputs));
  IF valid_reason IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'item result disposition requires its actual owner reason' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
