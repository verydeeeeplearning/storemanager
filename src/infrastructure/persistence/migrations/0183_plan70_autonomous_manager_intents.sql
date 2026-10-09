-- PLAN70 Phase5: source-run proposals and actual human-accepted goals/Case.
-- Existing legacy decisions and exact old validation functions remain intact.
CREATE TABLE agent_manager_intent_proposals (
  tenant_id uuid NOT NULL,
  producer_run_id uuid NOT NULL,
  tool_call_id text NOT NULL CHECK(length(btrim(tool_call_id)) BETWEEN 1 AND 200),
  conversation_id uuid NOT NULL,
  source_message_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  goal_id uuid,
  goal_title text,
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  intent_ids uuid[] NOT NULL CHECK(cardinality(intent_ids) BETWEEN 1 AND 20),
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  PRIMARY KEY(tenant_id,producer_run_id,tool_call_id),
  UNIQUE(tenant_id,goal_id),
  FOREIGN KEY(tenant_id,producer_run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id)
    REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,conversation_id,source_message_id)
    REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id),
  CHECK((goal_id IS NULL)=(goal_title IS NULL))
);
ALTER TABLE agent_intent_drafts
  ADD COLUMN producer_run_id uuid,
  ADD COLUMN producer_run_version integer,
  ADD COLUMN producer_lease_owner text,
  ADD COLUMN producer_tool_call_id text,
  ADD COLUMN goal_id uuid,
  ADD CONSTRAINT autonomous_intent_producer_fk FOREIGN KEY(tenant_id,producer_run_id,producer_tool_call_id)
    REFERENCES agent_manager_intent_proposals(tenant_id,producer_run_id,tool_call_id),
  ADD CONSTRAINT autonomous_intent_producer_shape CHECK(
    (producer_run_id IS NULL AND producer_run_version IS NULL AND producer_lease_owner IS NULL
      AND producer_tool_call_id IS NULL AND goal_id IS NULL) OR
    (producer_run_id IS NOT NULL AND producer_run_version>=0 AND producer_lease_owner IS NOT NULL
      AND producer_tool_call_id IS NOT NULL));

CREATE OR REPLACE FUNCTION app.require_autonomous_intent_source()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE producer uuid; source uuid; owner uuid; convo uuid; expiry timestamptz; v integer; worker text;
BEGIN
  producer:=NEW.producer_run_id; source:=NEW.source_message_id;
  owner:=NEW.owner_actor_id; convo:=NEW.conversation_id; expiry:=NEW.expires_at;
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id() OR owner::text IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_visible(NEW.tenant_id,convo) THEN
    RAISE EXCEPTION 'autonomous proposal requires its private current owner' USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='agent_intent_drafts' THEN
    v:=NEW.producer_run_version; worker:=NEW.producer_lease_owner;
    IF NEW.current_version<>1 OR NOT EXISTS(
      SELECT 1 FROM agent_manager_intent_proposals p WHERE p.tenant_id=NEW.tenant_id
        AND p.producer_run_id=producer AND p.tool_call_id=NEW.producer_tool_call_id
        AND p.source_message_id=source AND p.conversation_id=convo AND p.owner_actor_id=owner
        AND p.goal_id IS NOT DISTINCT FROM NEW.goal_id AND NEW.intent_id=ANY(p.intent_ids)
        AND NEW.expires_at=p.expires_at AND NEW.created_at=p.created_at
    ) THEN RAISE EXCEPTION 'draft differs from its exact producer receipt' USING ERRCODE='23503'; END IF;
  END IF;
  IF NOT EXISTS(
    SELECT 1 FROM agent_manager_wakeups w JOIN graph_runs r
      ON r.tenant_id=w.tenant_id AND r.run_id=w.run_id
    JOIN proactive_service_principals s ON s.tenant_id=w.tenant_id
    JOIN agent_conversation_messages m ON m.tenant_id=w.tenant_id AND m.message_id=w.message_id
    JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id
    WHERE w.tenant_id=NEW.tenant_id AND w.run_id=producer AND w.message_id=source
      AND w.conversation_id=convo AND w.acting_for_actor_id=owner AND w.kind='message'
      AND w.expires_at>clock_timestamp() AND expiry<=w.expires_at AND c.expires_at>=expiry
      AND r.capability='mgr01' AND r.runtime_identity->'authority_context'->>'manager_stage'='agent'
      AND r.policy_snapshot->>'delegation_policy_ref'='manager-internal-v1'
      AND r.runtime_identity->>'actor_id'=s.principal_id::text AND s.active
      AND r.runtime_identity->'authority_context'->>'service_credential_version'=s.credential_version
      AND r.runtime_identity->'authority_context'->>'service_revocation_epoch'=s.revocation_epoch::text
      AND r.stop_requested_at IS NULL AND r.lease_expires_at>clock_timestamp()
      AND r.status IN ('created','context_loading','planning','running','resuming','dispatching')
      AND (v IS NULL OR r.run_version=v) AND (worker IS NULL OR r.lease_owner=worker)
      AND r.lease_owner IS NOT NULL
  ) THEN RAISE EXCEPTION 'proposal requires its current exact source run lease' USING ERRCODE='42501'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER autonomous_intent_proposal_source BEFORE INSERT ON agent_manager_intent_proposals
  FOR EACH ROW EXECUTE FUNCTION app.require_autonomous_intent_source();
DROP TRIGGER initial_intent_claim ON agent_intent_drafts;
CREATE TRIGGER initial_intent_claim BEFORE INSERT ON agent_intent_drafts
  FOR EACH ROW WHEN(NEW.producer_run_id IS NULL) EXECUTE FUNCTION app.require_initial_intent_claim();
CREATE TRIGGER autonomous_intent_source BEFORE INSERT ON agent_intent_drafts
  FOR EACH ROW WHEN(NEW.producer_run_id IS NOT NULL) EXECUTE FUNCTION app.require_autonomous_intent_source();
DROP TRIGGER atomic_intent_publication ON agent_intent_drafts;
CREATE CONSTRAINT TRIGGER atomic_intent_publication AFTER INSERT ON agent_intent_drafts
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.producer_run_id IS NULL)
  EXECUTE FUNCTION app.require_atomic_intent_publication();
CREATE OR REPLACE FUNCTION app.require_autonomous_intent_proposal_bundle()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE p agent_manager_intent_proposals;
BEGIN
  IF TG_TABLE_NAME='agent_intent_drafts' THEN
    SELECT * INTO p FROM agent_manager_intent_proposals WHERE tenant_id=NEW.tenant_id
      AND producer_run_id=NEW.producer_run_id AND tool_call_id=NEW.producer_tool_call_id;
  ELSE p:=NEW; END IF;
  IF (SELECT count(*) FROM agent_intent_drafts d JOIN agent_intent_revisions r
      ON r.tenant_id=d.tenant_id AND r.intent_id=d.intent_id AND r.draft_version=d.current_version
      WHERE d.tenant_id=p.tenant_id AND d.producer_run_id=p.producer_run_id
        AND d.producer_tool_call_id=p.tool_call_id AND d.intent_id=ANY(p.intent_ids)
        AND r.payload->>'producer_run_id'=d.producer_run_id::text
        AND (r.payload->>'producer_run_version')::integer=d.producer_run_version
        AND r.payload->>'goal_id' IS NOT DISTINCT FROM d.goal_id::text
        AND r.payload->'payload'->'policy'->>'policy_ref'='manager-internal-v1'
      )<>cardinality(p.intent_ids) THEN
    RAISE EXCEPTION 'autonomous proposal needs every exact reviewed declaration' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER autonomous_proposal_bundle AFTER INSERT ON agent_manager_intent_proposals
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_autonomous_intent_proposal_bundle();
CREATE CONSTRAINT TRIGGER autonomous_draft_bundle AFTER INSERT ON agent_intent_drafts
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.producer_run_id IS NOT NULL)
  EXECUTE FUNCTION app.require_autonomous_intent_proposal_bundle();

CREATE TABLE manager_goals (
  tenant_id uuid NOT NULL,
  goal_id uuid NOT NULL,
  store_id uuid NOT NULL,
  accepted_by uuid NOT NULL,
  title text NOT NULL CHECK(length(btrim(title)) BETWEEN 1 AND 2000),
  command_receipt_id uuid NOT NULL,
  producer_run_id uuid NOT NULL,
  item_count integer NOT NULL CHECK(item_count BETWEEN 1 AND 20),
  accepted_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>accepted_at),
  PRIMARY KEY(tenant_id,goal_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,accepted_by) REFERENCES users(tenant_id,id),
  FOREIGN KEY(tenant_id,command_receipt_id) REFERENCES agent_intent_commands DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY(tenant_id,producer_run_id) REFERENCES graph_runs(tenant_id,run_id)
);
ALTER TABLE agent_intent_commands ADD COLUMN producer_run_id uuid,
  ADD CONSTRAINT autonomous_command_run_fk FOREIGN KEY(tenant_id,producer_run_id) REFERENCES graph_runs(tenant_id,run_id);
ALTER TABLE agent_accepted_intent_snapshots ALTER COLUMN initial_decision_id DROP NOT NULL,
  ADD COLUMN producer_kind text NOT NULL DEFAULT 'legacy' CHECK(producer_kind IN ('legacy','agent')),
  ADD COLUMN goal_id uuid,
  ADD CONSTRAINT autonomous_snapshot_provenance CHECK(
    (producer_kind='legacy' AND initial_decision_id IS NOT NULL AND goal_id IS NULL) OR
    (producer_kind='agent' AND initial_decision_id IS NULL AND producer_run_id IS NOT NULL)),
  ADD CONSTRAINT autonomous_snapshot_window_retained CHECK(producer_kind='legacy' OR COALESCE(
    (payload->'reviewed_payload'->>'due_at' IS NULL OR
      (payload->'reviewed_payload'->>'due_at')::timestamptz<expires_at)
    AND (payload->'reviewed_payload'->>'kind'<>'responsibility' OR
      (app.manager_recurring_schedule_valid(payload->'reviewed_payload'->'schedule')
       AND accepted_at<(payload->'reviewed_payload'->'schedule'->>'ends_at')::timestamptz
       AND (payload->'reviewed_payload'->'schedule'->>'ends_at')::timestamptz<=expires_at)),false));
ALTER TABLE agent_accepted_intent_links ALTER COLUMN decision_id DROP NOT NULL,
  ADD COLUMN producer_run_id uuid,
  ADD CONSTRAINT autonomous_link_provenance CHECK((decision_id IS NULL)=(producer_run_id IS NOT NULL)),
  ADD CONSTRAINT autonomous_link_run_fk FOREIGN KEY(tenant_id,producer_run_id) REFERENCES graph_runs(tenant_id,run_id);
-- Preserve the original complete JSON/column check, changing only nullable decision equality.
DO $$ DECLARE c record; definition text;
BEGIN
  FOR c IN SELECT conname,pg_get_constraintdef(oid) definition FROM pg_constraint
    WHERE conrelid='agent_accepted_intent_snapshots'::regclass AND contype='c'
      AND pg_get_constraintdef(oid) LIKE '%payload%' AND pg_get_constraintdef(oid) LIKE '%initial_decision_id%'
  LOOP
    definition:=replace(c.definition,
      $check$(payload ->> 'initial_decision_id'::text) = (initial_decision_id)::text$check$,
      $check$(payload ->> 'initial_decision_id'::text) IS NOT DISTINCT FROM (initial_decision_id)::text$check$);
    IF definition=c.definition THEN RAISE EXCEPTION 'accepted JSON check shape changed'; END IF;
    EXECUTE format('ALTER TABLE agent_accepted_intent_snapshots DROP CONSTRAINT %I',c.conname);
    EXECUTE format('ALTER TABLE agent_accepted_intent_snapshots ADD CONSTRAINT %I %s',c.conname,definition);
  END LOOP;
END $$;

DROP TRIGGER accepted_command_bundle ON agent_intent_commands;
CREATE CONSTRAINT TRIGGER accepted_command_bundle AFTER INSERT ON agent_intent_commands
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.producer_run_id IS NULL)
  EXECUTE FUNCTION app.require_accepted_intent_bundle();
DROP TRIGGER accepted_snapshot_bundle ON agent_accepted_intent_snapshots;
CREATE CONSTRAINT TRIGGER accepted_snapshot_bundle AFTER INSERT ON agent_accepted_intent_snapshots
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.producer_kind='legacy')
  EXECUTE FUNCTION app.require_accepted_intent_bundle();
DROP TRIGGER accepted_link_bundle ON agent_accepted_intent_links;
CREATE CONSTRAINT TRIGGER accepted_link_bundle AFTER INSERT ON agent_accepted_intent_links
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.producer_run_id IS NULL)
  EXECUTE FUNCTION app.require_accepted_intent_bundle();

CREATE OR REPLACE FUNCTION app.require_autonomous_accepted_bundle()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE receipt agent_intent_commands; outcome jsonb; idx integer;
BEGIN
  SELECT * INTO receipt FROM agent_intent_commands WHERE tenant_id=NEW.tenant_id
    AND command_receipt_id=NEW.command_receipt_id;
  IF NOT FOUND OR receipt.producer_run_id IS NULL OR receipt.actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NOT app.manager_conversation_member(receipt.tenant_id,receipt.signing_store_id)
    OR receipt.response->>'command_receipt_id' IS DISTINCT FROM receipt.command_receipt_id::text
    OR receipt.response->>'tenant_id' IS DISTINCT FROM receipt.tenant_id::text
    OR receipt.response->>'actor_id' IS DISTINCT FROM receipt.actor_id::text
    OR receipt.response->>'idempotency_key' IS DISTINCT FROM receipt.idempotency_key
    OR receipt.response->>'request_hash' IS DISTINCT FROM receipt.request_hash
    OR (receipt.response->>'created_at')::timestamptz IS DISTINCT FROM receipt.created_at
    OR jsonb_typeof(receipt.response->'outcomes') IS DISTINCT FROM 'array'
    OR jsonb_array_length(receipt.response->'outcomes') NOT BETWEEN 1 AND 20 THEN
    RAISE EXCEPTION 'autonomous accepted work needs its exact human command' USING ERRCODE='23503';
  END IF;
  FOR outcome,idx IN SELECT value,(ordinality-1)::integer
    FROM jsonb_array_elements(receipt.response->'outcomes') WITH ORDINALITY LOOP
    IF outcome->>'status' IS DISTINCT FROM 'accepted' OR outcome->>'decision_id' IS NOT NULL
      OR outcome->>'responsibility_id' IS NOT NULL OR outcome->>'reason_code' IS NOT NULL
      OR outcome->>'producer_run_id' IS DISTINCT FROM receipt.producer_run_id::text
      OR NOT EXISTS(
        SELECT 1 FROM agent_accepted_intent_links l JOIN agent_accepted_intent_snapshots s
          ON s.tenant_id=l.tenant_id AND s.snapshot_id=l.snapshot_id
        JOIN agent_intent_drafts d ON d.tenant_id=s.tenant_id AND d.intent_id=s.intent_id
        JOIN agent_intent_revisions r ON r.tenant_id=d.tenant_id AND r.intent_id=d.intent_id
          AND r.draft_version=d.current_version
        JOIN agent_manager_wakeups w ON w.tenant_id=d.tenant_id AND w.run_id=d.producer_run_id
        JOIN manager_cases c ON c.tenant_id=s.tenant_id AND c.case_id=s.case_id
        WHERE l.tenant_id=receipt.tenant_id AND l.command_receipt_id=receipt.command_receipt_id
          AND l.outcome_index=idx AND l.decision_id IS NULL AND l.producer_run_id=receipt.producer_run_id
          AND s.producer_kind='agent' AND s.initial_decision_id IS NULL
          AND s.command_receipt_id=receipt.command_receipt_id AND s.producer_run_id=l.producer_run_id
          AND s.snapshot_id::text=outcome->>'snapshot_id' AND s.case_id::text=outcome->>'case_id'
          AND s.intent_id::text=outcome->>'intent_id' AND s.draft_version=(outcome->>'draft_version')::integer
          AND s.accepted_by=receipt.actor_id AND s.accepted_at=(outcome->>'accepted_at')::timestamptz
          AND s.goal_id::text IS NOT DISTINCT FROM outcome->>'goal_id'
          AND d.producer_run_id=s.producer_run_id AND d.producer_run_version=s.producer_run_version
          AND d.owner_actor_id=s.accepted_by AND d.source_message_id=s.source_message_tombstone_id
          AND d.current_version=s.draft_version AND r.preview_hash=s.review_hash
          AND r.payload->'payload'=s.payload->'reviewed_payload' AND d.expires_at>receipt.created_at
          AND s.payload->>'initial_decision_id' IS NULL AND s.payload->>'goal_id' IS NOT DISTINCT FROM s.goal_id::text
          AND w.message_id=d.source_message_id AND w.acting_for_actor_id=s.accepted_by
          AND w.store_id=s.store_id AND w.expires_at>receipt.created_at
          AND c.source_ref='accepted-intent:'||s.snapshot_id::text AND c.source_type='manager_intent'
          AND c.goal_ref=CASE WHEN s.goal_id IS NULL THEN c.source_ref ELSE 'manager-goal:'||s.goal_id::text END
          AND c.store_id=s.store_id AND c.feature_id=s.payload->'reviewed_payload'->>'feature_id'
      ) THEN RAISE EXCEPTION 'accepted declaration lacks exact snapshot/source/Case/review' USING ERRCODE='23503'; END IF;
  END LOOP;
  IF (SELECT count(*) FROM agent_accepted_intent_links WHERE tenant_id=receipt.tenant_id
      AND command_receipt_id=receipt.command_receipt_id)<>jsonb_array_length(receipt.response->'outcomes')
    OR (SELECT count(DISTINCT value->>'intent_id') FROM jsonb_array_elements(receipt.response->'outcomes'))
      <>jsonb_array_length(receipt.response->'outcomes') THEN
    RAISE EXCEPTION 'accepted declaration bundle is incomplete or duplicated' USING ERRCODE='23503';
  END IF;
  IF EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s WHERE s.tenant_id=receipt.tenant_id
      AND s.command_receipt_id=receipt.command_receipt_id AND s.goal_id IS NOT NULL AND NOT EXISTS(
        SELECT 1 FROM manager_goals g JOIN agent_manager_intent_proposals p ON p.tenant_id=g.tenant_id AND p.goal_id=g.goal_id
          WHERE g.tenant_id=s.tenant_id AND g.goal_id=s.goal_id AND g.command_receipt_id=receipt.command_receipt_id
            AND g.accepted_by=receipt.actor_id AND g.producer_run_id=receipt.producer_run_id
            AND g.title=p.goal_title AND g.item_count=cardinality(p.intent_ids)
            AND g.item_count=(SELECT count(*) FROM agent_accepted_intent_snapshots all_items
              WHERE all_items.tenant_id=g.tenant_id AND all_items.goal_id=g.goal_id
                AND all_items.command_receipt_id=g.command_receipt_id)
      )) THEN RAISE EXCEPTION 'goal requires its complete one-time reviewed declaration group' USING ERRCODE='23503'; END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER autonomous_accepted_command AFTER INSERT ON agent_intent_commands
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.producer_run_id IS NOT NULL)
  EXECUTE FUNCTION app.require_autonomous_accepted_bundle();
CREATE CONSTRAINT TRIGGER autonomous_accepted_snapshot AFTER INSERT ON agent_accepted_intent_snapshots
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.producer_kind='agent')
  EXECUTE FUNCTION app.require_autonomous_accepted_bundle();
CREATE CONSTRAINT TRIGGER autonomous_accepted_link AFTER INSERT ON agent_accepted_intent_links
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.producer_run_id IS NOT NULL)
  EXECUTE FUNCTION app.require_autonomous_accepted_bundle();
CREATE CONSTRAINT TRIGGER autonomous_accepted_goal AFTER INSERT ON manager_goals
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_autonomous_accepted_bundle();

-- The old Case trigger remains exact for legacy snapshots; this forward branch
-- only widens goal_ref for an actual run-backed accepted group.
CREATE OR REPLACE FUNCTION app.require_manager_intent_case_snapshot()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s
      WHERE s.tenant_id=NEW.tenant_id AND s.case_id=NEW.case_id AND s.store_id=NEW.store_id
        AND NEW.source_ref='accepted-intent:'||s.snapshot_id::text
        AND NEW.goal_ref=CASE WHEN s.producer_kind='agent' AND s.goal_id IS NOT NULL
          THEN 'manager-goal:'||s.goal_id::text ELSE NEW.source_ref END
        AND NEW.feature_id=s.payload->'reviewed_payload'->>'feature_id'
        AND NEW.primary_capability_id=s.payload->'reviewed_payload'->>'capability_ref') THEN
    RAISE EXCEPTION 'intent Case requires its exact accepted operational snapshot' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;

ALTER TABLE agent_manager_intent_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_intent_proposals FORCE ROW LEVEL SECURITY;
CREATE POLICY private_agent_proposal ON agent_manager_intent_proposals FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND owner_actor_id::text=app.current_actor_id()
    AND app.manager_conversation_visible(tenant_id,conversation_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND owner_actor_id::text=app.current_actor_id()
    AND app.manager_conversation_visible(tenant_id,conversation_id));
ALTER TABLE manager_goals ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_goals FORCE ROW LEVEL SECURITY;
CREATE POLICY accepted_manager_goal ON manager_goals FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(tenant_id=app.current_tenant_id() AND accepted_by::text=app.current_actor_id()
    AND app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE POLICY autonomous_command_insert ON agent_intent_commands FOR INSERT TO app
  WITH CHECK(producer_run_id IS NOT NULL AND tenant_id=app.current_tenant_id()
    AND actor_id::text=app.current_actor_id() AND app.manager_conversation_member(tenant_id,signing_store_id));
CREATE POLICY autonomous_snapshot_insert ON agent_accepted_intent_snapshots FOR INSERT TO app
  WITH CHECK(producer_kind='agent' AND initial_decision_id IS NULL AND tenant_id=app.current_tenant_id()
    AND accepted_by::text=app.current_actor_id() AND app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE TRIGGER autonomous_proposal_immutable BEFORE UPDATE OR DELETE ON agent_manager_intent_proposals
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
CREATE TRIGGER accepted_manager_goal_immutable BEFORE UPDATE OR DELETE ON manager_goals
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
REVOKE ALL ON agent_manager_intent_proposals,manager_goals FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_manager_intent_proposals,manager_goals TO app;
GRANT INSERT ON agent_intent_commands,agent_accepted_intent_snapshots TO app;
REVOKE ALL ON FUNCTION app.require_autonomous_intent_source(),app.require_autonomous_intent_proposal_bundle(),
  app.require_autonomous_accepted_bundle() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_autonomous_intent_source(),app.require_autonomous_intent_proposal_bundle(),
  app.require_autonomous_accepted_bundle() TO app;
COMMENT ON TABLE agent_manager_intent_proposals IS
  'Private source-run tool receipt; not decision authority. Purge before retained private drafts/wakeups.';
COMMENT ON TABLE manager_goals IS
  'Human-accepted operational goal, not completion. Recurring/check declarations activate through their canonical owners.';
