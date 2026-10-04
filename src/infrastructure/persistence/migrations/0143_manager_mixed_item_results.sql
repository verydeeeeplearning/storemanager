-- Typed private non-work outcomes participate in the same result publication transaction.
CREATE TABLE agent_manager_message_item_results (
  tenant_id uuid NOT NULL,
  conversation_id uuid NOT NULL,
  message_id uuid NOT NULL,
  source_message_id uuid GENERATED ALWAYS AS(message_id) STORED,
  owner_actor_id uuid NOT NULL,
  claim_generation integer NOT NULL CHECK(claim_generation>0),
  item_index integer NOT NULL CHECK(item_index BETWEEN 0 AND 19),
  disposition text NOT NULL CHECK(disposition IN ('unsupported','clarification')),
  reason_code text NOT NULL CHECK(reason_code IN ('unsupported','target_required','details_required','evidence_required')),
  missing_inputs jsonb NOT NULL CHECK(jsonb_typeof(missing_inputs)='array' AND jsonb_array_length(missing_inputs)<=7),
  producer_run_id uuid NOT NULL,
  producer_run_version integer NOT NULL CHECK(producer_run_version>=0),
  evidence_id uuid,
  input_sha256 text NOT NULL CHECK(input_sha256 ~ '^[0-9a-f]{64}$'),
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<65536),
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  PRIMARY KEY(tenant_id,message_id,claim_generation,item_index),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id) REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,message_id,claim_generation) REFERENCES agent_message_interpretations(tenant_id,message_id,claim_generation),
  FOREIGN KEY(tenant_id,producer_run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,evidence_id) REFERENCES agent_manager_work_evidence(tenant_id,evidence_id),
  CHECK(COALESCE(payload->>'tenant_id'=tenant_id::text
    AND payload->>'conversation_id'=conversation_id::text AND payload->>'message_id'=message_id::text
    AND payload->>'owner_actor_id'=owner_actor_id::text AND (payload->>'claim_generation')::integer=claim_generation
    AND (payload->>'item_index')::integer=item_index AND payload->>'disposition'=disposition
    AND payload->>'reason_code'=reason_code AND payload->'missing_inputs'=missing_inputs
    AND payload->>'producer_run_id'=producer_run_id::text AND (payload->>'producer_run_version')::integer=producer_run_version
    AND (payload->>'evidence_id') IS NOT DISTINCT FROM evidence_id::text AND payload->>'input_sha256'=input_sha256
    AND (payload->>'created_at')::timestamptz=created_at AND (payload->>'expires_at')::timestamptz=expires_at,false))
);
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
CREATE TRIGGER manager_message_item_source BEFORE INSERT ON agent_manager_message_item_results
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_message_item_result();
ALTER TABLE agent_manager_message_item_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_message_item_results FORCE ROW LEVEL SECURITY;
CREATE POLICY private_message_item_results ON agent_manager_message_item_results FOR ALL TO app
  USING(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id))
  WITH CHECK(owner_actor_id::text=app.current_actor_id() AND expires_at>statement_timestamp()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
REVOKE ALL ON agent_manager_message_item_results FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_message_item_results TO app;
CREATE TRIGGER immutable_message_item_result BEFORE UPDATE OR DELETE ON agent_manager_message_item_results
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
REVOKE ALL ON FUNCTION app.require_manager_message_item_result() FROM PUBLIC;
COMMENT ON TABLE agent_manager_message_item_results IS
  'Private unsupported/clarification records atomically linked to a message result; no accepted work. K15 retention purge must add this table before its interpretation rows.';

-- Keep legacy all-draft validation and allow only fully accounted typed mixed outcomes.
CREATE OR REPLACE FUNCTION app.require_intent_publication_integrity()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE item_count integer; first_index integer; last_index integer;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_intent_publications b
      JOIN agent_message_processing p ON p.tenant_id=b.tenant_id AND p.message_id=b.source_message_id
      JOIN agent_conversation_messages source ON source.tenant_id=b.tenant_id AND source.message_id=b.source_message_id
      JOIN agent_conversation_messages result ON result.tenant_id=b.tenant_id AND result.message_id=b.result_message_id
      WHERE b.tenant_id=NEW.tenant_id AND b.source_message_id=NEW.source_message_id
        AND source.role='user' AND result.role='assistant'
        AND source.conversation_id=b.conversation_id AND result.conversation_id=b.conversation_id
        AND result.created_at>=source.created_at AND b.published_at>=result.created_at
        AND p.status='completed' AND p.claim_generation=b.claim_generation
        AND p.result_message_id=b.result_message_id) THEN
    RAISE EXCEPTION 'publication requires its completed user/assistant claim result' USING ERRCODE='23503';
  END IF;
  SELECT count(*),min(item_index),max(item_index) INTO item_count,first_index,last_index
    FROM agent_intent_publication_items WHERE tenant_id=NEW.tenant_id AND source_message_id=NEW.source_message_id;
  IF EXISTS(SELECT 1 FROM agent_manager_message_item_results o WHERE o.tenant_id=NEW.tenant_id AND o.message_id=NEW.source_message_id) THEN
    IF NOT EXISTS(SELECT 1 FROM agent_intent_publications b JOIN agent_message_interpretations i
        ON i.tenant_id=b.tenant_id AND i.message_id=b.source_message_id AND i.claim_generation=b.claim_generation
        WHERE b.tenant_id=NEW.tenant_id AND b.source_message_id=NEW.source_message_id
          AND (SELECT count(*) FROM (SELECT item_index FROM agent_intent_publication_items WHERE tenant_id=b.tenant_id AND source_message_id=b.source_message_id
            UNION ALL SELECT item_index FROM agent_manager_message_item_results WHERE tenant_id=b.tenant_id AND message_id=b.source_message_id AND claim_generation=b.claim_generation) slots)
            =jsonb_array_length(i.payload->'items')
          AND NOT EXISTS(SELECT index FROM generate_series(0,jsonb_array_length(i.payload->'items')-1) index
            WHERE (SELECT count(*) FROM (SELECT item_index FROM agent_intent_publication_items WHERE tenant_id=b.tenant_id AND source_message_id=b.source_message_id
              UNION ALL SELECT item_index FROM agent_manager_message_item_results WHERE tenant_id=b.tenant_id AND message_id=b.source_message_id AND claim_generation=b.claim_generation) slots WHERE slots.item_index=index)<>1)
          AND NOT EXISTS(SELECT 1 FROM agent_manager_message_item_results o WHERE o.tenant_id=b.tenant_id AND o.message_id=b.source_message_id
            AND (o.conversation_id<>b.conversation_id OR o.owner_actor_id<>b.owner_actor_id OR o.claim_generation<>b.claim_generation
              OR o.input_sha256<>i.input_sha256 OR o.producer_run_id<>i.producer_run_id))) THEN
      RAISE EXCEPTION 'mixed publication requires every exact classified item result' USING ERRCODE='23503';
    END IF;
  ELSIF item_count NOT BETWEEN 1 AND 20 OR first_index<>0 OR last_index<>item_count-1 THEN
    RAISE EXCEPTION 'publication requires contiguous draft item links' USING ERRCODE='23503';
  END IF;
  IF EXISTS(
      SELECT 1 FROM agent_intent_publication_items item
      LEFT JOIN agent_intent_drafts i ON i.tenant_id=item.tenant_id AND i.intent_id=item.intent_id
      LEFT JOIN agent_intent_revisions r ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id AND r.draft_version=i.current_version
      LEFT JOIN agent_action_decisions d ON d.tenant_id=item.tenant_id AND d.decision_id=item.initial_decision_id
      JOIN agent_intent_publications b ON b.tenant_id=item.tenant_id AND b.source_message_id=item.source_message_id
      WHERE item.tenant_id=NEW.tenant_id AND item.source_message_id=NEW.source_message_id AND (
        i.intent_id IS NULL OR r.intent_id IS NULL OR d.decision_id IS NULL
        OR i.source_message_id IS DISTINCT FROM b.source_message_id OR i.item_index<>item.item_index
        OR i.conversation_id IS DISTINCT FROM b.conversation_id OR i.owner_actor_id IS DISTINCT FROM b.owner_actor_id
        OR i.source_claim_generation<>b.claim_generation OR d.subject_kind<>'intent_draft'
        OR d.subject_id IS DISTINCT FROM i.intent_id OR d.subject_version<>i.current_version)) THEN
    RAISE EXCEPTION 'publication requires all exact draft/initial decision item links' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER mixed_message_item_publication AFTER INSERT ON agent_manager_message_item_results
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_intent_publication_integrity();
