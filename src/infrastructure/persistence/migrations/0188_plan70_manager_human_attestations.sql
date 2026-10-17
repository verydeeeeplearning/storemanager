-- Phase6: explicit human confirmation of one exact retained native completion contract.
-- No model text, completion facts, external receipt, approval or Case transition is inferred.
CREATE TABLE agent_manager_human_attestations (
  tenant_id uuid NOT NULL,
  attestation_id uuid NOT NULL,
  sequence bigint GENERATED ALWAYS AS IDENTITY,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  accepted_snapshot_id uuid NOT NULL,
  contract_hash text NOT NULL CHECK(contract_hash ~ '^[0-9a-f]{64}$'),
  case_version integer NOT NULL CHECK(case_version>0),
  confirmed boolean NOT NULL,
  actor_id uuid NOT NULL,
  actor_role text NOT NULL CHECK(actor_role IN ('owner','hq_admin','store_manager')),
  evidence_ref text NOT NULL,
  recorded_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>recorded_at),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  idempotency_key text NOT NULL CHECK(length(idempotency_key) BETWEEN 8 AND 200),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  PRIMARY KEY(tenant_id,attestation_id),
  UNIQUE(tenant_id,actor_id,idempotency_key),
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,accepted_snapshot_id)
    REFERENCES agent_accepted_intent_snapshots(tenant_id,snapshot_id),
  CHECK(evidence_ref='manager-completion-attestation:'||attestation_id::text)
);
ALTER TABLE agent_manager_human_attestations ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_human_attestations FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_human_attestation_read ON agent_manager_human_attestations FOR SELECT TO app
USING(tenant_id=app.current_tenant_id() AND actor_id::text=app.current_actor_id()
  AND expires_at>clock_timestamp() AND app.current_actor_role() IN ('owner','hq_admin','store_manager')
  AND EXISTS(SELECT 1 FROM tenant_memberships m
    WHERE m.tenant_id=agent_manager_human_attestations.tenant_id
      AND m.user_id=agent_manager_human_attestations.actor_id::text AND m.status='active'
       AND m.role=app.current_actor_role()
       AND (m.role IN ('owner','hq_admin') OR m.store_id=agent_manager_human_attestations.store_id)));
CREATE POLICY manager_human_attestation_insert ON agent_manager_human_attestations FOR INSERT TO app
WITH CHECK(tenant_id=app.current_tenant_id() AND actor_id::text=app.current_actor_id()
  AND actor_role=app.current_actor_role()
  AND current_setting('app.manager_principal_kind',true)='human');
CREATE OR REPLACE FUNCTION app.require_manager_human_attestation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.actor_role IS DISTINCT FROM app.current_actor_role()
    OR current_setting('app.manager_principal_kind',true) IS DISTINCT FROM 'human'
    OR NOT EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=NEW.tenant_id
      AND m.user_id=NEW.actor_id::text AND m.role=NEW.actor_role AND m.status='active'
      AND m.id::text=current_setting('app.manager_membership_ref',true)
      AND (m.role IN ('owner','hq_admin') OR m.store_id=NEW.store_id))
    OR NOT EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s
      JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
        AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id
        AND l.producer_run_id=s.producer_run_id
      JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id
      WHERE s.tenant_id=NEW.tenant_id AND s.snapshot_id=NEW.accepted_snapshot_id
        AND s.case_id=NEW.case_id AND s.store_id=NEW.store_id AND s.accepted_by=NEW.actor_id
        AND s.producer_kind='agent' AND s.expires_at=NEW.expires_at
        AND s.retention_policy_ref=NEW.retention_policy_ref
        AND c.store_id=NEW.store_id AND c.version=NEW.case_version AND c.owner_kind='agent'
        AND c.source_ref='accepted-intent:'||s.snapshot_id::text
        AND c.lifecycle NOT IN ('resolved','cancelled','failed','needs_takeover')
        AND s.expires_at>clock_timestamp() AND NEW.recorded_at<=clock_timestamp()
        AND NEW.recorded_at>=s.accepted_at)
  THEN RAISE EXCEPTION 'human confirmation requires current original accepted Case'
    USING ERRCODE='42501'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_human_attestation_binding BEFORE INSERT ON agent_manager_human_attestations
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_human_attestation();
CREATE OR REPLACE FUNCTION app.guard_manager_human_attestation_mutation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF TG_OP='DELETE' AND OLD.tenant_id=app.current_tenant_id()
    AND OLD.expires_at<=clock_timestamp() THEN RETURN OLD; END IF;
  RAISE EXCEPTION 'live human confirmation history is immutable' USING ERRCODE='42501';
END $$;
CREATE TRIGGER manager_human_attestation_immutable BEFORE UPDATE OR DELETE
  ON agent_manager_human_attestations FOR EACH ROW EXECUTE FUNCTION app.guard_manager_human_attestation_mutation();
REVOKE ALL ON agent_manager_human_attestations FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_human_attestations TO app;
GRANT USAGE ON SEQUENCE agent_manager_human_attestations_sequence_seq TO app;
CREATE OR REPLACE FUNCTION app.purge_manager_human_attestations(p_tenant uuid,p_limit integer)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE removed integer;
BEGIN
  IF p_tenant IS NULL OR p_tenant IS DISTINCT FROM app.current_tenant_id()
    OR p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 1000 THEN
    RAISE EXCEPTION 'human confirmation purge requires bounded tenant scope' USING ERRCODE='42501';
  END IF;
  DELETE FROM agent_manager_human_attestations WHERE (tenant_id,attestation_id) IN (
    SELECT tenant_id,attestation_id FROM agent_manager_human_attestations WHERE tenant_id=p_tenant
      AND expires_at<=clock_timestamp() ORDER BY expires_at,sequence LIMIT p_limit FOR UPDATE);
  GET DIAGNOSTICS removed=ROW_COUNT;
  RETURN removed;
END $$;
REVOKE ALL ON FUNCTION app.purge_manager_human_attestations(uuid,integer) FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.purge_manager_human_attestations(uuid,integer) TO app;

-- The same exact non-message source/run produces private output, independently of human messages.
CREATE TABLE agent_manager_operational_outputs (
  tenant_id uuid NOT NULL, output_id uuid NOT NULL, run_id uuid NOT NULL,
  tool_call_id text NOT NULL CHECK(length(btrim(tool_call_id)) BETWEEN 1 AND 200),
  case_id uuid NOT NULL, case_version integer NOT NULL CHECK(case_version>0), store_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL, owner_role text NOT NULL CHECK(owner_role IN ('owner','hq_admin','store_manager')),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  body text NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 8000),
  content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
  created_at timestamptz NOT NULL, expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  producer_run_version integer NOT NULL CHECK(producer_run_version>=0),
  producer_lease_owner text NOT NULL CHECK(btrim(producer_lease_owner)<>''),
  PRIMARY KEY(tenant_id,output_id), UNIQUE(tenant_id,run_id,tool_call_id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES agent_manager_case_run_bindings(tenant_id,run_id),
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id)
);
ALTER TABLE agent_manager_operational_outputs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_operational_outputs FORCE ROW LEVEL SECURITY;
CREATE POLICY private_operational_output ON agent_manager_operational_outputs FOR ALL TO app
USING(tenant_id=app.current_tenant_id() AND owner_actor_id::text=app.current_actor_id()
  AND owner_role=app.current_actor_role() AND expires_at>clock_timestamp()
  AND app.manager_conversation_member(tenant_id,store_id))
WITH CHECK(tenant_id=app.current_tenant_id() AND owner_actor_id::text=app.current_actor_id()
  AND owner_role=app.current_actor_role() AND expires_at>clock_timestamp()
  AND app.manager_conversation_member(tenant_id,store_id));
CREATE OR REPLACE FUNCTION app.require_manager_operational_output() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_manager_case_run_bindings b
    JOIN agent_manager_wakeups w ON w.tenant_id=b.tenant_id AND w.run_id=b.run_id
    JOIN manager_cases c ON c.tenant_id=b.tenant_id AND c.case_id=b.case_id
    JOIN graph_runs r ON r.tenant_id=b.tenant_id AND r.run_id=b.run_id
    JOIN proactive_service_principals p ON p.tenant_id=b.tenant_id
    LEFT JOIN agent_accepted_intent_snapshots s ON s.tenant_id=b.tenant_id AND s.snapshot_id=b.accepted_snapshot_id
    LEFT JOIN agent_manager_deadline_sources d ON d.tenant_id=b.tenant_id AND d.source_id=b.grant_alert_id
    WHERE b.tenant_id=NEW.tenant_id AND b.run_id=NEW.run_id AND b.case_id=NEW.case_id
      AND b.store_id=NEW.store_id AND b.retention_policy_ref=NEW.retention_policy_ref
      AND c.version=NEW.case_version AND c.owner_kind='agent'
      AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring')
      AND w.kind IN ('scheduled','source_receipt') AND w.subject_id=NEW.case_id
      AND w.acting_for_actor_id=NEW.owner_actor_id AND w.acting_for_role=NEW.owner_role
      AND w.expires_at>clock_timestamp() AND NEW.created_at<=clock_timestamp()
      AND NEW.created_at>=w.prepared_at
      AND NEW.expires_at<=COALESCE(s.expires_at,d.expires_at)
      AND r.run_version=NEW.producer_run_version AND r.lease_owner=NEW.producer_lease_owner
      AND r.lease_expires_at>clock_timestamp() AND r.stop_requested_at IS NULL
      AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
      AND r.runtime_identity->>'actor_id'=p.principal_id::text AND p.active
      AND r.runtime_identity->'authority_context'->>'service_credential_version'=p.credential_version
      AND r.runtime_identity->'authority_context'->>'service_revocation_epoch'=p.revocation_epoch::text)
  THEN RAISE EXCEPTION 'operational output requires its current source Case run'
    USING ERRCODE='42501'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER operational_output_binding BEFORE INSERT ON agent_manager_operational_outputs
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_operational_output();
CREATE TRIGGER operational_output_immutable BEFORE UPDATE ON agent_manager_operational_outputs
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
REVOKE ALL ON agent_manager_operational_outputs FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_operational_outputs TO app;

CREATE OR REPLACE FUNCTION app.purge_manager_operational_outputs(p_tenant uuid,p_limit integer)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE removed integer;
BEGIN
  IF p_tenant IS NULL OR p_tenant IS DISTINCT FROM app.current_tenant_id()
    OR p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 1000 THEN
    RAISE EXCEPTION 'operational output purge requires bounded tenant scope' USING ERRCODE='42501';
  END IF;
  DELETE FROM agent_manager_operational_outputs WHERE (tenant_id,output_id) IN (
    SELECT tenant_id,output_id FROM agent_manager_operational_outputs WHERE tenant_id=p_tenant
      AND expires_at<=clock_timestamp() ORDER BY expires_at,output_id LIMIT p_limit FOR UPDATE);
  GET DIAGNOSTICS removed=ROW_COUNT;
  RETURN removed;
END $$;
REVOKE ALL ON FUNCTION app.purge_manager_operational_outputs(uuid,integer) FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.purge_manager_operational_outputs(uuid,integer) TO app;

CREATE OR REPLACE FUNCTION app.purge_manager_agent_case_notes(p_tenant uuid,p_limit integer)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE removed integer;
BEGIN
  IF p_tenant IS NULL OR p_tenant IS DISTINCT FROM app.current_tenant_id()
    OR p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 1000 THEN
    RAISE EXCEPTION 'private Case note purge requires bounded tenant scope' USING ERRCODE='42501';
  END IF;
  DELETE FROM agent_manager_case_notes WHERE (tenant_id,note_id) IN (
    SELECT tenant_id,note_id FROM agent_manager_case_notes WHERE tenant_id=p_tenant
      AND expires_at<=clock_timestamp() ORDER BY expires_at,note_id LIMIT p_limit FOR UPDATE);
  GET DIAGNOSTICS removed=ROW_COUNT;
  RETURN removed;
END $$;
REVOKE ALL ON FUNCTION app.purge_manager_agent_case_notes(uuid,integer) FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.purge_manager_agent_case_notes(uuid,integer) TO app;

-- One explicit positive confirmation wakes exactly its already accepted Case.
-- Only closed witness metadata is exposed to the tenant-worker inbox.
CREATE OR REPLACE FUNCTION app.manager_completion_confirmation_source(
  p_tenant uuid,p_attestation uuid,p_finalize_run uuid DEFAULT NULL)
RETURNS TABLE(attestation_id uuid,accepted_snapshot_id uuid,case_id uuid,case_version integer,
  store_id uuid,actor_id uuid,actor_role text,confirmed boolean,contract_hash text,business_date date)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF p_tenant IS NULL OR p_tenant IS DISTINCT FROM app.current_tenant_id() THEN
    RAISE EXCEPTION 'confirmation source requires current tenant scope' USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT a.attestation_id,a.accepted_snapshot_id,a.case_id,a.case_version,
    a.store_id,a.actor_id,a.actor_role,a.confirmed,a.contract_hash,
    COALESCE((s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'business_date')::date,
      timezone('Asia/Seoul',a.recorded_at)::date)
  FROM agent_manager_human_attestations a
  JOIN agent_accepted_intent_snapshots s ON s.tenant_id=a.tenant_id AND s.snapshot_id=a.accepted_snapshot_id
    AND s.case_id=a.case_id AND s.store_id=a.store_id AND s.accepted_by=a.actor_id AND s.producer_kind='agent'
  JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
    AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id
  JOIN graph_runs original ON original.tenant_id=s.tenant_id AND original.run_id=s.producer_run_id
  JOIN manager_cases c ON c.tenant_id=a.tenant_id AND c.case_id=a.case_id AND c.store_id=a.store_id
    AND c.source_type='manager_intent' AND c.source_ref='accepted-intent:'||s.snapshot_id::text
  WHERE a.tenant_id=p_tenant AND a.attestation_id=p_attestation AND a.confirmed
    AND a.recorded_at<=clock_timestamp() AND a.expires_at=s.expires_at AND a.expires_at>clock_timestamp()
    AND a.retention_policy_ref=s.retention_policy_ref
    AND NOT EXISTS(SELECT 1 FROM agent_manager_human_attestations newer WHERE newer.tenant_id=a.tenant_id
      AND newer.case_id=a.case_id AND newer.accepted_snapshot_id=a.accepted_snapshot_id
      AND newer.contract_hash=a.contract_hash AND newer.case_version=a.case_version AND newer.sequence>a.sequence)
    AND EXISTS(SELECT 1 FROM tenant_memberships recorded WHERE recorded.tenant_id=a.tenant_id
      AND recorded.user_id=a.actor_id::text AND recorded.role=a.actor_role AND recorded.status='active'
      AND (recorded.role IN ('owner','hq_admin') OR recorded.store_id=a.store_id))
    AND EXISTS(SELECT 1 FROM tenant_memberships origin_member WHERE origin_member.tenant_id=a.tenant_id
      AND origin_member.user_id=a.actor_id::text AND origin_member.status='active'
      AND origin_member.role=original.runtime_identity->'authority_context'->>'acting_for_role'
      AND (origin_member.role IN ('owner','hq_admin') OR origin_member.store_id=a.store_id))
    AND (app.current_actor_id() IS NULL OR (a.actor_id::text=app.current_actor_id()
      AND app.manager_conversation_member(a.tenant_id,a.store_id)))
    AND ((p_finalize_run IS NULL AND c.version=a.case_version AND c.owner_kind='agent'
      AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring'))
      OR (p_finalize_run IS NOT NULL AND app.current_actor_id() IS NOT NULL AND c.lifecycle='resolved'
        AND EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts terminal
          JOIN agent_manager_wakeups w ON w.tenant_id=terminal.tenant_id AND w.run_id=terminal.run_id
          JOIN agent_source_event_receipts e ON e.tenant_id=w.tenant_id AND e.receipt_id=w.source_id
          WHERE terminal.tenant_id=a.tenant_id AND terminal.run_id=p_finalize_run AND terminal.case_id=a.case_id
            AND terminal.store_id=a.store_id AND terminal.action='complete_case' AND terminal.terminal
            AND terminal.before_version=a.case_version AND terminal.after_version=c.version
            AND terminal.expires_at>clock_timestamp() AND terminal.created_at>=w.prepared_at
            AND terminal.created_at<w.expires_at AND w.kind='source_receipt' AND w.subject_id=a.case_id
            AND e.source='manager.completion_confirmations' AND e.source_row_id=a.attestation_id)));
END $$;
REVOKE ALL ON FUNCTION app.manager_completion_confirmation_source(uuid,uuid,uuid) FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.manager_completion_confirmation_source(uuid,uuid,uuid) TO app;

CREATE OR REPLACE FUNCTION app.require_manager_confirmation_receipt() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE witness record; expected_hash text;
BEGIN
  IF NEW.source<>'manager.completion_confirmations' THEN RETURN NEW; END IF;
  SELECT * INTO witness FROM app.manager_completion_confirmation_source(NEW.tenant_id,NEW.source_row_id,NULL);
  IF witness.attestation_id IS NULL OR app.current_actor_id() IS NULL
    OR witness.actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR current_setting('app.manager_principal_kind',true) IS DISTINCT FROM 'human'
    OR NEW.actor_ref IS DISTINCT FROM witness.actor_id::text OR NEW.store_id IS DISTINCT FROM witness.store_id
    OR NEW.business_date IS DISTINCT FROM witness.business_date THEN
    RAISE EXCEPTION 'confirmation receipt requires its current exact human proof' USING ERRCODE='42501';
  END IF;
  expected_hash:=encode(digest(convert_to(
    '{"accepted_snapshot_id":'||to_jsonb(witness.accepted_snapshot_id::text)::text||
    ',"actor_id":'||to_jsonb(witness.actor_id::text)::text||',"actor_role":'||to_jsonb(witness.actor_role)::text||
    ',"attestation_id":'||to_jsonb(witness.attestation_id::text)::text||',"case_id":'||to_jsonb(witness.case_id::text)::text||
    ',"case_version":'||witness.case_version::text||',"confirmed":true,"contract_hash":'||to_jsonb(witness.contract_hash)::text||
    ',"store_id":'||to_jsonb(witness.store_id::text)::text||'}','UTF8'),'sha256'),'hex');
  IF NEW.payload_hash IS DISTINCT FROM expected_hash THEN
    RAISE EXCEPTION 'confirmation receipt differs from canonical proof metadata' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_confirmation_receipt_binding BEFORE INSERT ON agent_source_event_receipts
  FOR EACH ROW WHEN(NEW.source='manager.completion_confirmations') EXECUTE FUNCTION app.require_manager_confirmation_receipt();

CREATE OR REPLACE FUNCTION app.require_manager_confirmation_wake_bundle() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.confirmed AND NOT EXISTS(SELECT 1 FROM agent_source_event_receipts e
    WHERE e.tenant_id=NEW.tenant_id AND e.source='manager.completion_confirmations'
      AND e.source_row_id=NEW.attestation_id AND e.store_id=NEW.store_id AND e.actor_ref=NEW.actor_id::text) THEN
    RAISE EXCEPTION 'positive confirmation requires its atomic source receipt' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER manager_confirmation_atomic_wake AFTER INSERT ON agent_manager_human_attestations
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_manager_confirmation_wake_bundle();

-- Keep previous source matching bytes/behavior behind the same closed public seam.
-- The harness drops public tables but retains app functions. 0187 restores the
-- original matcher on every migration pass; copy its exact installed definition
-- without renaming its OID or colliding with a retained sibling function.
DO $$
DECLARE installed_definition text;
BEGIN
  SELECT pg_get_functiondef('app.manager_agent_receipt_matches_case(uuid,uuid,uuid)'::regprocedure)
    INTO installed_definition;
  EXECUTE replace(installed_definition,'FUNCTION app.manager_agent_receipt_matches_case(',
    'FUNCTION app.manager_agent_receipt_matches_case_without_confirmation(');
END $$;
REVOKE ALL ON FUNCTION app.manager_agent_receipt_matches_case_without_confirmation(uuid,uuid,uuid)
  FROM PUBLIC,app,authenticated;
CREATE OR REPLACE FUNCTION app.manager_agent_receipt_matches_case(p_tenant uuid,p_receipt uuid,p_case uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() THEN RETURN false; END IF;
  RETURN app.manager_agent_receipt_matches_case_without_confirmation(p_tenant,p_receipt,p_case)
    OR EXISTS(SELECT 1 FROM agent_source_event_receipts e
      JOIN LATERAL app.manager_completion_confirmation_source(p_tenant,e.source_row_id,NULL) proof ON true
      WHERE e.tenant_id=p_tenant AND e.receipt_id=p_receipt AND e.source='manager.completion_confirmations'
        AND proof.case_id=p_case AND proof.store_id=e.store_id AND proof.actor_id::text=e.actor_ref
        AND proof.business_date=e.business_date);
END $$;
REVOKE ALL ON FUNCTION app.manager_agent_receipt_matches_case(uuid,uuid,uuid),
  app.require_manager_confirmation_receipt(),
  app.require_manager_confirmation_wake_bundle() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.manager_agent_receipt_matches_case(uuid,uuid,uuid),
  app.require_manager_confirmation_receipt(),
  app.require_manager_confirmation_wake_bundle() TO app;
