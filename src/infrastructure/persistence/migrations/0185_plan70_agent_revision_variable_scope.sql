-- Forward repair after applied 0184: qualify local names to avoid contents.body.
-- Existing trigger OIDs, source/hash/schedule guards and the 0169 legacy function stay intact.
CREATE OR REPLACE FUNCTION app.require_agent_intent_revision_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE review_body jsonb; review_arguments jsonb; review_declaration jsonb; review_projection jsonb;
BEGIN
  review_body:=NEW.payload->'payload'; review_arguments:=review_body->'tool_arguments';
  review_declaration:=review_arguments->'autonomous_declaration'; review_projection:=review_arguments->'source_projection';
  IF NOT COALESCE(
    jsonb_typeof(review_arguments)='object' AND jsonb_typeof(review_declaration)='object'
    AND review_declaration-ARRAY['kind','feature_id','work_summary','due_at','schedule',
      'completion_conditions','business_date']='{}'::jsonb
    AND review_declaration->>'feature_id'=review_body->>'feature_id'
    AND review_declaration->>'work_summary'=review_body->>'work_summary'
    AND review_declaration->'due_at'=review_body->'due_at'
    AND jsonb_typeof(review_declaration->'completion_conditions')='array'
    AND jsonb_array_length(review_declaration->'completion_conditions')<=20
    AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(review_declaration->'completion_conditions') value
      WHERE jsonb_typeof(value)<>'string' OR length(btrim(value#>>'{}')) NOT BETWEEN 1 AND 1000)
    AND (review_declaration->'business_date'='null'::jsonb OR (
      review_body->>'feature_id' IN ('F03','F05')
      AND review_declaration->>'business_date' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
      AND (review_declaration->>'business_date')::date::text=review_declaration->>'business_date'))
    AND ((review_declaration->>'kind'='responsibility'
      AND review_body->>'kind'='responsibility' AND review_body->'schema_version'='3'::jsonb
      AND review_body->'due_at'='null'::jsonb
      AND app.manager_recurring_schedule_valid(review_body->'schedule')
      AND review_body->'schedule'=review_declaration->'schedule')
      OR (review_declaration->>'kind' IN ('task','check') AND review_body->>'kind'='task'
        AND review_body->'schema_version'='2'::jsonb AND NOT review_body ? 'schedule'
        AND review_declaration->'schedule'='null'::jsonb
        AND (review_declaration->>'kind'='task' OR (
          jsonb_typeof(review_body->'due_at')='string'
          AND review_body->>'due_at' ~ '(Z|[+-][0-9]{2}:[0-9]{2})$'
          AND (review_body->>'due_at')::timestamptz>(NEW.payload->>'created_at')::timestamptz))))
    AND jsonb_typeof(review_projection)='object'
    AND review_projection->>'schema_version'='manager-work-context.v1'
    AND review_projection->>'feature_id'=review_body->>'feature_id'
    AND review_projection->>'business_capability_ref'=review_body->>'capability_ref'
    AND review_projection->>'coverage' IN ('unknown','stale','partial','complete')
    AND jsonb_typeof(review_projection->'data')='object'
    AND jsonb_typeof(review_projection->'missing_inputs')='array'
    AND jsonb_typeof(review_arguments->'source_projection_json')='string'
    AND (review_arguments->>'source_projection_json')::jsonb=review_projection
    AND review_arguments->>'source_hash' ~ '^[0-9a-f]{64}$'
    AND encode(sha256(convert_to(review_arguments->>'source_projection_json','UTF8')),'hex')
      =review_arguments->>'source_hash'
    AND jsonb_typeof(review_body->'basis')='array'
    AND EXISTS(SELECT 1 FROM jsonb_array_elements(review_body->'basis') basis
      WHERE basis->>'evidence_ref'='manager-agent-source:'||(review_arguments->>'source_hash')
        AND basis->'version'='1'::jsonb
        AND (basis->>'observed_at')::timestamptz=(NEW.payload->>'created_at')::timestamptz
        AND (basis->>'stale_after')::timestamptz=(NEW.payload->>'expires_at')::timestamptz),false)
    THEN RAISE EXCEPTION 'agent revision requires bounded declared terms and exact source hash'
      USING ERRCODE='23503'; END IF;

  IF NOT EXISTS(
    SELECT 1 FROM agent_intent_drafts d
    JOIN agent_manager_intent_proposals p ON p.tenant_id=d.tenant_id
      AND p.producer_run_id=d.producer_run_id AND p.tool_call_id=d.producer_tool_call_id
    JOIN agent_manager_wakeups w ON w.tenant_id=d.tenant_id AND w.run_id=d.producer_run_id
    JOIN graph_runs r ON r.tenant_id=d.tenant_id AND r.run_id=d.producer_run_id
    JOIN proactive_service_principals principal ON principal.tenant_id=d.tenant_id
    JOIN agent_conversation_messages m ON m.tenant_id=d.tenant_id AND m.message_id=d.source_message_id
    JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id
    WHERE d.tenant_id=NEW.tenant_id AND d.intent_id=NEW.intent_id AND d.producer_run_id IS NOT NULL
      AND d.owner_actor_id::text=app.current_actor_id()
      AND app.manager_conversation_visible(d.tenant_id,d.conversation_id)
      AND d.current_version=1 AND NEW.draft_version=1
      AND NEW.payload->>'producer_run_id'=d.producer_run_id::text
      AND (NEW.payload->>'producer_run_version')::integer=d.producer_run_version
      AND NEW.payload->>'goal_id' IS NOT DISTINCT FROM d.goal_id::text
      AND NEW.payload->>'conversation_id'=d.conversation_id::text
      AND NEW.payload->>'owner_actor_id'=d.owner_actor_id::text
      AND NEW.payload->>'source_message_id'=d.source_message_id::text
      AND (NEW.payload->>'item_index')::integer=d.item_index
      AND (NEW.payload->>'source_claim_generation')::integer=d.source_claim_generation
      AND (NEW.payload->>'created_at')::timestamptz=d.created_at
      AND (NEW.payload->>'expires_at')::timestamptz=d.expires_at
      AND d.created_at>=m.created_at AND d.created_at<=clock_timestamp()
      AND d.expires_at>clock_timestamp() AND d.expires_at<=c.expires_at
      AND review_body->>'objective_ref'='private-conversation:'||c.content_id::text
      AND review_body->'scope'->>'tenant_id'=d.tenant_id::text
      AND review_body->'scope'->>'store_id'=w.store_id::text
      AND review_body->'target_refs'=jsonb_build_array('store:'||w.store_id::text)
      AND d.intent_id=ANY(p.intent_ids) AND p.goal_id IS NOT DISTINCT FROM d.goal_id
      AND p.conversation_id=d.conversation_id AND p.source_message_id=d.source_message_id
      AND p.owner_actor_id=d.owner_actor_id AND p.expires_at=d.expires_at
      AND w.kind='message' AND w.message_id=d.source_message_id
      AND w.conversation_id=d.conversation_id AND w.acting_for_actor_id=d.owner_actor_id
      AND w.expires_at>=d.expires_at AND w.expires_at>clock_timestamp()
      AND r.capability='mgr01' AND r.runtime_identity->'authority_context'->>'manager_stage'='agent'
      AND r.runtime_identity->>'actor_id'=principal.principal_id::text AND principal.active
      AND r.runtime_identity->'authority_context'->>'service_credential_version'=principal.credential_version
      AND r.runtime_identity->'authority_context'->>'service_revocation_epoch'=principal.revocation_epoch::text
      AND r.run_version=d.producer_run_version AND r.lease_owner=d.producer_lease_owner
      AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
      AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
      AND r.policy_snapshot->>'delegation_policy_ref'='manager-internal-v1'
      AND r.policy_snapshot->'allowed_tools' ? 'manager_propose_intents'
      AND review_body->'policy'->>'policy_ref'=r.policy_snapshot->>'delegation_policy_ref'
      AND (review_body->'policy'->>'version')::integer=(r.policy_snapshot->>'delegation_policy_version')::integer
      AND review_body->'policy'->>'content_hash'=r.policy_snapshot->>'delegation_policy_hash'
      AND review_body->>'compiled_authorization_digest'=r.policy_snapshot->>'compiled_authorization_digest'
  ) THEN RAISE EXCEPTION 'agent revision requires its exact current private producer/source'
    USING ERRCODE='23503'; END IF;
  RETURN NEW;
END $$;
