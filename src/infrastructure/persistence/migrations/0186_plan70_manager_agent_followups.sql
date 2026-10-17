-- PLAN70 Phase6: accepted operational work owns internal followups and private notes.
ALTER TABLE agent_wakeup_commitments DROP CONSTRAINT agent_wakeup_commitments_purpose_check;
ALTER TABLE agent_wakeup_commitments ADD CONSTRAINT agent_wakeup_commitments_purpose_check
  CHECK(purpose IN ('case_monitoring_recheck','case_reassessment','responsibility_round','case_agent_followup'));

CREATE TABLE agent_manager_case_tool_receipts (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  receipt_id uuid NOT NULL,
  run_id uuid NOT NULL,
  tool_call_id text NOT NULL CHECK(length(btrim(tool_call_id)) BETWEEN 1 AND 200),
  case_id uuid NOT NULL,
  store_id uuid NOT NULL,
  acting_for_actor_id uuid NOT NULL,
  acting_for_role text NOT NULL CHECK(acting_for_role IN ('owner','hq_admin','store_manager')),
  before_version integer NOT NULL CHECK(before_version>0),
  after_version integer NOT NULL CHECK(after_version>before_version AND after_version<=before_version+4),
  action text NOT NULL CHECK(action IN ('schedule_check','record_result','complete_case','ask_owner','handover')),
  args_sha256 text NOT NULL CHECK(args_sha256 ~ '^[0-9a-f]{64}$'),
  result_ref text NOT NULL CHECK(length(result_ref) BETWEEN 1 AND 300),
  terminal boolean NOT NULL,
  producer_run_version integer NOT NULL CHECK(producer_run_version>=0),
  producer_lease_owner text NOT NULL CHECK(btrim(producer_lease_owner)<>''),
  result_case jsonb NOT NULL,
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  retention_policy_ref text NOT NULL CHECK(btrim(retention_policy_ref)<>''),
  PRIMARY KEY(tenant_id,receipt_id),
  UNIQUE(tenant_id,run_id,tool_call_id),
  UNIQUE(tenant_id,case_id,before_version),
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,acting_for_actor_id) REFERENCES users(tenant_id,id),
  CHECK(terminal=(action IN ('complete_case','ask_owner','handover'))),
  CHECK(after_version=before_version+1 OR action IN ('ask_owner','handover','record_result'))
);
CREATE TABLE agent_manager_case_notes (
  tenant_id uuid NOT NULL,
  note_id uuid NOT NULL,
  receipt_id uuid NOT NULL,
  case_id uuid NOT NULL,
  store_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  kind text NOT NULL CHECK(kind IN ('result','question')),
  body text NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 8000),
  content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  retention_policy_ref text NOT NULL CHECK(btrim(retention_policy_ref)<>''),
  PRIMARY KEY(tenant_id,note_id),
  UNIQUE(tenant_id,receipt_id),
  FOREIGN KEY(tenant_id,receipt_id) REFERENCES agent_manager_case_tool_receipts,
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,owner_actor_id) REFERENCES users(tenant_id,id)
);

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
                  AND c.feature_id IN ('F03','F05','F06')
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
CREATE TRIGGER manager_agent_case_tool_receipt_binding BEFORE INSERT ON agent_manager_case_tool_receipts
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_agent_case_tool_receipt();

CREATE OR REPLACE FUNCTION app.require_manager_agent_case_note()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts r
      WHERE r.tenant_id=NEW.tenant_id AND r.receipt_id=NEW.receipt_id
        AND r.case_id=NEW.case_id AND r.store_id=NEW.store_id
        AND r.acting_for_actor_id=NEW.owner_actor_id AND r.expires_at>=NEW.expires_at
        AND r.result_ref='manager-agent-case-'||NEW.kind||':'||NEW.note_id::text
        AND r.action=CASE NEW.kind WHEN 'result' THEN 'record_result' ELSE 'ask_owner' END)
    OR encode(sha256(convert_to(NEW.body,'UTF8')),'hex')<>NEW.content_sha256 THEN
    RAISE EXCEPTION 'private agent note differs from its exact mutation receipt' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_agent_case_note_binding BEFORE INSERT ON agent_manager_case_notes
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_agent_case_note();

CREATE OR REPLACE FUNCTION app.require_manager_agent_case_tool_commit()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.expires_at<=clock_timestamp()
    OR NOT EXISTS(SELECT 1 FROM manager_cases c JOIN manager_case_events e
      ON e.tenant_id=c.tenant_id AND e.case_id=c.case_id AND e.event_id=NEW.receipt_id
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.case_id AND c.version=NEW.after_version
        AND to_jsonb(c) @> NEW.result_case)
    OR NOT EXISTS(SELECT 1 FROM graph_runs r
      JOIN agent_manager_wakeups w ON w.tenant_id=r.tenant_id AND w.run_id=r.run_id
      WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id
        AND r.lease_owner=NEW.producer_lease_owner AND r.lease_expires_at>clock_timestamp()
        AND w.expires_at>clock_timestamp()
        AND ((r.run_version=NEW.producer_run_version AND r.stop_requested_at IS NULL)
          OR (NEW.action IN ('ask_owner','handover') AND r.run_version=NEW.producer_run_version+1
            AND r.stop_requested_run_version=NEW.producer_run_version
            AND r.stop_reason='manager.take_over'
            AND r.stop_requested_by=r.runtime_identity->>'actor_id')))
    OR (NEW.action IN ('record_result','ask_owner') AND NOT EXISTS(
      SELECT 1 FROM agent_manager_case_notes n WHERE n.tenant_id=NEW.tenant_id AND n.receipt_id=NEW.receipt_id))
    OR (NEW.action='schedule_check' AND NOT EXISTS(
      SELECT 1 FROM agent_wakeup_commitments w WHERE w.tenant_id=NEW.tenant_id
        AND w.source_ref='manager-agent-tool:'||NEW.receipt_id::text AND w.purpose='case_agent_followup'
        AND NEW.result_ref='wakeup:'||w.commitment_id::text)) THEN
    RAISE EXCEPTION 'agent tool receipt has no committed Case event and result' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER manager_agent_case_tool_atomic_result
  AFTER INSERT ON agent_manager_case_tool_receipts DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_agent_case_tool_commit();

CREATE OR REPLACE FUNCTION app.immutable_manager_agent_case_record()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN RAISE EXCEPTION 'agent case records are immutable' USING ERRCODE='42501'; END $$;
CREATE TRIGGER manager_agent_case_tool_immutable BEFORE UPDATE OR DELETE ON agent_manager_case_tool_receipts
  FOR EACH ROW EXECUTE FUNCTION app.immutable_manager_agent_case_record();
CREATE TRIGGER manager_agent_case_note_immutable BEFORE UPDATE ON agent_manager_case_notes
  FOR EACH ROW EXECUTE FUNCTION app.immutable_manager_agent_case_record();

CREATE OR REPLACE FUNCTION app.require_recheck_commitment()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM manager_cases c JOIN agent_wakeup_commitments w
      ON w.tenant_id=c.tenant_id AND w.subject_kind='manager_case' AND w.subject_id=c.case_id
      AND w.status='active' AND w.due_at=c.next_check_at
      AND w.purpose IN ('case_monitoring_recheck','case_agent_followup')
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.case_id) THEN
    RAISE EXCEPTION 'monitoring next check has no exact active commitment' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION app.cancel_wakeups_when_case_leaves_monitoring()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF (OLD.lifecycle='monitoring' AND NEW.lifecycle<>'monitoring')
    OR (OLD.owner_kind='agent' AND NEW.owner_kind<>'agent') THEN
    UPDATE agent_wakeup_commitments SET status='cancelled',
      closed_at=GREATEST(clock_timestamp(),created_at),version=version+1,
      reason_code='case_left_monitoring'
      WHERE tenant_id=NEW.tenant_id AND subject_kind='manager_case' AND subject_id=NEW.case_id
        AND purpose IN ('case_monitoring_recheck','case_reassessment','case_agent_followup')
        AND status='active';
  END IF;
  RETURN NULL;
END $$;
DROP TRIGGER manager_case_cancels_monitoring_wakeup ON manager_cases;
CREATE TRIGGER manager_case_cancels_monitoring_wakeup AFTER UPDATE OF lifecycle,owner_kind ON manager_cases
  FOR EACH ROW EXECUTE FUNCTION app.cancel_wakeups_when_case_leaves_monitoring();

CREATE OR REPLACE FUNCTION app.pending_manager_agent_checks(p_tenant uuid,p_limit integer)
RETURNS TABLE(snapshot_id uuid,case_id uuid,store_id uuid,accepted_by uuid,role text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL
    OR p_limit NOT BETWEEN 1 AND 100 THEN
    RAISE EXCEPTION 'check recovery is a bounded tenant worker lookup' USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT s.snapshot_id,s.case_id,s.store_id,s.accepted_by,
    producer.runtime_identity->'authority_context'->>'acting_for_role'
  FROM agent_accepted_intent_snapshots s
    JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
      AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id
      AND l.producer_run_id=s.producer_run_id
    JOIN agent_intent_commands k ON k.tenant_id=s.tenant_id
      AND k.command_receipt_id=s.command_receipt_id AND k.producer_run_id=s.producer_run_id
    JOIN graph_runs producer ON producer.tenant_id=s.tenant_id AND producer.run_id=s.producer_run_id
    JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id AND c.store_id=s.store_id
  WHERE s.tenant_id=p_tenant AND s.producer_kind='agent' AND s.expires_at>statement_timestamp()
    AND k.actor_id=s.accepted_by AND c.owner_kind='agent'
    AND c.source_type='manager_intent' AND c.source_ref='accepted-intent:'||s.snapshot_id::text
    AND producer.capability='mgr01' AND producer.runtime_identity->>'store_id'=s.store_id::text
    AND producer.runtime_identity->>'caller_actor_id'=s.accepted_by::text
    AND producer.runtime_identity->'authority_context'->>'acting_for_actor_id'=s.accepted_by::text
    AND producer.runtime_identity->'authority_context'->>'manager_stage'='agent'
    AND producer.runtime_identity->'authority_context'->>'acting_for_role'
      IN ('owner','hq_admin','store_manager')
    AND EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=s.tenant_id
      AND m.user_id=s.accepted_by::text AND m.status='active'
      AND m.role=producer.runtime_identity->'authority_context'->>'acting_for_role'
      AND (m.role IN ('owner','hq_admin') OR m.store_id=s.store_id))
    AND c.lifecycle='detected' AND c.version=1
    AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'kind'='check'
    AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments w WHERE w.tenant_id=s.tenant_id
      AND w.purpose='case_agent_followup'
      AND w.source_ref='manager-agent-accepted-check:'||s.snapshot_id::text)
  ORDER BY s.accepted_at,s.snapshot_id LIMIT p_limit;
END $$;
REVOKE ALL ON FUNCTION app.pending_manager_agent_checks(uuid,integer) FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.pending_manager_agent_checks(uuid,integer) TO app;

ALTER TABLE agent_manager_case_tool_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_case_tool_receipts FORCE ROW LEVEL SECURITY;
CREATE POLICY private_manager_agent_case_tool ON agent_manager_case_tool_receipts FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND acting_for_role=app.current_actor_role() AND app.manager_conversation_member(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND acting_for_role=app.current_actor_role() AND app.manager_conversation_member(tenant_id,store_id));
ALTER TABLE agent_manager_case_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_case_notes FORCE ROW LEVEL SECURITY;
CREATE POLICY private_manager_agent_case_note ON agent_manager_case_notes FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND owner_actor_id::text=app.current_actor_id()
    AND expires_at>clock_timestamp() AND app.manager_conversation_member(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND owner_actor_id::text=app.current_actor_id()
    AND expires_at>clock_timestamp() AND app.manager_conversation_member(tenant_id,store_id));
REVOKE ALL ON agent_manager_case_tool_receipts,agent_manager_case_notes FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_case_tool_receipts,agent_manager_case_notes TO app;
REVOKE ALL ON FUNCTION app.require_manager_agent_case_tool_receipt(),
 app.require_manager_agent_case_note(),app.require_manager_agent_case_tool_commit(),
 app.immutable_manager_agent_case_record() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_manager_agent_case_tool_receipt(),
 app.require_manager_agent_case_note(),app.require_manager_agent_case_tool_commit(),
 app.immutable_manager_agent_case_record() TO app;

CREATE OR REPLACE FUNCTION app.require_wakeup_commitment_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.status<>'active' OR NEW.version<>1 OR NEW.closed_at IS NOT NULL THEN
    RAISE EXCEPTION 'a wakeup commitment starts active at version 1' USING ERRCODE='42501';
  END IF;
  IF NEW.purpose='case_agent_followup' THEN
    IF NEW.subject_kind<>'manager_case' OR NEW.recurrence_seconds IS NOT NULL
      OR NOT EXISTS(SELECT 1 FROM manager_cases c
          JOIN agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id AND s.case_id=c.case_id
          JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
          JOIN agent_intent_commands k ON k.tenant_id=l.tenant_id AND k.command_receipt_id=l.command_receipt_id
        WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id AND c.store_id=NEW.store_id
          AND c.owner_kind='agent' AND c.lifecycle='monitoring' AND c.next_check_at=NEW.due_at
          AND s.producer_kind='agent' AND s.expires_at>clock_timestamp() AND s.expires_at>NEW.due_at
          AND s.accepted_by::text=NEW.created_by AND s.accepted_by::text=app.current_actor_id()
          AND k.actor_id=s.accepted_by
          AND ((NEW.source_ref='manager-agent-accepted-check:'||s.snapshot_id::text
             AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'kind'='check'
             AND (s.payload->'reviewed_payload'->>'due_at')::timestamptz=NEW.due_at)
            OR EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts t
              WHERE t.tenant_id=NEW.tenant_id AND t.case_id=NEW.subject_id
                AND t.action='schedule_check' AND t.after_version=c.version
                AND NEW.source_ref='manager-agent-tool:'||t.receipt_id::text)))
      OR (NEW.supersedes_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments p
        WHERE p.tenant_id=NEW.tenant_id AND p.commitment_id=NEW.supersedes_id
          AND p.subject_id=NEW.subject_id AND p.purpose=NEW.purpose AND p.status='superseded')) THEN
      RAISE EXCEPTION 'agent followup requires exact accepted work and committed scheduling authority'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.subject_kind='responsibility' THEN
    IF current_user<>'manager_decision_writer' OR NEW.purpose<>'responsibility_round'
      OR (NEW.supersedes_id IS NULL AND NOT EXISTS(
        SELECT 1 FROM agent_responsibilities r JOIN agent_accepted_responsibility_snapshots s
          ON s.tenant_id=r.tenant_id AND s.snapshot_id=r.accepted_snapshot_id
        WHERE r.tenant_id=NEW.tenant_id AND r.responsibility_id=NEW.subject_id
          AND r.store_id=NEW.store_id AND r.state IN ('ACTIVE','SCHEDULED') AND r.stop_epoch=0
          AND r.payload->>'wakeup_ref'='wakeup:'||NEW.commitment_id::text
          AND NEW.recurrence_seconds=(s.payload->'reviewed_payload'->'schedule'->>'recurrence_seconds')::integer
          AND NEW.due_at<(r.payload->>'ends_at')::timestamptz AND NEW.created_by=s.accepted_by::text))
      OR (NEW.supersedes_id IS NOT NULL AND NOT EXISTS(
        SELECT 1 FROM agent_responsibility_rounds o
          JOIN agent_responsibilities r ON r.tenant_id=o.tenant_id AND r.responsibility_id=o.responsibility_id
          JOIN agent_accepted_responsibility_snapshots s ON s.tenant_id=o.tenant_id AND s.snapshot_id=o.snapshot_id
          JOIN agent_wakeup_commitments p ON p.tenant_id=o.tenant_id AND p.commitment_id=o.commitment_id
        WHERE o.tenant_id=NEW.tenant_id AND o.commitment_id=NEW.supersedes_id
          AND o.next_commitment_id=NEW.commitment_id AND o.responsibility_id=NEW.subject_id
          AND o.store_id=NEW.store_id AND r.accepted_snapshot_id=o.snapshot_id
          AND r.state IN ('ACTIVE','SCHEDULED') AND r.stop_epoch=o.stop_epoch
          AND p.subject_kind='responsibility' AND p.subject_id=NEW.subject_id
          AND p.purpose='responsibility_round' AND p.status='superseded'
          AND NEW.recurrence_seconds=(s.payload->'reviewed_payload'->'schedule'->>'recurrence_seconds')::integer
          AND NEW.due_at=o.slot_at+make_interval(secs=>NEW.recurrence_seconds)
          AND NEW.due_at<(r.payload->>'ends_at')::timestamptz AND NEW.created_by=s.accepted_by::text)) THEN
      RAISE EXCEPTION 'parent wakeup requires its signed acceptance owner and exact finite review' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.subject_kind<>'manager_case' OR NEW.purpose='responsibility_round' THEN
    RAISE EXCEPTION 'wakeup subject and purpose differ' USING ERRCODE='42501';
  END IF;
  IF NEW.purpose='case_monitoring_recheck' AND NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.lifecycle='monitoring' AND c.next_check_at=NEW.due_at) THEN
    RAISE EXCEPTION 'case monitoring wakeup must match the monitoring case next check'
      USING ERRCODE='42501';
  END IF;
  IF NEW.purpose='case_reassessment' AND NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.lifecycle='monitoring') THEN
    RAISE EXCEPTION 'a case reassessment needs a monitoring case' USING ERRCODE='42501';
  END IF;
  IF NEW.supersedes_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments p
      WHERE p.tenant_id=NEW.tenant_id AND p.commitment_id=NEW.supersedes_id
        AND p.subject_kind=NEW.subject_kind AND p.subject_id=NEW.subject_id
        AND p.purpose=NEW.purpose AND p.store_id IS NOT DISTINCT FROM NEW.store_id
        AND p.status='superseded') THEN
    RAISE EXCEPTION 'a successor must name its own superseded predecessor' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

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
