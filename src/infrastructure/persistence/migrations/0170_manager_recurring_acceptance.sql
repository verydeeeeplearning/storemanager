-- PLAN68: exact human-reviewed finite responsibility acceptance. This owner
-- registers a real ledger promise; raw app SQL still cannot activate a parent.
CREATE TABLE agent_accepted_responsibility_snapshots (
  tenant_id uuid NOT NULL REFERENCES tenants,
  snapshot_id uuid NOT NULL,
  store_id uuid NOT NULL,
  accepted_by uuid NOT NULL,
  command_receipt_id uuid NOT NULL,
  intent_id uuid NOT NULL,
  draft_version integer NOT NULL CHECK(draft_version>0),
  item_index integer NOT NULL CHECK(item_index BETWEEN 0 AND 19),
  source_message_tombstone_id uuid NOT NULL,
  review_hash text NOT NULL CHECK(review_hash ~ '^[0-9a-f]{64}$'),
  initial_decision_id uuid NOT NULL,
  producer_run_id uuid NOT NULL,
  producer_run_version integer NOT NULL CHECK(producer_run_version>0),
  responsibility_id uuid NOT NULL,
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<65536),
  accepted_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>accepted_at AND expires_at<=accepted_at+interval '31536000 seconds'),
  retention_policy_ref text NOT NULL CHECK(length(btrim(retention_policy_ref)) BETWEEN 1 AND 512),
  PRIMARY KEY(tenant_id,snapshot_id),
  UNIQUE(tenant_id,intent_id,draft_version),
  UNIQUE(tenant_id,responsibility_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,accepted_by) REFERENCES users(tenant_id,id),
  FOREIGN KEY(tenant_id,command_receipt_id) REFERENCES agent_intent_commands DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY(tenant_id,responsibility_id) REFERENCES agent_responsibilities DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY(tenant_id,producer_run_id) REFERENCES graph_runs(tenant_id,run_id),
  CHECK(COALESCE(payload->>'snapshot_id'=snapshot_id::text
    AND payload->'scope'->>'tenant_id'=tenant_id::text AND payload->'scope'->>'store_id'=store_id::text
    AND payload->>'accepted_by'=accepted_by::text AND payload->>'command_receipt_id'=command_receipt_id::text
    AND payload->>'intent_id'=intent_id::text AND (payload->>'draft_version')::integer=draft_version
    AND (payload->>'item_index')::integer=item_index
    AND payload->>'source_message_tombstone_id'=source_message_tombstone_id::text
    AND payload->>'review_hash'=review_hash AND payload->>'initial_decision_id'=initial_decision_id::text
    AND payload->>'producer_run_id'=producer_run_id::text AND (payload->>'producer_run_version')::integer=producer_run_version
    AND payload->>'responsibility_id'=responsibility_id::text
    AND (payload->>'accepted_at')::timestamptz=accepted_at
    AND (payload->>'expires_at')::timestamptz=expires_at AND payload->>'retention_policy_ref'=retention_policy_ref
    AND payload->'reviewed_payload'->>'kind'='responsibility'
    AND (payload->'reviewed_payload'->>'schema_version')::integer=3
    AND app.manager_recurring_schedule_valid(payload->'reviewed_payload'->'schedule')
    AND accepted_at<(payload->'reviewed_payload'->'schedule'->>'ends_at')::timestamptz
    AND expires_at>=(payload->'reviewed_payload'->'schedule'->>'ends_at')::timestamptz,false))
);
CREATE TABLE agent_accepted_responsibility_links (
  tenant_id uuid NOT NULL,
  command_receipt_id uuid NOT NULL,
  outcome_index integer NOT NULL CHECK(outcome_index BETWEEN 0 AND 19),
  snapshot_id uuid NOT NULL,
  responsibility_id uuid NOT NULL,
  decision_id uuid NOT NULL,
  PRIMARY KEY(tenant_id,command_receipt_id,outcome_index),
  FOREIGN KEY(tenant_id,command_receipt_id) REFERENCES agent_intent_commands DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY(tenant_id,snapshot_id) REFERENCES agent_accepted_responsibility_snapshots,
  FOREIGN KEY(tenant_id,responsibility_id) REFERENCES agent_responsibilities,
  FOREIGN KEY(tenant_id,decision_id) REFERENCES agent_action_decisions
);
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['agent_accepted_responsibility_snapshots','agent_accepted_responsibility_links'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
    EXECUTE format('CREATE TRIGGER accepted_responsibility_immutable BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation()',t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,app,authenticated',t);
    EXECUTE format('GRANT SELECT ON %I TO app',t);
  END LOOP;
END $$;
GRANT INSERT ON agent_accepted_responsibility_snapshots TO manager_decision_writer;
GRANT INSERT ON agent_accepted_responsibility_links TO app;
CREATE POLICY accepted_responsibility_owner_service ON agent_accepted_responsibility_snapshots FOR SELECT TO app
  USING(expires_at>statement_timestamp() AND app.manager_repository_scope_allowed(tenant_id,store_id)
    AND (accepted_by::text=app.current_actor_id() OR current_setting('app.manager_principal_kind',true)='service'));
CREATE POLICY accepted_responsibility_writer ON agent_accepted_responsibility_snapshots FOR INSERT TO manager_decision_writer
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id) AND accepted_by::text=app.current_actor_id());
CREATE POLICY accepted_responsibility_link_owner ON agent_accepted_responsibility_links FOR ALL TO app
  USING(EXISTS(SELECT 1 FROM agent_intent_commands c WHERE c.tenant_id=agent_accepted_responsibility_links.tenant_id
    AND c.command_receipt_id=agent_accepted_responsibility_links.command_receipt_id))
  WITH CHECK(EXISTS(SELECT 1 FROM agent_accepted_responsibility_snapshots s
    WHERE s.tenant_id=agent_accepted_responsibility_links.tenant_id
      AND s.snapshot_id=agent_accepted_responsibility_links.snapshot_id
      AND s.responsibility_id=agent_accepted_responsibility_links.responsibility_id));

ALTER TABLE agent_responsibilities ADD COLUMN accepted_snapshot_id uuid GENERATED ALWAYS AS
  (NULLIF(replace(payload->>'acceptance_ref','accepted-responsibility:',''),'')::uuid) STORED;
ALTER TABLE agent_responsibilities ADD CONSTRAINT accepted_responsibility_snapshot_fk
  FOREIGN KEY(tenant_id,accepted_snapshot_id) REFERENCES agent_accepted_responsibility_snapshots DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE agent_responsibilities ALTER COLUMN policy_id DROP NOT NULL;
ALTER TABLE agent_responsibilities DROP CONSTRAINT agent_responsibilities_state_check;
ALTER TABLE agent_responsibilities DROP CONSTRAINT agent_responsibilities_check2;
ALTER TABLE agent_responsibilities DROP CONSTRAINT agent_responsibilities_check3;
ALTER TABLE agent_responsibilities DROP CONSTRAINT agent_responsibilities_payload_check1;
ALTER TABLE agent_responsibilities ADD CONSTRAINT responsibility_owner_states CHECK(
  (state='PROPOSED' AND version=1 AND stop_epoch=0 AND accepted_snapshot_id IS NULL)
  OR (state='STOP_REQUESTED' AND version=2 AND stop_epoch=1 AND accepted_snapshot_id IS NULL)
  OR (state IN ('ACTIVE','SCHEDULED') AND version=1 AND stop_epoch=0 AND accepted_snapshot_id IS NOT NULL));
ALTER TABLE agent_responsibilities ADD CONSTRAINT responsibility_payload_binding CHECK(COALESCE(
  payload->>'responsibility_id'=responsibility_id::text
  AND payload->'scope'->>'tenant_id'=tenant_id::text
  AND (payload->'scope'->>'store_id') IS NOT DISTINCT FROM store_id::text
  AND payload->>'state'=state AND (payload->>'version')::integer=version
  AND (payload->>'stop_epoch')::integer=stop_epoch
  AND ((policy_id IS NOT NULL AND payload->'policy'->>'policy_ref'='delegation-policy:'||policy_id::text)
    OR (accepted_snapshot_id IS NOT NULL AND policy_id IS NULL
      AND payload->'policy'->>'policy_ref'='delegation-policy:server-conservative-default'))
  AND (payload->'policy'->>'version')::integer=policy_version
  AND payload->'policy'->>'content_hash'=policy_hash
  AND (payload->>'created_at')::timestamptz=created_at
  AND (payload->>'updated_at')::timestamptz=updated_at,false));
ALTER TABLE agent_responsibilities ADD CONSTRAINT responsibility_authority_binding CHECK(COALESCE(
  payload ?& ARRAY['acceptance_ref','wakeup_ref','control_ref','completion_ref']
  AND payload->>'control_ref' IS NULL AND payload->>'completion_ref' IS NULL
  AND ((accepted_snapshot_id IS NULL AND policy_id IS NOT NULL
    AND payload->>'acceptance_ref' IS NULL AND payload->>'wakeup_ref' IS NULL)
    OR (accepted_snapshot_id IS NOT NULL AND store_id IS NOT NULL
      AND payload->>'acceptance_ref'='accepted-responsibility:'||accepted_snapshot_id::text
      AND payload->>'wakeup_ref' ~ '^wakeup:[0-9a-f-]{36}$'
      AND payload->>'recurring'='true'
      AND (payload->>'ends_at')::timestamptz>(payload->>'starts_at')::timestamptz
      AND expires_at>=(payload->>'ends_at')::timestamptz
      AND ((state='SCHEDULED' AND updated_at<(payload->>'starts_at')::timestamptz)
        OR (state='ACTIVE' AND updated_at>=(payload->>'starts_at')::timestamptz
          AND updated_at<(payload->>'ends_at')::timestamptz)))),false));
CREATE POLICY manager_responsibility_accepted_writer ON agent_responsibilities FOR INSERT TO manager_decision_writer
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id)
    AND state IN ('ACTIVE','SCHEDULED') AND version=1 AND stop_epoch=0
    AND recorded_by=app.current_actor_id() AND recorded_by_kind='human'
    AND updated_at<=statement_timestamp() AND expires_at>statement_timestamp());

ALTER TABLE agent_wakeup_commitments DROP CONSTRAINT agent_wakeup_commitments_purpose_check;
ALTER TABLE agent_wakeup_commitments ADD CONSTRAINT agent_wakeup_commitments_purpose_check
  CHECK(purpose IN ('case_monitoring_recheck','case_reassessment','responsibility_round'));

CREATE OR REPLACE FUNCTION app.manager_responsibility_acceptance_lookup(p_tenant uuid,p_intent uuid,p_version integer)
RETURNS TABLE(snapshot_id uuid,store_id uuid) LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$ BEGIN
  RETURN QUERY SELECT s.snapshot_id,s.store_id FROM agent_accepted_responsibility_snapshots s
    WHERE s.tenant_id=p_tenant AND s.intent_id=p_intent AND s.draft_version=p_version
      AND s.accepted_by::text=app.current_actor_id() AND s.expires_at>statement_timestamp()
      AND app.manager_conversation_member(s.tenant_id,s.store_id);
END $$;
CREATE OR REPLACE FUNCTION app.manager_responsibility_handoff_metadata(p_tenant uuid,p_snapshot uuid,p_parent uuid)
RETURNS TABLE(snapshot_id uuid,store_id uuid,accepted_by uuid,intent_id uuid,review_hash text,
  initial_decision_id uuid,producer_run_id uuid,producer_run_version integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$ BEGIN
  RETURN QUERY SELECT s.snapshot_id,s.store_id,s.accepted_by,s.intent_id,s.review_hash,
    s.initial_decision_id,s.producer_run_id,s.producer_run_version
    FROM agent_accepted_responsibility_snapshots s WHERE s.tenant_id=p_tenant
      AND s.snapshot_id=p_snapshot AND s.responsibility_id=p_parent
      AND s.expires_at>statement_timestamp() AND app.manager_repository_scope_allowed(s.tenant_id,s.store_id)
      AND (s.accepted_by::text=app.current_actor_id() OR current_setting('app.manager_principal_kind',true)='service');
END $$;

CREATE OR REPLACE FUNCTION app.append_accepted_manager_responsibility(p_body jsonb,p_proof text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE p jsonb:=p_body->'payload'; r jsonb:=p_body->'responsibility'; w jsonb:=p_body->'wakeup';
  initial agent_action_decisions; policy_uuid uuid;
BEGIN
  PERFORM app.require_manager_decision_proof('accept_responsibility',p_body,p_proof);
  IF current_setting('app.manager_principal_kind',true)<>'human' OR p->>'accepted_by'<>app.current_actor_id()
    OR NOT EXISTS(SELECT 1 FROM agent_intent_drafts i JOIN agent_intent_revisions rev
      ON rev.tenant_id=i.tenant_id AND rev.intent_id=i.intent_id AND rev.draft_version=i.current_version
      WHERE i.tenant_id=(p->'scope'->>'tenant_id')::uuid AND i.intent_id=(p->>'intent_id')::uuid
        AND i.current_version=(p->>'draft_version')::integer AND rev.preview_hash=p->>'review_hash'
        AND i.owner_actor_id::text=app.current_actor_id() AND i.item_index=(p->>'item_index')::integer
        AND i.source_message_id::text=p->>'source_message_tombstone_id'
        AND rev.payload->'payload'=p->'reviewed_payload'
        AND rev.payload->'payload'->>'kind'='responsibility'
        AND (rev.payload->'payload'->>'schema_version')::integer=3
        AND app.manager_recurring_schedule_valid(rev.payload->'payload'->'schedule')
        AND rev.payload->'payload'->'ambiguity_codes'='[]'::jsonb)
    OR r->'scope' IS DISTINCT FROM p->'scope' OR w->>'tenant_id' IS DISTINCT FROM p->'scope'->>'tenant_id'
    OR w->>'store_id' IS DISTINCT FROM p->'scope'->>'store_id'
    OR r->>'responsibility_id' IS DISTINCT FROM p->>'responsibility_id'
    OR r->'policy' IS DISTINCT FROM p->'reviewed_payload'->'policy'
    OR r->>'starts_at' IS DISTINCT FROM p->'reviewed_payload'->'schedule'->>'starts_at'
    OR r->>'ends_at' IS DISTINCT FROM p->'reviewed_payload'->'schedule'->>'ends_at'
    OR r->>'acceptance_ref' IS DISTINCT FROM 'accepted-responsibility:'||(p->>'snapshot_id')
    OR r->>'wakeup_ref' IS DISTINCT FROM 'wakeup:'||(w->>'commitment_id')
    OR w->>'subject_id' IS DISTINCT FROM r->>'responsibility_id'
    OR w->>'subject_kind' IS DISTINCT FROM 'responsibility' OR w->>'purpose' IS DISTINCT FROM 'responsibility_round'
    OR w->>'created_by' IS DISTINCT FROM app.current_actor_id()
    OR w->>'created_at' IS DISTINCT FROM p->>'accepted_at'
    OR (w->>'due_at')::timestamptz IS DISTINCT FROM GREATEST((r->>'starts_at')::timestamptz,
      (p->>'accepted_at')::timestamptz+interval '1 microsecond')
    OR (w->>'recurrence_seconds')::integer IS DISTINCT FROM (p->'reviewed_payload'->'schedule'->>'recurrence_seconds')::integer THEN
    RAISE EXCEPTION 'accepted responsibility requires exact private review and registered finite terms' USING ERRCODE='42501';
  END IF;
  SELECT * INTO initial FROM agent_action_decisions WHERE tenant_id=(p->'scope'->>'tenant_id')::uuid
    AND decision_id=(p->>'initial_decision_id')::uuid;
  IF initial.subject_kind IS DISTINCT FROM 'intent_draft' OR initial.subject_id::text IS DISTINCT FROM p->>'intent_id'
    OR initial.subject_version IS DISTINCT FROM (p->>'draft_version')::integer
    OR initial.producer_run_id::text IS DISTINCT FROM p->>'producer_run_id'
    OR initial.producer_run_version IS DISTINCT FROM (p->>'producer_run_version')::integer
    OR initial.store_id::text IS DISTINCT FROM p->'scope'->>'store_id' THEN
    RAISE EXCEPTION 'accepted responsibility initial provenance differs' USING ERRCODE='23503';
  END IF;
  IF r->'policy'->>'policy_ref'<>'delegation-policy:server-conservative-default' THEN
    policy_uuid:=replace(r->'policy'->>'policy_ref','delegation-policy:','')::uuid;
    PERFORM app.require_current_manager_policy((p->'scope'->>'tenant_id')::uuid,
      (p->'scope'->>'store_id')::uuid,policy_uuid,(r->'policy'->>'version')::integer,r->'policy'->>'content_hash');
  END IF;
  INSERT INTO agent_accepted_responsibility_snapshots(tenant_id,snapshot_id,store_id,accepted_by,command_receipt_id,intent_id,
    draft_version,item_index,source_message_tombstone_id,review_hash,initial_decision_id,producer_run_id,
    producer_run_version,responsibility_id,payload,accepted_at,expires_at,retention_policy_ref)
  VALUES((p->'scope'->>'tenant_id')::uuid,(p->>'snapshot_id')::uuid,(p->'scope'->>'store_id')::uuid,
    (p->>'accepted_by')::uuid,(p->>'command_receipt_id')::uuid,(p->>'intent_id')::uuid,(p->>'draft_version')::integer,
    (p->>'item_index')::integer,(p->>'source_message_tombstone_id')::uuid,p->>'review_hash',(p->>'initial_decision_id')::uuid,
    (p->>'producer_run_id')::uuid,(p->>'producer_run_version')::integer,(p->>'responsibility_id')::uuid,p,
    (p->>'accepted_at')::timestamptz,(p->>'expires_at')::timestamptz,p->>'retention_policy_ref');
  INSERT INTO agent_responsibilities(tenant_id,store_id,responsibility_id,state,version,stop_epoch,policy_id,
    policy_version,policy_hash,payload,created_at,updated_at,retention_policy_ref,expires_at)
  VALUES((p->'scope'->>'tenant_id')::uuid,(p->'scope'->>'store_id')::uuid,(p->>'responsibility_id')::uuid,
    r->>'state',(r->>'version')::integer,(r->>'stop_epoch')::integer,policy_uuid,
    (r->'policy'->>'version')::integer,r->'policy'->>'content_hash',r,
    (r->>'created_at')::timestamptz,(r->>'updated_at')::timestamptz,p->>'retention_policy_ref',(p->>'expires_at')::timestamptz);
  INSERT INTO agent_wakeup_commitments(tenant_id,commitment_id,subject_kind,subject_id,store_id,purpose,due_at,
    recurrence_seconds,status,version,supersedes_id,source_ref,reason_code,created_by,created_at,closed_at)
  VALUES((w->>'tenant_id')::uuid,(w->>'commitment_id')::uuid,w->>'subject_kind',(w->>'subject_id')::uuid,
    (w->>'store_id')::uuid,w->>'purpose',(w->>'due_at')::timestamptz,(w->>'recurrence_seconds')::integer,
    w->>'status',(w->>'version')::integer,NULL,w->>'source_ref',w->>'reason_code',w->>'created_by',(w->>'created_at')::timestamptz,NULL);
  INSERT INTO agent_responsibility_commands(tenant_id,store_id,principal_kind,principal_id,operation,idempotency_key,
    request_hash,responsibility_id,result_version,event_id,snapshot,expires_at)
  VALUES((p->'scope'->>'tenant_id')::uuid,(p->'scope'->>'store_id')::uuid,'human',app.current_actor_id(),'create',
    'accepted-responsibility:'||(p->>'snapshot_id'),p->>'review_hash',(p->>'responsibility_id')::uuid,1,
    (p_body->>'event_id')::uuid,r,(p->>'expires_at')::timestamptz);
  RETURN p;
END $$;

ALTER TABLE agent_action_decisions ADD COLUMN responsibility_handoff_ref uuid GENERATED ALWAYS AS
  (NULLIF(payload->>'responsibility_handoff_ref','')::uuid) STORED;
ALTER TABLE agent_action_decisions ADD CONSTRAINT accepted_responsibility_decision_fk
  FOREIGN KEY(tenant_id,responsibility_handoff_ref) REFERENCES agent_accepted_responsibility_snapshots;
DROP TRIGGER manager_decision_binding ON agent_action_decisions;
CREATE TRIGGER manager_decision_binding BEFORE INSERT ON agent_action_decisions
  FOR EACH ROW WHEN((NEW.payload->>'producer_handoff_ref') IS NULL
    AND (NEW.payload->>'responsibility_handoff_ref') IS NULL)
  EXECUTE FUNCTION app.validate_manager_decision_binding();
CREATE OR REPLACE FUNCTION app.validate_responsibility_decision_handoff()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_accepted_responsibility_snapshots s
    JOIN agent_responsibilities r ON r.tenant_id=s.tenant_id AND r.responsibility_id=s.responsibility_id
    JOIN agent_wakeup_commitments w ON w.tenant_id=r.tenant_id
      AND 'wakeup:'||w.commitment_id::text=r.payload->>'wakeup_ref'
    JOIN graph_runs g ON g.tenant_id=s.tenant_id AND g.run_id=s.producer_run_id
    JOIN agent_manager_events e ON e.tenant_id=NEW.tenant_id AND e.event_id=NEW.event_id
    WHERE s.tenant_id=NEW.tenant_id AND s.snapshot_id=NULLIF(NEW.payload->>'responsibility_handoff_ref','')::uuid
      AND NEW.subject_kind='responsibility' AND NEW.subject_id=r.responsibility_id AND NEW.store_id=r.store_id
      AND NEW.subject_version=r.version AND NEW.stop_epoch=r.stop_epoch
      AND NEW.producer_run_id=s.producer_run_id AND NEW.producer_run_version=s.producer_run_version
      AND NEW.producer_handoff_ref IS NULL AND NEW.payload->>'supersedes_decision_id'=s.initial_decision_id::text
      AND NEW.payload->>'action_kind'='recheck' AND (NEW.payload->>'next_check_at')::timestamptz=w.due_at
      AND NEW.payload->'policy'=s.payload->'reviewed_payload'->'policy'
      AND NEW.payload->>'compiled_authorization_digest'=s.payload->'reviewed_payload'->>'compiled_authorization_digest'
      AND g.capability='mgr01' AND g.snapshot_schema_version=4 AND g.stop_requested_at IS NULL
      AND ((g.status IN ('created','context_loading','planning','running','resuming') AND g.run_version=s.producer_run_version
        AND g.lease_owner IS NOT NULL AND g.lease_expires_at>clock_timestamp())
        OR (g.status='completed' AND g.termination_reason='completed' AND g.lease_owner IS NULL
          AND g.lease_expires_at IS NULL AND g.run_version>=s.producer_run_version))
      AND g.runtime_identity->'authority_context'->>'manager_subject_kind'='intent_draft'
      AND g.runtime_identity->'authority_context'->>'manager_subject_id'=s.intent_id::text
      AND g.runtime_identity->'authority_context'->>'manager_draft_preview_hash'=s.review_hash
      AND g.runtime_identity->>'actor_id'=s.accepted_by::text
      AND e.store_id=NEW.store_id AND e.event_type='decision.accepted'
      AND e.aggregate_ref='decision:'||NEW.decision_id::text AND e.aggregate_version=NEW.decision_version
      AND e.payload_ref='decision:'||NEW.decision_id::text AND e.payload_hash=NEW.payload_hash
      AND e.policy_ref=NEW.payload->'policy'->>'policy_ref'
      AND e.occurred_at=(NEW.payload->>'created_at')::timestamptz
      AND e.actor_ref=app.current_actor_id() AND e.recorded_by=app.current_actor_id()
      AND e.recorded_by_kind='human' AND e.actor_kind='product_user') THEN
    RAISE EXCEPTION 'accepted parent decision requires its exact operational review, wakeup and audit' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER responsibility_decision_handoff BEFORE INSERT ON agent_action_decisions
  FOR EACH ROW WHEN(NULLIF(NEW.payload->>'responsibility_handoff_ref','')::uuid IS NOT NULL)
  EXECUTE FUNCTION app.validate_responsibility_decision_handoff();

REVOKE ALL ON FUNCTION app.manager_responsibility_acceptance_lookup(uuid,uuid,integer),
  app.manager_responsibility_handoff_metadata(uuid,uuid,uuid),
  app.append_accepted_manager_responsibility(jsonb,text),app.validate_responsibility_decision_handoff() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_responsibility_acceptance_lookup(uuid,uuid,integer),
  app.manager_responsibility_handoff_metadata(uuid,uuid,uuid),
  app.append_accepted_manager_responsibility(jsonb,text),app.validate_responsibility_decision_handoff() TO app;
GRANT CREATE ON SCHEMA app TO manager_decision_writer;
ALTER FUNCTION app.manager_responsibility_acceptance_lookup(uuid,uuid,integer) OWNER TO manager_decision_writer;
ALTER FUNCTION app.manager_responsibility_handoff_metadata(uuid,uuid,uuid) OWNER TO manager_decision_writer;
ALTER FUNCTION app.append_accepted_manager_responsibility(jsonb,text) OWNER TO manager_decision_writer;
REVOKE CREATE ON SCHEMA app FROM manager_decision_writer;

CREATE OR REPLACE FUNCTION app.require_wakeup_commitment_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.status<>'active' OR NEW.version<>1 OR NEW.closed_at IS NOT NULL THEN
    RAISE EXCEPTION 'a wakeup commitment starts active at version 1' USING ERRCODE='42501';
  END IF;
  IF NEW.subject_kind='responsibility' THEN
    IF current_user<>'manager_decision_writer' OR NEW.purpose<>'responsibility_round'
      OR NEW.supersedes_id IS NOT NULL OR NOT EXISTS(
        SELECT 1 FROM agent_responsibilities r JOIN agent_accepted_responsibility_snapshots s
          ON s.tenant_id=r.tenant_id AND s.snapshot_id=r.accepted_snapshot_id
        WHERE r.tenant_id=NEW.tenant_id AND r.responsibility_id=NEW.subject_id
          AND r.store_id=NEW.store_id AND r.state IN ('ACTIVE','SCHEDULED') AND r.stop_epoch=0
          AND r.payload->>'wakeup_ref'='wakeup:'||NEW.commitment_id::text
          AND NEW.recurrence_seconds=(s.payload->'reviewed_payload'->'schedule'->>'recurrence_seconds')::integer
          AND NEW.due_at<(r.payload->>'ends_at')::timestamptz AND NEW.created_by=s.accepted_by::text) THEN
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

CREATE OR REPLACE FUNCTION app.require_responsibility_command_audit()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.accepted_snapshot_id IS NOT NULL THEN
    IF TG_OP<>'INSERT' OR NOT EXISTS(SELECT 1 FROM agent_accepted_responsibility_snapshots s
      JOIN agent_wakeup_commitments w ON w.tenant_id=s.tenant_id AND w.subject_id=s.responsibility_id
      JOIN agent_responsibility_commands c ON c.tenant_id=s.tenant_id AND c.responsibility_id=s.responsibility_id
      JOIN agent_manager_events e ON e.tenant_id=c.tenant_id AND e.event_id=c.event_id
      WHERE s.tenant_id=NEW.tenant_id AND s.snapshot_id=NEW.accepted_snapshot_id
        AND s.responsibility_id=NEW.responsibility_id AND s.store_id=NEW.store_id
        AND s.accepted_by::text=app.current_actor_id() AND s.expires_at=NEW.expires_at
        AND NEW.payload->'policy'=s.payload->'reviewed_payload'->'policy'
        AND w.subject_kind='responsibility' AND w.purpose='responsibility_round' AND w.status='active'
        AND NEW.payload->>'wakeup_ref'='wakeup:'||w.commitment_id::text
        AND c.result_version=NEW.version AND c.snapshot=NEW.payload AND c.operation='create'
        AND c.principal_id=app.current_actor_id() AND c.principal_kind='human'
        AND e.store_id=NEW.store_id AND e.event_type='responsibility.accepted'
        AND e.aggregate_ref='responsibility:'||NEW.responsibility_id::text AND e.aggregate_version=1
        AND e.payload_ref='responsibility:'||NEW.responsibility_id::text||':v1'
        AND e.policy_ref=NEW.payload->'policy'->>'policy_ref' AND e.occurred_at=NEW.updated_at
        AND e.actor_ref=app.current_actor_id() AND e.recorded_by=app.current_actor_id()
        AND e.recorded_by_kind='human' AND e.actor_kind='product_user') THEN
      RAISE EXCEPTION 'accepted parent requires atomic exact snapshot, wakeup, command and audit' USING ERRCODE='23503';
    END IF;
    RETURN NULL;
  END IF;
  IF TG_OP='INSERT' THEN
    PERFORM app.require_current_manager_policy(
      NEW.tenant_id,NEW.store_id,NEW.policy_id,NEW.policy_version,NEW.policy_hash);
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_responsibility_commands c JOIN agent_manager_events e
      ON e.tenant_id=c.tenant_id AND e.event_id=c.event_id
      WHERE c.tenant_id=NEW.tenant_id AND c.responsibility_id=NEW.responsibility_id
        AND c.result_version=NEW.version AND c.snapshot=NEW.payload
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.principal_id=app.current_actor_id()
        AND c.principal_kind=current_setting('app.manager_principal_kind',true)
        AND c.operation=CASE WHEN TG_OP='INSERT' THEN 'create' ELSE 'transition' END
        AND e.store_id IS NOT DISTINCT FROM NEW.store_id
        AND e.aggregate_ref='responsibility:'||NEW.responsibility_id::text
        AND e.aggregate_version=NEW.version
        AND e.payload_ref='responsibility:'||NEW.responsibility_id::text||':v'||NEW.version::text
        AND e.policy_ref='delegation-policy:'||NEW.policy_id::text
        AND e.occurred_at=NEW.updated_at
        AND e.event_type=CASE WHEN NEW.state='PROPOSED' THEN 'responsibility.revised'
                             ELSE 'responsibility.stop_requested' END
        AND e.actor_ref=c.principal_id
        AND e.actor_kind=CASE WHEN c.principal_kind='human' THEN 'product_user'
                             ELSE 'platform_service' END
        AND e.recorded_by=c.principal_id AND e.recorded_by_kind=c.principal_kind) THEN
    RAISE EXCEPTION 'responsibility change requires its atomic command and audit'
      USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION app.validate_manager_business_capability_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
DECLARE feature text; business text; expected text; required_business text;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM graph_runs g WHERE g.tenant_id=NEW.tenant_id
      AND g.run_id=NEW.producer_run_id AND g.capability=NEW.payload->>'capability_ref') THEN
    RAISE EXCEPTION 'decision runtime capability differs from its producer' USING ERRCODE='23503';
  END IF;
  IF NEW.payload->>'capability_ref'<>'mgr01' THEN RETURN NEW; END IF;
  business:=NEW.payload->>'business_capability_ref';
  IF NEW.subject_kind='intent_draft' THEN
    SELECT r.payload->'payload'->>'feature_id',r.payload->'payload'->>'capability_ref'
      INTO feature,expected FROM agent_intent_revisions r WHERE r.tenant_id=NEW.tenant_id
      AND r.intent_id=NEW.subject_id AND r.draft_version=NEW.subject_version;
  ELSIF NEW.subject_kind='case' THEN
    SELECT c.feature_id,c.primary_capability_id INTO feature,expected FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id;
  ELSIF NEW.subject_kind='responsibility' AND NULLIF(NEW.payload->>'responsibility_handoff_ref','')::uuid IS NOT NULL THEN
    SELECT s.payload->'reviewed_payload'->>'feature_id',s.payload->'reviewed_payload'->>'capability_ref'
      INTO feature,expected FROM agent_accepted_responsibility_snapshots s
      WHERE s.tenant_id=NEW.tenant_id AND s.snapshot_id=NULLIF(NEW.payload->>'responsibility_handoff_ref','')::uuid
        AND s.responsibility_id=NEW.subject_id;
  ELSE
    RAISE EXCEPTION 'manager responsibility business binding is not assembled' USING ERRCODE='42501';
  END IF;
  required_business:=CASE feature WHEN 'F03' THEN 'peo01' WHEN 'F05' THEN 'mon02' WHEN 'F06' THEN 'mon03' END;
  IF business IS DISTINCT FROM expected OR business IS DISTINCT FROM required_business THEN
    RAISE EXCEPTION 'manager decision business owner differs from its subject' USING ERRCODE='23503';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM graph_runs g WHERE g.tenant_id=NEW.tenant_id
      AND g.run_id=NEW.producer_run_id
      AND g.runtime_identity->'authority_context'->>'manager_feature_id'=feature
      AND g.runtime_identity->'authority_context'->>'manager_stage'='plan'
      AND g.runtime_identity->'authority_context'->>'manager_instruction_ref'=
        (CASE feature WHEN 'F03' THEN 'manager.staffing.v1' WHEN 'F05' THEN 'manager.margin.v1'
          WHEN 'F06' THEN 'manager.grants.v1' END)
      AND g.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1') THEN
    RAISE EXCEPTION 'manager decision producer workload/profile differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app.require_accepted_intent_bundle()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE cmd uuid; receipt agent_intent_commands; outcome jsonb; idx integer; BEGIN
  cmd:=NEW.command_receipt_id;
  SELECT * INTO receipt FROM agent_intent_commands r
    WHERE r.tenant_id=NEW.tenant_id AND r.command_receipt_id=cmd;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'accepted work requires its command receipt' USING ERRCODE='23503';
  END IF;
  IF NOT COALESCE(receipt.response->>'command_receipt_id'=cmd::text
      AND receipt.response->>'tenant_id'=receipt.tenant_id::text
      AND receipt.response->>'actor_id'=receipt.actor_id::text
      AND receipt.response->>'idempotency_key'=receipt.idempotency_key
      AND receipt.response->>'request_hash'=receipt.request_hash
      AND (receipt.response->>'created_at')::timestamptz=receipt.created_at
      AND jsonb_typeof(receipt.response->'outcomes')='array',false)
      OR jsonb_array_length(receipt.response->'outcomes') NOT BETWEEN 1 AND 20 THEN
    RAISE EXCEPTION 'command response differs from its canonical receipt' USING ERRCODE='23503';
  END IF;
  FOR outcome,idx IN SELECT item.value,(item.ordinality-1)::integer
      FROM jsonb_array_elements(receipt.response->'outcomes') WITH ORDINALITY item LOOP
    IF outcome->>'status'='accepted' THEN
      IF outcome->>'responsibility_id' IS NOT NULL THEN
        IF outcome->>'case_id' IS NOT NULL OR outcome->>'reason_code' IS NOT NULL
          OR NOT EXISTS(SELECT 1 FROM agent_accepted_responsibility_links l
            JOIN agent_accepted_responsibility_snapshots s ON s.tenant_id=l.tenant_id AND s.snapshot_id=l.snapshot_id
            JOIN agent_action_decisions d ON d.tenant_id=l.tenant_id AND d.decision_id=l.decision_id
            WHERE l.tenant_id=receipt.tenant_id AND l.command_receipt_id=cmd AND l.outcome_index=idx
              AND l.snapshot_id::text=outcome->>'snapshot_id' AND l.responsibility_id::text=outcome->>'responsibility_id'
              AND l.decision_id::text=outcome->>'decision_id' AND s.responsibility_id=l.responsibility_id
              AND s.accepted_by=receipt.actor_id AND s.intent_id::text=outcome->>'intent_id'
              AND s.draft_version=(outcome->>'draft_version')::integer
              AND s.accepted_at=(outcome->>'accepted_at')::timestamptz
              AND d.subject_kind='responsibility' AND d.subject_id=l.responsibility_id
              AND d.responsibility_handoff_ref=s.snapshot_id
              AND (s.command_receipt_id=cmd OR EXISTS(SELECT 1 FROM agent_accepted_responsibility_links original
                WHERE original.tenant_id=s.tenant_id AND original.command_receipt_id=s.command_receipt_id
                  AND original.snapshot_id=s.snapshot_id AND original.responsibility_id=s.responsibility_id
                  AND original.decision_id=l.decision_id))) THEN
          RAISE EXCEPTION 'accepted parent response requires exact original operational link and decision' USING ERRCODE='23503';
        END IF;
      ELSE
      IF NOT EXISTS(SELECT 1 FROM agent_accepted_intent_links l
          JOIN agent_accepted_intent_snapshots s ON s.tenant_id=l.tenant_id AND s.snapshot_id=l.snapshot_id
          LEFT JOIN agent_action_decisions d ON d.tenant_id=l.tenant_id AND d.decision_id=l.decision_id
          LEFT JOIN agent_action_heads h ON h.tenant_id=d.tenant_id AND h.subject_kind=d.subject_kind AND h.subject_id=d.subject_id
          WHERE l.tenant_id=receipt.tenant_id AND l.command_receipt_id=cmd AND l.outcome_index=idx
            AND l.snapshot_id::text=outcome->>'snapshot_id' AND l.case_id::text=outcome->>'case_id'
            AND l.decision_id::text=outcome->>'decision_id' AND s.case_id=l.case_id
            AND s.accepted_by=receipt.actor_id AND s.intent_id::text=outcome->>'intent_id'
            AND s.draft_version=(outcome->>'draft_version')::integer
            AND s.accepted_at=(outcome->>'accepted_at')::timestamptz
            AND outcome->>'reason_code' IS NULL
            AND ((s.command_receipt_id=cmd AND d.subject_kind='case' AND d.subject_id=l.case_id
                AND d.producer_handoff_ref=s.snapshot_id AND h.decision_id=d.decision_id)
              OR (s.command_receipt_id<>cmd AND EXISTS(SELECT 1 FROM agent_accepted_intent_links original
                WHERE original.tenant_id=s.tenant_id AND original.command_receipt_id=s.command_receipt_id
                  AND original.snapshot_id=s.snapshot_id AND original.case_id=s.case_id
                  AND original.decision_id=l.decision_id)))) THEN
        RAISE EXCEPTION 'accepted response requires its exact work link and provenance' USING ERRCODE='23503';
      END IF;
      END IF;
    ELSIF outcome->>'status' IN ('needs_review','unsupported') THEN
      IF outcome->>'responsibility_id' IS NOT NULL OR outcome->>'snapshot_id' IS NOT NULL OR outcome->>'case_id' IS NOT NULL
          OR outcome->>'decision_id' IS NOT NULL OR outcome->>'accepted_at' IS NOT NULL
          OR NULLIF(btrim(outcome->>'reason_code'),'') IS NULL
          OR EXISTS(SELECT 1 FROM agent_accepted_intent_links l WHERE l.tenant_id=receipt.tenant_id
            AND l.command_receipt_id=cmd AND l.outcome_index=idx) THEN
        RAISE EXCEPTION 'nonaccepted response cannot claim work' USING ERRCODE='23503';
      END IF;
    ELSE
      RAISE EXCEPTION 'command outcome status is unsupported' USING ERRCODE='23503';
    END IF;
  END LOOP;
  IF EXISTS(SELECT 1 FROM agent_accepted_intent_links l WHERE l.tenant_id=receipt.tenant_id
        AND l.command_receipt_id=cmd AND l.outcome_index>=jsonb_array_length(receipt.response->'outcomes'))
      OR (SELECT count(DISTINCT value->>'intent_id') FROM jsonb_array_elements(receipt.response->'outcomes'))
        <>jsonb_array_length(receipt.response->'outcomes')
      OR EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s WHERE s.tenant_id=NEW.tenant_id AND s.command_receipt_id=cmd
        AND NOT EXISTS(SELECT 1 FROM agent_accepted_intent_links l WHERE l.tenant_id=s.tenant_id
          AND l.snapshot_id=s.snapshot_id AND l.command_receipt_id=cmd)) THEN
    RAISE EXCEPTION 'accepted work requires atomic receipt/snapshot/Case/selected decision' USING ERRCODE='23503';
  END IF;
  IF EXISTS(SELECT 1 FROM agent_accepted_responsibility_links l WHERE l.tenant_id=receipt.tenant_id
      AND l.command_receipt_id=cmd AND (l.outcome_index>=jsonb_array_length(receipt.response->'outcomes')
        OR receipt.response->'outcomes'->l.outcome_index->>'responsibility_id' IS NULL))
    OR EXISTS(SELECT 1 FROM agent_accepted_responsibility_snapshots s WHERE s.tenant_id=receipt.tenant_id
      AND s.command_receipt_id=cmd AND NOT EXISTS(SELECT 1 FROM agent_accepted_responsibility_links l
        WHERE l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id AND l.command_receipt_id=cmd)) THEN
    RAISE EXCEPTION 'parent acceptance requires its atomic original receipt and operational link' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER accepted_responsibility_snapshot_bundle AFTER INSERT ON agent_accepted_responsibility_snapshots
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_accepted_intent_bundle();
CREATE CONSTRAINT TRIGGER accepted_responsibility_link_bundle AFTER INSERT ON agent_accepted_responsibility_links
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_accepted_intent_bundle();
CREATE TRIGGER accepted_responsibility_family_current BEFORE INSERT ON agent_accepted_responsibility_snapshots
  FOR EACH ROW EXECUTE FUNCTION app.guard_intent_family_terminal();
