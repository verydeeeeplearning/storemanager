-- PLAN70 6.3: private semantic selection witnesses; the third choice commits real handover.
CREATE TABLE agent_manager_action_choices (
  tenant_id uuid NOT NULL, choice_id uuid NOT NULL,
  sequence bigint GENERATED ALWAYS AS IDENTITY,
  store_id uuid NOT NULL, case_id uuid NOT NULL, run_id uuid NOT NULL,
  selection_id text NOT NULL CHECK(length(btrim(selection_id)) BETWEEN 1 AND 200),
  tool_call_id text NOT NULL CHECK(length(btrim(tool_call_id)) BETWEEN 1 AND 200),
  tool_name text NOT NULL CHECK(tool_name IN ('manager_schedule_context','manager_margin_evidence',
    'manager_margin_compute','manager_grant_context','schedule_check','record_result',
    'complete_case','ask_owner','handover')),
  acting_for_actor_id uuid NOT NULL,
  acting_for_role text NOT NULL CHECK(acting_for_role IN ('owner','hq_admin','store_manager')),
  case_version integer NOT NULL CHECK(case_version>0), signature jsonb NOT NULL,
  signature_hash text NOT NULL CHECK(signature_hash ~ '^[0-9a-f]{64}$'),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  handed_over boolean NOT NULL, handover_receipt_id uuid, result_ref text,
  result_case_version integer,
  producer_run_version integer NOT NULL CHECK(producer_run_version>=0),
  producer_lease_owner text NOT NULL CHECK(btrim(producer_lease_owner)<>''),
  created_at timestamptz NOT NULL, expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  PRIMARY KEY(tenant_id,choice_id), UNIQUE(tenant_id,run_id,selection_id,tool_call_id),
  UNIQUE(tenant_id,run_id,tool_call_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,acting_for_actor_id) REFERENCES users(tenant_id,id),
  FOREIGN KEY(tenant_id,handover_receipt_id) REFERENCES agent_manager_case_tool_receipts
    DEFERRABLE INITIALLY DEFERRED,
  CHECK((handed_over AND handover_receipt_id IS NOT NULL AND result_ref IS NOT NULL
      AND result_case_version IN (case_version+1,case_version+2))
    OR (NOT handed_over AND handover_receipt_id IS NULL AND result_ref IS NULL
      AND result_case_version IS NULL))
);
CREATE INDEX manager_action_choice_recent ON agent_manager_action_choices(tenant_id,case_id,sequence DESC);
ALTER TABLE agent_manager_action_choices ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_action_choices FORCE ROW LEVEL SECURITY;
CREATE POLICY private_manager_action_choices ON agent_manager_action_choices FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND acting_for_role=app.current_actor_role() AND app.manager_conversation_member(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND acting_for_role=app.current_actor_role() AND app.manager_conversation_member(tenant_id,store_id));
REVOKE ALL ON agent_manager_action_choices FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_action_choices TO app;
GRANT USAGE ON SEQUENCE agent_manager_action_choices_sequence_seq TO app;
CREATE TRIGGER manager_action_choice_immutable BEFORE UPDATE OR DELETE ON agent_manager_action_choices
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

CREATE OR REPLACE FUNCTION app.require_manager_action_choice()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE missing_json text; signature_json text; recent_count integer; same_count integer;
  current_case manager_cases;
BEGIN
  -- Lock the canonical Case before reading the streak; parallel callers cannot both be choice two.
  SELECT * INTO current_case FROM manager_cases
    WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id FOR UPDATE;
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR current_case.store_id IS DISTINCT FROM NEW.store_id
    OR current_case.version IS DISTINCT FROM NEW.case_version
    OR current_case.owner_kind IS DISTINCT FROM 'agent'
    OR current_case.lifecycle NOT IN ('detected','assessing','planned','executing','monitoring')
    OR NEW.created_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR NOT EXISTS(SELECT 1 FROM graph_runs r
      JOIN proactive_service_principals p ON p.tenant_id=r.tenant_id
      JOIN agent_manager_wakeups w ON w.tenant_id=r.tenant_id AND w.run_id=r.run_id
      JOIN agent_manager_case_run_bindings b ON b.tenant_id=r.tenant_id AND b.run_id=r.run_id
      WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id AND r.capability='mgr01'
        AND r.run_version=NEW.producer_run_version AND r.lease_owner=NEW.producer_lease_owner
        AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
        AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
        AND r.policy_snapshot->'allowed_tools'->>NEW.tool_name=(CASE
          WHEN NEW.tool_name='manager_margin_compute' THEN 'R2'
          WHEN NEW.tool_name IN ('manager_schedule_context','manager_margin_evidence',
            'manager_grant_context') THEN 'R0' ELSE 'R1' END)
        AND NOT (coalesce(r.policy_snapshot->'forbidden_actions','[]'::jsonb) ? NEW.tool_name)
        AND p.active AND r.runtime_identity->>'actor_id'=p.principal_id::text
        AND r.runtime_identity->>'actor_role'='platform_service_account'
        AND r.runtime_identity->>'auth_type'='platform_service_account'
        AND r.runtime_identity->>'store_id'=NEW.store_id::text
        AND r.runtime_identity->>'caller_actor_id'=NEW.acting_for_actor_id::text
        AND r.runtime_identity->'authority_context'->>'manager_stage'='agent'
        AND r.runtime_identity->'authority_context'->>'acting_for_actor_id'=NEW.acting_for_actor_id::text
        AND r.runtime_identity->'authority_context'->>'acting_for_role'=NEW.acting_for_role
        AND r.runtime_identity->'authority_context'->>'manager_case_id'=NEW.case_id::text
        AND r.runtime_identity->'authority_context'->>'service_credential_version'=p.credential_version
        AND r.runtime_identity->'authority_context'->>'service_revocation_epoch'=p.revocation_epoch::text
        AND w.acting_for_actor_id=NEW.acting_for_actor_id AND w.acting_for_role=NEW.acting_for_role
        AND w.store_id=NEW.store_id AND w.subject_id=NEW.case_id
        AND w.kind IN ('scheduled','source_receipt') AND w.expires_at>clock_timestamp()
        AND b.case_id=NEW.case_id AND b.store_id=NEW.store_id AND b.expires_at>clock_timestamp()
        AND (EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s JOIN graph_runs producer
          ON producer.tenant_id=s.tenant_id AND producer.run_id=s.producer_run_id
          WHERE s.tenant_id=b.tenant_id AND s.snapshot_id=b.accepted_snapshot_id
            AND s.case_id=NEW.case_id AND s.store_id=NEW.store_id AND s.accepted_by=NEW.acting_for_actor_id
            AND s.expires_at=NEW.expires_at AND s.retention_policy_ref=NEW.retention_policy_ref
            AND s.producer_kind='agent'
            AND current_case.source_ref='accepted-intent:'||s.snapshot_id::text
            AND producer.runtime_identity->'authority_context'->>'acting_for_role'=NEW.acting_for_role)
          OR EXISTS(SELECT 1 FROM agent_manager_deadline_sources d
            WHERE d.tenant_id=b.tenant_id AND d.source_id=b.grant_alert_id AND d.store_id=NEW.store_id
              AND d.expires_at=NEW.expires_at AND d.retention_policy_ref=NEW.retention_policy_ref
              AND current_case.source_type='grant_deadline'
              AND current_case.source_ref='grant-deadline:'||d.source_id::text))
        AND EXISTS(WITH RECURSIVE own_versions(version) AS (
          SELECT b.frozen_case_version UNION ALL
          SELECT t.after_version FROM own_versions v JOIN agent_manager_case_tool_receipts t
            ON t.tenant_id=NEW.tenant_id AND t.run_id=NEW.run_id AND t.case_id=NEW.case_id
            AND t.before_version=v.version AND NOT t.terminal AND t.expires_at>clock_timestamp()
            AND t.created_at<w.expires_at)
          SELECT 1 FROM own_versions WHERE version=NEW.case_version)) THEN
    RAISE EXCEPTION 'business choice requires exact current source owner and graph lease' USING ERRCODE='42501';
  END IF;
  IF jsonb_typeof(NEW.signature) IS DISTINCT FROM 'object'
    OR NOT NEW.signature ?& ARRAY['kind','missing_inputs','tool_name','wait_condition']
    OR NEW.signature-ARRAY['kind','missing_inputs','tool_name','wait_condition']<>'{}'::jsonb
    OR NEW.signature->>'tool_name' IS DISTINCT FROM NEW.tool_name
    OR NEW.signature->>'kind' IS DISTINCT FROM (CASE NEW.tool_name
      WHEN 'manager_margin_compute' THEN 'COMPUTE' WHEN 'schedule_check' THEN 'WAIT'
      WHEN 'record_result' THEN 'REPORT' WHEN 'complete_case' THEN 'COMPLETION_CANDIDATE'
      WHEN 'ask_owner' THEN 'REQUEST_MISSING_INPUT' WHEN 'handover' THEN 'ESCALATE' ELSE 'READ' END)
    OR jsonb_typeof(NEW.signature->'wait_condition') IS DISTINCT FROM 'string'
    OR (NEW.signature->>'wait_condition') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}$'
    OR jsonb_typeof(NEW.signature->'missing_inputs') IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'business choice signature is a closed server projection' USING ERRCODE='42501';
  END IF;
  IF jsonb_array_length(NEW.signature->'missing_inputs')>64
    OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.signature->'missing_inputs') item
      WHERE jsonb_typeof(item) IS DISTINCT FROM 'string'
        OR (item#>>'{}') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}$')
    OR NEW.signature->'missing_inputs' IS DISTINCT FROM (
      SELECT coalesce(jsonb_agg(value ORDER BY value COLLATE "C"),'[]'::jsonb)
      FROM (SELECT DISTINCT value FROM jsonb_array_elements_text(NEW.signature->'missing_inputs')) codes)
  THEN RAISE EXCEPTION 'business missing inputs must be sorted unique server codes' USING ERRCODE='42501'; END IF;
  -- Python _digest uses UTF-8 sorted keys and compact separators; jsonb::text is not equivalent.
  SELECT coalesce(string_agg(to_jsonb(value)::text,',' ORDER BY ord),'') INTO missing_json
    FROM jsonb_array_elements_text(NEW.signature->'missing_inputs') WITH ORDINALITY item(value,ord);
  signature_json:='{"kind":'||to_jsonb(NEW.signature->>'kind')::text||',"missing_inputs":['||missing_json||
    '],"tool_name":'||to_jsonb(NEW.tool_name)::text||',"wait_condition":'||
    to_jsonb(NEW.signature->>'wait_condition')::text||'}';
  IF NEW.signature_hash IS DISTINCT FROM encode(sha256(convert_to(signature_json,'UTF8')),'hex') THEN
    RAISE EXCEPTION 'business signature hash differs from its canonical compact bytes' USING ERRCODE='42501';
  END IF;
  SELECT count(*),count(*) FILTER(WHERE signature_hash=NEW.signature_hash) INTO recent_count,same_count
    FROM (SELECT signature_hash FROM agent_manager_action_choices
      WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id AND expires_at>clock_timestamp()
      ORDER BY sequence DESC LIMIT 2) recent;
  IF NEW.handed_over IS DISTINCT FROM (recent_count=2 AND same_count=2)
    OR (NEW.handed_over AND NEW.result_case_version IS DISTINCT FROM NEW.case_version+
      (CASE current_case.lifecycle WHEN 'detected' THEN 2 ELSE 1 END)) THEN
    RAISE EXCEPTION 'third identical selection must commit canonical handover' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_action_choice_binding BEFORE INSERT ON agent_manager_action_choices
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_action_choice();

CREATE OR REPLACE FUNCTION app.require_manager_action_choice_handover()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE call_ref text; expected_args_hash text;
BEGIN
  IF NOT NEW.handed_over THEN RETURN NULL; END IF;
  call_ref:='repeated-action:'||encode(sha256(convert_to(
    '{"selection_id":'||to_jsonb(NEW.selection_id)::text||',"tool_call_id":'||to_jsonb(NEW.tool_call_id)::text||'}',
    'UTF8')),'hex');
  expected_args_hash:=encode(sha256(convert_to(
    '{"action":"handover","arguments":{"reason_code":"repeated_action"},"case_id":'||
    to_jsonb(NEW.case_id::text)::text||'}','UTF8')),'hex');
  IF NOT EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t
      JOIN manager_cases c ON c.tenant_id=t.tenant_id AND c.case_id=t.case_id
      JOIN graph_runs r ON r.tenant_id=t.tenant_id AND r.run_id=t.run_id
      WHERE t.tenant_id=NEW.tenant_id AND t.receipt_id=NEW.handover_receipt_id
        AND t.run_id=NEW.run_id AND t.case_id=NEW.case_id AND t.store_id=NEW.store_id
        AND t.acting_for_actor_id=NEW.acting_for_actor_id AND t.acting_for_role=NEW.acting_for_role
        AND t.action='handover' AND t.terminal AND t.tool_call_id=call_ref AND t.args_sha256=expected_args_hash
        AND t.before_version=NEW.case_version AND t.after_version=NEW.result_case_version
        AND t.result_ref=NEW.result_ref AND t.result_ref='manager-agent-handover:'||t.receipt_id::text
        AND t.producer_run_version=NEW.producer_run_version AND t.producer_lease_owner=NEW.producer_lease_owner
        AND t.created_at>=NEW.created_at AND t.expires_at>clock_timestamp()
        AND c.version=t.after_version AND c.lifecycle='needs_takeover' AND c.owner_kind='agent'
        AND r.lease_owner=NEW.producer_lease_owner AND r.lease_expires_at>clock_timestamp()
        AND r.run_version=NEW.producer_run_version+1 AND r.stop_requested_at IS NOT NULL
        AND r.stop_requested_run_version=NEW.producer_run_version
        AND r.stop_reason='manager.take_over' AND r.stop_requested_by=r.runtime_identity->>'actor_id')
    OR EXISTS(SELECT 1 FROM agent_wakeup_commitments w WHERE w.tenant_id=NEW.tenant_id
      AND w.subject_kind='manager_case' AND w.subject_id=NEW.case_id AND w.status='active') THEN
    RAISE EXCEPTION 'third business choice has no atomic actual handover and cancellation' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER manager_action_choice_atomic_handover
  AFTER INSERT ON agent_manager_action_choices DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_action_choice_handover();
REVOKE ALL ON FUNCTION app.require_manager_action_choice(),app.require_manager_action_choice_handover()
  FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_manager_action_choice(),app.require_manager_action_choice_handover() TO app;
