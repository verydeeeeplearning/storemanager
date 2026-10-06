-- Explicit finite v3 private recurrence preview. No activation or authority grants.
CREATE OR REPLACE FUNCTION app.manager_recurring_schedule_valid(value jsonb)
RETURNS boolean LANGUAGE plpgsql IMMUTABLE SECURITY INVOKER
SET search_path=pg_catalog AS $$
DECLARE starts timestamptz; ends timestamptz; cadence numeric;
BEGIN
  IF NOT COALESCE(jsonb_typeof(value)='object'
      AND value-ARRAY['starts_at','ends_at','recurrence_seconds','restart_mode']='{}'::jsonb
      AND jsonb_typeof(value->'starts_at')='string'
      AND jsonb_typeof(value->'ends_at')='string'
      AND value->>'starts_at' ~ '(Z|[+-][0-9]{2}:[0-9]{2})$'
      AND value->>'ends_at' ~ '(Z|[+-][0-9]{2}:[0-9]{2})$'
      AND jsonb_typeof(value->'recurrence_seconds')='number'
      AND value->>'recurrence_seconds' ~ '^[0-9]+$'
      AND value->>'restart_mode'='latest_only',false) THEN RETURN false; END IF;
  starts := (value->>'starts_at')::timestamptz;
  ends := (value->>'ends_at')::timestamptz;
  cadence := (value->>'recurrence_seconds')::numeric;
  RETURN isfinite(starts) AND isfinite(ends) AND ends>starts
      AND ends-starts<=interval '366 days' AND cadence BETWEEN 300 AND 31622400;
EXCEPTION WHEN invalid_text_representation OR datetime_field_overflow OR numeric_value_out_of_range
  THEN RETURN false;
END $$;
-- Pure validation helper has no relation access and confers no execution authority.
REVOKE ALL ON FUNCTION app.manager_recurring_schedule_valid(jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_recurring_schedule_valid(jsonb) TO app;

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
        AND item-ARRAY['kind','workload','work_summary','target_refs','ambiguity_codes','due_at','business_date','schedule']='{}'::jsonb
        AND (NOT item ? 'schedule' OR (item->>'kind'='responsibility'
          AND item->'due_at'='null'::jsonb AND app.manager_recurring_schedule_valid(item->'schedule')))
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

CREATE OR REPLACE FUNCTION app.require_manager_work_evidence_source()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  item jsonb;
  classification agent_message_interpretations%ROWTYPE;
  projection jsonb;
  expected_feature text;
  expected_business text;
BEGIN
  SELECT i.* INTO classification FROM agent_message_interpretations i
    JOIN agent_message_processing p ON p.tenant_id=i.tenant_id AND p.message_id=i.message_id
    WHERE i.tenant_id=NEW.tenant_id AND i.message_id=NEW.message_id
      AND i.claim_generation=NEW.claim_generation AND i.owner_actor_id=NEW.owner_actor_id
      AND i.conversation_id=NEW.conversation_id AND i.input_sha256=NEW.payload->>'input_sha256'
      AND NEW.expires_at=i.expires_at AND p.status='processing'
      AND p.claim_generation=i.claim_generation AND p.lease_until>clock_timestamp()
      AND i.expires_at>clock_timestamp();
  IF NOT FOUND THEN
    RAISE EXCEPTION 'work evidence requires its live private classification claim' USING ERRCODE='40001';
  END IF;
  item := classification.payload->'items'->NEW.item_index;
  expected_feature := CASE item->>'workload' WHEN 'staffing' THEN 'F03' WHEN 'margin' THEN 'F05' WHEN 'grants' THEN 'F06' END;
  expected_business := CASE expected_feature WHEN 'F03' THEN 'peo01' WHEN 'F05' THEN 'mon02' WHEN 'F06' THEN 'mon03' END;
  projection := (NEW.payload->>'projection_json')::jsonb;
  IF NOT COALESCE((item->>'kind' IN ('question','task') OR (item->>'kind'='responsibility'
      AND app.manager_recurring_schedule_valid(item->'schedule'))) AND expected_feature IS NOT NULL
      AND NEW.payload->>'feature_id'=expected_feature
      AND (NEW.payload->>'business_date') IS NOT DISTINCT FROM (item->>'business_date')
      AND projection->>'schema_version'='manager-work-context.v1'
      AND projection->>'feature_id'=expected_feature
      AND projection->>'business_capability_ref'=expected_business
      AND projection->>'coverage' IN ('unknown','stale','partial','complete')
      AND jsonb_typeof(projection->'data')='object'
      AND jsonb_typeof(projection->'missing_inputs')='array'
      AND NEW.observed_at>=classification.created_at AND NEW.observed_at<=clock_timestamp()
      AND ((NEW.payload->'scope'->>'store_id') IS NULL OR (
        jsonb_array_length(item->'target_refs')=1
        AND jsonb_array_length(item->'ambiguity_codes')=0
        AND item->'target_refs'->>0='store:'||(NEW.payload->'scope'->>'store_id')
        AND EXISTS(SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=NEW.tenant_id
          AND s.conversation_id=NEW.conversation_id AND s.store_id::text=NEW.payload->'scope'->>'store_id'))),false) THEN
    RAISE EXCEPTION 'work evidence classification, source or target binding differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app.require_intent_revision_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF (NEW.payload->'payload') ? 'schedule' OR NEW.payload->'payload'->'schema_version'='3'::jsonb THEN
    IF NOT COALESCE(NEW.payload->'payload'->'schema_version'='3'::jsonb
        AND NEW.payload->'payload'->>'kind'='responsibility'
        AND NEW.payload->'payload'->'due_at'='null'::jsonb
        AND app.manager_recurring_schedule_valid(NEW.payload->'payload'->'schedule')
        AND EXISTS(SELECT 1 FROM agent_intent_drafts d JOIN agent_message_interpretations i
          ON i.tenant_id=d.tenant_id AND i.message_id=d.source_message_id
          AND i.claim_generation=d.source_claim_generation
          WHERE d.tenant_id=NEW.tenant_id AND d.intent_id=NEW.intent_id
            AND i.payload->'items'->d.item_index->>'kind'='responsibility'
            AND i.payload->'items'->d.item_index->'schedule'=NEW.payload->'payload'->'schedule'),false) THEN
      RAISE EXCEPTION 'recurring preview requires exact bounded classified terms' USING ERRCODE='23503';
    END IF;
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_intent_drafts i
      JOIN agent_conversation_messages m ON m.tenant_id=i.tenant_id AND m.message_id=i.source_message_id
      JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id
      WHERE i.tenant_id=NEW.tenant_id AND i.intent_id=NEW.intent_id
        AND NEW.payload->>'conversation_id'=i.conversation_id::text
        AND NEW.payload->>'owner_actor_id'=i.owner_actor_id::text
        AND NEW.payload->>'source_message_id'=i.source_message_id::text
        AND (NEW.payload->>'item_index')::integer=i.item_index
        AND (NEW.payload->>'source_claim_generation')::integer=i.source_claim_generation
        AND (NEW.payload->>'created_at')::timestamptz=i.created_at
        AND (NEW.payload->>'expires_at')::timestamptz=i.expires_at
        AND i.expires_at<=c.expires_at AND i.created_at>=m.created_at AND i.created_at<=statement_timestamp()
        AND NEW.payload->'payload'->>'objective_ref'='private-conversation:'||c.content_id::text
        AND NEW.payload->'payload'->>'kind' IN ('question','task','responsibility','change','stop')
        AND ((NEW.payload->'payload'->'scope'->>'store_id') IS NULL OR EXISTS(
          SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=i.tenant_id
          AND s.conversation_id=i.conversation_id AND s.store_id::text=NEW.payload->'payload'->'scope'->>'store_id'))
      ) THEN
    RAISE EXCEPTION 'intent revision/private source binding differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
