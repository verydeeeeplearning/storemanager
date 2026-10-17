-- PLAN70 Phase6: accepted operational Case/source -> immutable service run.
-- Original message checks, private TTL and legacy source target readers are preserved.
CREATE TABLE agent_manager_deadline_sources (
  tenant_id uuid NOT NULL REFERENCES tenants(id), source_id uuid NOT NULL,
  store_id uuid NOT NULL, grant_id uuid NOT NULL, alert_date date NOT NULL,
  deadline date NOT NULL, days_left integer NOT NULL CHECK(days_left IN (3,7)),
  eligibility text NOT NULL CHECK(eligibility IN ('pass','unknown')),
  payload_hash text NOT NULL CHECK(payload_hash ~ '^[0-9a-f]{64}$'),
  created_at timestamptz NOT NULL, expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  PRIMARY KEY(tenant_id,source_id), UNIQUE(tenant_id,store_id,grant_id,alert_date),
  FOREIGN KEY(tenant_id,store_id,grant_id,alert_date) REFERENCES grant_deadline_alerts,
  CHECK(deadline-alert_date=days_left)
);
CREATE TRIGGER manager_deadline_source_immutable BEFORE UPDATE OR DELETE ON agent_manager_deadline_sources
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
ALTER TABLE agent_manager_deadline_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_deadline_sources FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_deadline_source ON agent_manager_deadline_sources FOR ALL TO app
  USING(tenant_id=app.current_tenant_id()) WITH CHECK(tenant_id=app.current_tenant_id());
REVOKE ALL ON agent_manager_deadline_sources FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_deadline_sources TO app;

CREATE OR REPLACE FUNCTION app.require_manager_deadline_source()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id() OR NEW.created_at>clock_timestamp()
    OR NEW.expires_at<=clock_timestamp() OR NEW.expires_at>NEW.created_at+interval '365 days'
    OR NOT EXISTS(SELECT 1 FROM grant_deadline_alerts a WHERE a.tenant_id=NEW.tenant_id
      AND a.store_id=NEW.store_id AND a.grant_id=NEW.grant_id AND a.alert_date=NEW.alert_date
      AND a.deadline=NEW.deadline AND a.days_left=NEW.days_left)
    OR NEW.payload_hash IS DISTINCT FROM encode(digest(convert_to(
      '{"alert_date":'||to_jsonb(NEW.alert_date::text)::text||
      ',"days_left":'||NEW.days_left::text||',"deadline":'||to_jsonb(NEW.deadline::text)::text||
      ',"eligibility":'||to_jsonb(NEW.eligibility)::text||',"grant_id":'||to_jsonb(NEW.grant_id::text)::text||'}',
      'UTF8'),'sha256'),'hex') THEN
    RAISE EXCEPTION 'deadline source differs from the original alert' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_deadline_source_binding BEFORE INSERT ON agent_manager_deadline_sources
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_deadline_source();

CREATE TABLE agent_manager_case_run_bindings (
  tenant_id uuid NOT NULL, run_id uuid NOT NULL, case_id uuid NOT NULL, store_id uuid NOT NULL,
  accepted_snapshot_id uuid, grant_alert_id uuid,
  frozen_case_version integer NOT NULL CHECK(frozen_case_version>0), business_date date,
  source_payload_sha256 text NOT NULL CHECK(source_payload_sha256 ~ '^[0-9a-f]{64}$'),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  expires_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,run_id), FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,accepted_snapshot_id) REFERENCES agent_accepted_intent_snapshots,
  FOREIGN KEY(tenant_id,grant_alert_id) REFERENCES agent_manager_deadline_sources,
  CHECK((accepted_snapshot_id IS NULL)<>(grant_alert_id IS NULL))
);
CREATE INDEX manager_case_operational_runs ON agent_manager_case_run_bindings(tenant_id,case_id,run_id);
CREATE TRIGGER manager_case_run_binding_immutable BEFORE UPDATE OR DELETE ON agent_manager_case_run_bindings
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
ALTER TABLE agent_manager_case_run_bindings ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_case_run_bindings FORCE ROW LEVEL SECURITY;
CREATE POLICY current_manager_case_run_binding ON agent_manager_case_run_bindings FOR ALL TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
REVOKE ALL ON agent_manager_case_run_bindings FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_case_run_bindings TO app;

-- No private payload is returned to tenant inbox discovery. The acceptor's original
-- role is retained; a receipt actor cannot become acting_for or choose another role.
CREATE OR REPLACE FUNCTION app.manager_agent_operational_target(p_tenant uuid,p_case uuid)
RETURNS TABLE(case_id uuid,store_id uuid,accepted_by uuid,acting_for_role text,
  snapshot_id uuid,feature_id text,business_date date,expires_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'operational discovery is tenant-worker metadata only' USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT c.case_id,c.store_id,s.accepted_by,
    r.runtime_identity->'authority_context'->>'acting_for_role',s.snapshot_id,c.feature_id,
    (s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'business_date')::date,s.expires_at
  FROM manager_cases c JOIN agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id AND s.case_id=c.case_id
  JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
    AND l.command_receipt_id=s.command_receipt_id AND l.case_id=s.case_id AND l.producer_run_id=s.producer_run_id
  JOIN agent_intent_commands cmd ON cmd.tenant_id=s.tenant_id AND cmd.command_receipt_id=s.command_receipt_id
    AND cmd.actor_id=s.accepted_by
  JOIN graph_runs r ON r.tenant_id=s.tenant_id AND r.run_id=s.producer_run_id
  WHERE c.tenant_id=p_tenant AND c.case_id=p_case AND c.store_id=s.store_id AND s.producer_kind='agent'
    AND c.source_type='manager_intent' AND c.source_ref='accepted-intent:'||s.snapshot_id::text
    AND c.owner_kind='agent' AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring')
    AND s.expires_at>clock_timestamp() AND EXISTS(SELECT 1 FROM tenant_memberships m
      WHERE m.tenant_id=s.tenant_id AND m.user_id=s.accepted_by::text AND m.status='active'
      AND m.role=r.runtime_identity->'authority_context'->>'acting_for_role'
      AND (m.role IN ('owner','hq_admin') OR m.store_id=s.store_id));
END $$;

CREATE OR REPLACE FUNCTION app.manager_agent_deadline_owner(p_tenant uuid,p_store uuid)
RETURNS TABLE(accepted_by uuid,acting_for_role text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'deadline owner discovery is tenant-worker metadata only' USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT actor.id,m.role FROM tenant_memberships m
    JOIN users actor ON actor.tenant_id=m.tenant_id AND actor.id::text=m.user_id
    JOIN stores st
    ON st.tenant_id=m.tenant_id AND st.id=p_store
    WHERE m.tenant_id=p_tenant AND m.status='active' AND m.role IN ('owner','hq_admin')
      AND NOT EXISTS(SELECT 1 FROM proactive_service_principals p WHERE p.tenant_id=m.tenant_id
        AND p.principal_id::text=m.user_id)
    ORDER BY CASE m.role WHEN 'owner' THEN 0 ELSE 1 END,actor.id,m.id LIMIT 1;
END $$;

CREATE OR REPLACE FUNCTION app.manager_agent_receipt_matches_case(p_tenant uuid,p_receipt uuid,p_case uuid)
RETURNS boolean LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() THEN RETURN false; END IF;
  RETURN EXISTS(SELECT 1 FROM agent_source_event_receipts e
    JOIN manager_cases c ON c.tenant_id=e.tenant_id AND c.store_id=e.store_id
    JOIN agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id AND s.case_id=c.case_id
      AND s.store_id=c.store_id AND s.producer_kind='agent' AND s.expires_at>clock_timestamp()
    WHERE e.tenant_id=p_tenant AND e.receipt_id=p_receipt AND c.case_id=p_case
      AND c.source_ref='accepted-intent:'||s.snapshot_id::text
      AND (app.current_actor_id() IS NULL OR (s.accepted_by::text=app.current_actor_id()
        AND app.manager_conversation_member(c.tenant_id,c.store_id)))
      AND (
      (e.source IN ('finance.menu_costs','finance.sales') AND c.feature_id='F05'
        AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'business_date'=e.business_date::text)
      OR (e.source='schedule.vacancy_replies' AND c.feature_id='F03' AND EXISTS(
        SELECT 1 FROM schedule_vacancy_artifacts a JOIN schedule_vacancies v
          ON v.tenant_id=a.tenant_id AND v.id=a.vacancy_id AND v.store_id=a.store_id
        JOIN manager_vacancy_contact_preparations prep ON prep.tenant_id=a.tenant_id
          AND prep.store_id=a.store_id AND prep.vacancy_id=a.vacancy_id AND prep.case_id=c.case_id
          AND (prep.manager_contact_preview->'contact'->'recipient_ids') ? a.subject_staff_id
        JOIN schedule_cycles cycle ON cycle.tenant_id=prep.tenant_id AND cycle.id=prep.cycle_id
          AND cycle.store_id=prep.store_id AND cycle.status<>'cancelled'
        WHERE a.tenant_id=e.tenant_id AND a.id=e.source_row_id AND a.store_id=e.store_id
          AND a.actor_role='staff' AND a.actor_id=a.subject_staff_id AND a.subject_staff_id=e.actor_ref
          AND a.artifact_kind IN ('candidate_response','withdrawal','employee_objection')
          AND timezone('Asia/Seoul',v.shift_start_at)::date=e.business_date
          AND (s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'business_date')::date
              BETWEEN cycle.week_start AND cycle.week_start+6
          AND timezone(cycle.timezone,v.shift_start_at)::date BETWEEN cycle.week_start AND cycle.week_start+6))
      OR (e.source='grant.deadline_alerts' AND c.feature_id='F06' AND EXISTS(
        SELECT 1 FROM agent_manager_deadline_sources d WHERE d.tenant_id=e.tenant_id
          AND d.source_id=e.source_row_id AND d.store_id=e.store_id AND d.expires_at>clock_timestamp()
          AND (('grant:'||d.grant_id::text)=ANY(c.canonical_refs)
            OR (s.payload->'reviewed_payload'->'target_refs') ? ('grant:'||d.grant_id::text))))
)
  );
END $$;

CREATE OR REPLACE FUNCTION app.manager_agent_receipt_targets(p_tenant uuid,p_receipt uuid)
RETURNS TABLE(case_id uuid,accepted_by uuid,acting_for_role text,owner_kind text,lifecycle text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'native source target lookup is tenant-worker metadata only' USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT DISTINCT c.case_id,s.accepted_by,
    r.runtime_identity->'authority_context'->>'acting_for_role',c.owner_kind,c.lifecycle
  FROM agent_source_event_receipts e JOIN manager_cases c ON c.tenant_id=e.tenant_id AND c.store_id=e.store_id
  JOIN agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id AND s.case_id=c.case_id AND s.store_id=c.store_id
  JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
    AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id
  JOIN graph_runs r ON r.tenant_id=s.tenant_id AND r.run_id=s.producer_run_id
  WHERE e.tenant_id=p_tenant AND e.receipt_id=p_receipt AND e.status='processing'
    AND c.source_type='manager_intent' AND c.source_ref='accepted-intent:'||s.snapshot_id::text
    AND (c.lifecycle IN ('detected','assessing','planned','executing','monitoring','needs_takeover')
      OR e.source='grant.deadline_alerts')
    AND s.producer_kind='agent' AND s.expires_at>clock_timestamp()
    AND EXISTS(SELECT 1 FROM tenant_memberships membership WHERE membership.tenant_id=s.tenant_id
      AND membership.user_id=s.accepted_by::text AND membership.status='active'
      AND membership.role=r.runtime_identity->'authority_context'->>'acting_for_role'
      AND (membership.role IN ('owner','hq_admin') OR membership.store_id=s.store_id))
    AND app.manager_agent_receipt_matches_case(p_tenant,p_receipt,c.case_id)
    ORDER BY c.case_id;
END $$;

-- Keep the exact old trigger function/OID; restrict it to its original message branch.
DROP TRIGGER manager_agent_wakeup_binding ON agent_manager_wakeups;
CREATE TRIGGER manager_message_wakeup_binding BEFORE INSERT OR UPDATE ON agent_manager_wakeups
  FOR EACH ROW WHEN(NEW.kind='message') EXECUTE FUNCTION app.require_manager_agent_wakeup();
CREATE OR REPLACE FUNCTION app.require_operational_manager_wakeup()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE run_identity jsonb; run_authority jsonb; case_row manager_cases;
BEGIN
  IF TG_OP='UPDATE' OR NEW.kind NOT IN ('scheduled','source_receipt')
    OR NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.conversation_id IS NOT NULL OR NEW.message_id IS NOT NULL
    OR NEW.prepared_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR NEW.expires_at>NEW.prepared_at+interval '1 hour' THEN
    RAISE EXCEPTION 'operational wake requires its current bounded source owner' USING ERRCODE='42501';
  END IF;
  SELECT * INTO case_row FROM manager_cases WHERE tenant_id=NEW.tenant_id AND case_id=NEW.subject_id FOR UPDATE;
  IF case_row.case_id IS NULL OR case_row.store_id<>NEW.store_id OR case_row.owner_kind<>'agent'
    OR case_row.lifecycle NOT IN ('detected','assessing','planned','executing','monitoring') THEN
    RAISE EXCEPTION 'operational wake requires its exact active agent Case' USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s JOIN agent_accepted_intent_links l
      ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id AND l.case_id=s.case_id
      AND l.command_receipt_id=s.command_receipt_id AND l.producer_run_id=s.producer_run_id
      JOIN graph_runs original_run ON original_run.tenant_id=s.tenant_id AND original_run.run_id=s.producer_run_id
      WHERE s.tenant_id=NEW.tenant_id AND s.case_id=NEW.subject_id AND s.store_id=NEW.store_id
        AND s.accepted_by=NEW.acting_for_actor_id AND s.producer_kind='agent' AND s.expires_at>=NEW.expires_at
        AND original_run.runtime_identity->'authority_context'->>'acting_for_role'=NEW.acting_for_role
        AND case_row.source_ref='accepted-intent:'||s.snapshot_id::text)
    AND NOT (NEW.kind='source_receipt' AND case_row.source_type='grant_deadline' AND EXISTS(
      SELECT 1 FROM agent_source_event_receipts e JOIN agent_manager_deadline_sources d
        ON d.tenant_id=e.tenant_id AND d.source_id=e.source_row_id AND d.store_id=e.store_id
      WHERE e.tenant_id=NEW.tenant_id AND e.receipt_id=NEW.source_id AND e.source='grant.deadline_alerts'
        AND case_row.source_ref='grant-deadline:'||d.source_id::text AND d.expires_at>=NEW.expires_at
        AND case_row.title='지원사업 마감 확인' AND case_row.goal_ref='goal:grant-deadline:'||d.source_id::text)) THEN
    RAISE EXCEPTION 'operational wake has no current accepted or informational source' USING ERRCODE='42501';
  END IF;
  IF NEW.kind='scheduled' THEN
    IF NEW.occurrence_key<>'once' OR NEW.idempotency_key IS DISTINCT FROM
        'manager-agent:scheduled:'||NEW.source_id::text||':'||NEW.subject_id::text||':once'
      OR NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments c JOIN agent_wakeup_claims k
        ON k.tenant_id=c.tenant_id AND k.commitment_id=c.commitment_id
        WHERE c.tenant_id=NEW.tenant_id AND c.commitment_id=NEW.source_id AND c.subject_id=NEW.subject_id
          AND c.store_id=NEW.store_id AND c.purpose='case_agent_followup' AND c.status='active'
          AND c.due_at<=clock_timestamp() AND case_row.next_check_at=c.due_at
          AND k.status='claimed' AND k.lease_until>clock_timestamp()) THEN
      RAISE EXCEPTION 'operational scheduled wake differs from its live due claim' USING ERRCODE='42501';
    END IF;
  ELSIF NEW.idempotency_key IS DISTINCT FROM
      'manager-agent:source_receipt:'||NEW.source_id::text||':'||NEW.subject_id::text
    OR NOT EXISTS(SELECT 1 FROM agent_source_event_receipts e WHERE e.tenant_id=NEW.tenant_id
      AND e.receipt_id=NEW.source_id AND e.store_id=NEW.store_id AND e.status='processing'
      AND e.lease_until>clock_timestamp()
      AND e.source IN ('finance.menu_costs','finance.sales','schedule.vacancy_replies','grant.deadline_alerts')) THEN
    RAISE EXCEPTION 'operational source wake differs from its live supported receipt' USING ERRCODE='42501';
  END IF;
  SELECT r.runtime_identity INTO run_identity FROM graph_runs r JOIN proactive_service_principals p
    ON p.tenant_id=r.tenant_id WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id AND r.capability='mgr01'
    AND p.active AND r.runtime_identity->>'actor_id'=p.principal_id::text
    AND r.runtime_identity->'authority_context'->>'service_credential_version'=p.credential_version
    AND r.runtime_identity->'authority_context'->>'service_revocation_epoch'=p.revocation_epoch::text;
  run_authority:=run_identity->'authority_context';
  IF run_identity IS NULL OR run_identity->>'actor_role'<>'platform_service_account'
    OR run_identity->>'auth_type'<>'platform_service_account'
    OR run_identity->>'caller_actor_id' IS DISTINCT FROM NEW.acting_for_actor_id::text
    OR run_identity->>'store_id' IS DISTINCT FROM NEW.store_id::text
    OR run_identity->>'idempotency_key' IS DISTINCT FROM NEW.idempotency_key
    OR run_authority->>'manager_stage' IS DISTINCT FROM 'agent'
    OR run_authority->>'manager_wakeup_kind' IS DISTINCT FROM NEW.kind
    OR run_authority->>'manager_case_id' IS DISTINCT FROM NEW.subject_id::text
    OR (run_authority->>'manager_case_version')::integer IS DISTINCT FROM case_row.version
    OR run_authority->>'manager_source_id' IS DISTINCT FROM NEW.source_id::text
    OR run_authority->>'acting_for_actor_id' IS DISTINCT FROM NEW.acting_for_actor_id::text
    OR run_authority->>'acting_for_role' IS DISTINCT FROM NEW.acting_for_role
    OR run_authority->>'manager_input_sha256' IS DISTINCT FROM NEW.source_sha256
    OR (run_authority->>'manager_input_prepared_at')::timestamptz IS DISTINCT FROM NEW.prepared_at
    OR (run_authority->>'manager_input_expires_at')::timestamptz IS DISTINCT FROM NEW.expires_at THEN
    RAISE EXCEPTION 'operational wake differs from its frozen service run' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER operational_manager_wakeup_binding BEFORE INSERT OR UPDATE ON agent_manager_wakeups
  FOR EACH ROW WHEN(NEW.kind<>'message') EXECUTE FUNCTION app.require_operational_manager_wakeup();
DROP POLICY private_manager_agent_wakeup ON agent_manager_wakeups;
CREATE POLICY private_manager_agent_wakeup ON agent_manager_wakeups FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND acting_for_role=app.current_actor_role() AND app.manager_conversation_member(tenant_id,store_id)
    AND (kind<>'message' OR app.manager_conversation_visible(tenant_id,conversation_id)))
  WITH CHECK(tenant_id=app.current_tenant_id() AND acting_for_actor_id::text=app.current_actor_id()
    AND acting_for_role=app.current_actor_role() AND app.manager_conversation_member(tenant_id,store_id)
    AND (kind<>'message' OR app.manager_conversation_visible(tenant_id,conversation_id)));

CREATE OR REPLACE FUNCTION app.require_manager_case_run_binding()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE wake_row agent_manager_wakeups; case_row manager_cases; snapshot_row agent_accepted_intent_snapshots;
  deadline_row agent_manager_deadline_sources; source_hash text; expected_hash text; review_hash text;
BEGIN
  SELECT * INTO wake_row FROM agent_manager_wakeups WHERE tenant_id=NEW.tenant_id AND run_id=NEW.run_id;
  SELECT * INTO case_row FROM manager_cases WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id FOR UPDATE;
  IF wake_row.subject_id IS DISTINCT FROM NEW.case_id OR wake_row.store_id IS DISTINCT FROM NEW.store_id
    OR case_row.store_id IS DISTINCT FROM NEW.store_id OR case_row.version IS DISTINCT FROM NEW.frozen_case_version
    OR wake_row.expires_at IS DISTINCT FROM NEW.expires_at OR NEW.expires_at<=clock_timestamp() THEN
    RAISE EXCEPTION 'Case run binding differs from its exact source/run/version' USING ERRCODE='42501';
  END IF;
  IF NEW.accepted_snapshot_id IS NOT NULL THEN
    SELECT * INTO snapshot_row FROM agent_accepted_intent_snapshots WHERE tenant_id=NEW.tenant_id
      AND snapshot_id=NEW.accepted_snapshot_id AND case_id=NEW.case_id AND store_id=NEW.store_id
      AND accepted_by=wake_row.acting_for_actor_id AND expires_at>=NEW.expires_at AND producer_kind='agent';
    IF snapshot_row.snapshot_id IS NULL OR case_row.source_ref<>'accepted-intent:'||snapshot_row.snapshot_id::text
      OR snapshot_row.retention_policy_ref<>NEW.retention_policy_ref
      OR NOT EXISTS(SELECT 1 FROM agent_accepted_intent_links l WHERE l.tenant_id=snapshot_row.tenant_id
        AND l.snapshot_id=snapshot_row.snapshot_id AND l.case_id=snapshot_row.case_id
        AND l.command_receipt_id=snapshot_row.command_receipt_id AND l.producer_run_id=snapshot_row.producer_run_id)
      OR NOT EXISTS(SELECT 1 FROM graph_runs original_run WHERE original_run.tenant_id=snapshot_row.tenant_id
        AND original_run.run_id=snapshot_row.producer_run_id
        AND original_run.runtime_identity->'authority_context'->>'acting_for_role'=wake_row.acting_for_role)
      OR (case_row.feature_id<>'F06' AND NEW.business_date IS DISTINCT FROM
          (snapshot_row.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'business_date')::date) THEN
      RAISE EXCEPTION 'operational binding has no exact current retained acceptance' USING ERRCODE='42501';
    END IF;
    review_hash:=snapshot_row.review_hash;
  ELSE
    SELECT * INTO deadline_row FROM agent_manager_deadline_sources WHERE tenant_id=NEW.tenant_id
      AND source_id=NEW.grant_alert_id AND store_id=NEW.store_id AND expires_at>=NEW.expires_at;
    IF deadline_row.source_id IS NULL OR case_row.source_type<>'grant_deadline'
      OR case_row.source_ref<>'grant-deadline:'||deadline_row.source_id::text
      OR deadline_row.retention_policy_ref<>NEW.retention_policy_ref OR NEW.business_date<>deadline_row.alert_date THEN
      RAISE EXCEPTION 'informational binding differs from original deadline source' USING ERRCODE='42501';
    END IF;
  END IF;
  IF wake_row.kind='source_receipt' THEN
    IF NEW.accepted_snapshot_id IS NOT NULL AND NOT app.manager_agent_receipt_matches_case(
      NEW.tenant_id,wake_row.source_id,NEW.case_id) THEN
      RAISE EXCEPTION 'source receipt does not reach this exact reviewed Case' USING ERRCODE='42501';
    END IF;
    SELECT e.payload_hash INTO source_hash FROM agent_source_event_receipts e WHERE e.tenant_id=NEW.tenant_id
      AND e.receipt_id=wake_row.source_id AND e.store_id=NEW.store_id;
  ELSE
    SELECT encode(digest(convert_to('{"commitment_id":'||to_jsonb(c.commitment_id::text)::text||
      ',"due_at":'||to_jsonb(to_char(timezone('UTC',c.due_at),'YYYY-MM-DD"T"HH24:MI:SS.US')||'+00:00')::text||
      ',"source_ref":'||to_jsonb(c.source_ref)::text||'}','UTF8'),'sha256'),'hex') INTO source_hash
    FROM agent_wakeup_commitments c WHERE c.tenant_id=NEW.tenant_id AND c.commitment_id=wake_row.source_id;
  END IF;
  expected_hash:=encode(digest(convert_to('{"business_date":'||COALESCE(to_jsonb(NEW.business_date::text)::text,'null')||
    ',"case_id":'||to_jsonb(NEW.case_id::text)::text||',"review_hash":'||COALESCE(to_jsonb(review_hash)::text,'null')||
    ',"snapshot_id":'||COALESCE(to_jsonb(NEW.accepted_snapshot_id::text)::text,'null')||
    ',"source_hash":'||to_jsonb(source_hash)::text||'}','UTF8'),'sha256'),'hex');
  IF source_hash IS NULL OR NEW.source_payload_sha256 IS DISTINCT FROM source_hash
    OR wake_row.source_sha256 IS DISTINCT FROM expected_hash THEN
    RAISE EXCEPTION 'operational source hash differs from canonical input' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_case_run_binding BEFORE INSERT ON agent_manager_case_run_bindings
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_case_run_binding();
CREATE OR REPLACE FUNCTION app.require_operational_wake_bundle()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_manager_case_run_bindings b WHERE b.tenant_id=NEW.tenant_id
    AND b.run_id=NEW.run_id AND b.case_id=NEW.subject_id AND b.store_id=NEW.store_id) THEN
    RAISE EXCEPTION 'operational wake needs its atomic Case/source binding' USING ERRCODE='23503';
  END IF;
  IF NEW.kind='scheduled' AND NOT EXISTS(SELECT 1 FROM agent_wakeup_claims k
    WHERE k.tenant_id=NEW.tenant_id AND k.commitment_id=NEW.source_id
      AND k.run_id=NEW.run_id AND k.status IN ('linked','done')) THEN
    RAISE EXCEPTION 'operational scheduled wake needs its atomic exact claim link' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER operational_wake_atomic_bundle AFTER INSERT ON agent_manager_wakeups
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.kind<>'message')
  EXECUTE FUNCTION app.require_operational_wake_bundle();

REVOKE ALL ON FUNCTION app.manager_agent_operational_target(uuid,uuid),
  app.manager_agent_receipt_matches_case(uuid,uuid,uuid),
  app.manager_agent_deadline_owner(uuid,uuid),app.manager_agent_receipt_targets(uuid,uuid),
  app.require_operational_manager_wakeup(),app.require_manager_case_run_binding(),
  app.require_operational_wake_bundle(),app.require_manager_deadline_source() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.manager_agent_operational_target(uuid,uuid),
  app.manager_agent_receipt_matches_case(uuid,uuid,uuid),
  app.manager_agent_deadline_owner(uuid,uuid),app.manager_agent_receipt_targets(uuid,uuid),
  app.require_operational_manager_wakeup(),app.require_manager_case_run_binding(),
  app.require_operational_wake_bundle(),app.require_manager_deadline_source() TO app;
