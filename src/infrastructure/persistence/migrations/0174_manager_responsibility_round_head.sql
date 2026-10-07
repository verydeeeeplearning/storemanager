-- PLAN68 rounds 4.2 (docs/release/plan68/responsibility-rounds-implementation-plan-20261007.md).
-- A round child's first head is a copy of the plan decision frozen at acceptance (0173). The
-- copy names its round through a new handoff, `round_handoff_ref`, beside the two existing
-- ones. Only the round transaction that recorded the round may write it: the round must be
-- recorded by this caller at this transaction's timestamp, the parent must still be open at
-- the round's epoch, and the copy must equal the frozen plan except for the fields a round
-- sets (subject, identity, clock, round refs, basis and a recheck plan's shifted time).
-- The trigger WHEN clause starts from its latest definition (0170) and only adds the new key.

ALTER TABLE agent_action_decisions ADD COLUMN round_handoff_ref uuid GENERATED ALWAYS AS
  (NULLIF(payload->>'round_handoff_ref','')::uuid) STORED;
ALTER TABLE agent_action_decisions ADD CONSTRAINT round_decision_fk
  FOREIGN KEY(tenant_id,round_handoff_ref) REFERENCES agent_responsibility_rounds(tenant_id,round_id);
ALTER TABLE agent_action_decisions ADD CONSTRAINT decision_single_handoff
  CHECK(num_nonnulls(producer_handoff_ref,responsibility_handoff_ref,round_handoff_ref)<=1);
-- A blank handoff string is not NULL for the binding trigger's WHEN, yet NULLIF makes it NULL
-- for the handoff triggers, the generated columns and their FKs, so it would skip the binding
-- and handoff checks. 0170's responsibility handoff had the same gap (0140 casts the producer
-- handoff without NULLIF and already refuses a blank one). A JSON null handoff is checked as a
-- plain decision, but _decode then picks the handoff subtype by the key and fails. A valid
-- payload has neither: _payload drops a None producer handoff and the subtypes require theirs.
-- So a handoff key, when present, is a nonblank JSON string.
ALTER TABLE agent_action_decisions ADD CONSTRAINT decision_handoff_not_blank CHECK(
  (NOT (payload ? 'producer_handoff_ref')
    OR (jsonb_typeof(payload->'producer_handoff_ref')='string'
      AND payload->>'producer_handoff_ref'<>''))
  AND (NOT (payload ? 'responsibility_handoff_ref')
    OR (jsonb_typeof(payload->'responsibility_handoff_ref')='string'
      AND payload->>'responsibility_handoff_ref'<>''))
  AND (NOT (payload ? 'round_handoff_ref')
    OR (jsonb_typeof(payload->'round_handoff_ref')='string'
      AND payload->>'round_handoff_ref'<>'')));

DROP TRIGGER manager_decision_binding ON agent_action_decisions;
CREATE TRIGGER manager_decision_binding BEFORE INSERT ON agent_action_decisions
  FOR EACH ROW WHEN((NEW.payload->>'producer_handoff_ref') IS NULL
    AND (NEW.payload->>'responsibility_handoff_ref') IS NULL
    AND (NEW.payload->>'round_handoff_ref') IS NULL)
  EXECUTE FUNCTION app.validate_manager_decision_binding();

CREATE OR REPLACE FUNCTION app.validate_round_decision_handoff()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE
  -- The fields a round sets on its copy. Every other payload field is the frozen plan's own.
  copied CONSTANT text[]:=ARRAY['decision_id','subject_kind','subject_id','subject_version',
    'decision_version','created_at','supersedes_decision_id','confidence_basis','expected_result_ref',
    'arguments_ref','wait_condition_ref','basis','next_check_at','round_handoff_ref'];
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_responsibility_rounds o
    JOIN agent_responsibilities r ON r.tenant_id=o.tenant_id AND r.responsibility_id=o.responsibility_id
    JOIN agent_accepted_responsibility_snapshots s ON s.tenant_id=o.tenant_id AND s.snapshot_id=o.snapshot_id
    JOIN manager_cases c ON c.tenant_id=o.tenant_id AND c.case_id=o.case_id
    JOIN graph_runs g ON g.tenant_id=s.tenant_id AND g.run_id=s.producer_run_id
    JOIN agent_manager_events e ON e.tenant_id=NEW.tenant_id AND e.event_id=NEW.event_id
    -- 🔒 A BEFORE trigger sees no stored generated column, so the handoff refs are read
    --    from the payload they are generated from.
    WHERE o.tenant_id=NEW.tenant_id AND o.round_id=NULLIF(NEW.payload->>'round_handoff_ref','')::uuid
      AND NEW.subject_kind='case' AND NEW.subject_id=o.case_id AND NEW.store_id=o.store_id
      -- Only the transaction that recorded this round writes its head.
      AND o.recorded_by::text=app.current_actor_id() AND o.recorded_at=transaction_timestamp()
      AND r.accepted_snapshot_id=o.snapshot_id AND r.state IN ('ACTIVE','SCHEDULED')
      AND r.stop_epoch=o.stop_epoch
      AND s.accepted_by::text=app.current_actor_id() AND s.expires_at>statement_timestamp()
      AND jsonb_typeof(s.payload->'round_plan')='object'
      AND c.source_type='manager_responsibility' AND c.lifecycle='monitoring'
      AND c.source_ref='responsibility-round:'||o.snapshot_id::text||':e'||o.stop_epoch||':r'||o.ordinal
      -- One round has one head: its child's first decision. A later Case decision of the
      -- child is a reassessment, never a second round copy.
      AND NEW.subject_version=c.version AND NEW.decision_version=1 AND NEW.stop_epoch=0
      AND NEW.payload->>'producer_handoff_ref' IS NULL
      AND NEW.payload->>'responsibility_handoff_ref' IS NULL
      AND NEW.producer_run_id=s.producer_run_id AND NEW.producer_run_version=s.producer_run_version
      -- 🔒 Policy, runtime pins, action, tool and arguments hash are the reviewed plan's own.
      AND (NEW.payload - copied)=((s.payload->'round_plan') - copied)
      AND NEW.payload->>'supersedes_decision_id'=s.initial_decision_id::text
      AND (NEW.payload->>'created_at')::timestamptz=o.recorded_at
      AND NEW.payload->>'confidence_basis'='reviewed_recurring_plan'
      AND NEW.payload->>'expected_result_ref'=c.source_ref||':result'
      AND NEW.payload->>'arguments_ref' IS NOT DISTINCT FROM CASE
        WHEN s.payload->'round_plan'->>'arguments_ref' IS NOT NULL THEN c.source_ref||':arguments' END
      AND NEW.payload->>'wait_condition_ref' IS NOT DISTINCT FROM CASE
        WHEN s.payload->'round_plan'->>'action_kind'='wait' THEN c.source_ref||':wait' END
      -- PLAN68 D2: a recheck plan keeps its reviewed created_at -> next_check_at gap.
      AND CASE WHEN s.payload->'round_plan'->>'action_kind'='recheck'
        THEN extract(epoch FROM (NEW.payload->>'next_check_at')::timestamptz)-extract(epoch FROM o.recorded_at)
          =extract(epoch FROM (s.payload->'round_plan'->>'next_check_at')::timestamptz)
            -extract(epoch FROM (s.payload->'round_plan'->>'created_at')::timestamptz)
        ELSE NEW.payload->>'next_check_at' IS NULL END
      -- PLAN68 D3: the copy cites the child, the accepted review and the round, and source
      -- generations of the child itself; never the private conversation.
      AND NEW.payload->'basis' @> jsonb_build_array(
        jsonb_build_object('evidence_ref','manager-case:'||c.case_id::text),
        jsonb_build_object('evidence_ref','manager-accepted-responsibility:'||o.snapshot_id::text),
        jsonb_build_object('evidence_ref','manager-responsibility-round:'||o.round_id::text))
      AND NOT EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.payload->'basis') b
        WHERE b->>'evidence_ref' NOT IN ('manager-case:'||c.case_id::text,
            'manager-accepted-responsibility:'||o.snapshot_id::text,
            'manager-responsibility-round:'||o.round_id::text)
          AND NOT starts_with(b->>'evidence_ref','manager-event:'))
      AND g.capability='mgr01' AND g.snapshot_schema_version=4 AND g.stop_requested_at IS NULL
      AND g.status='completed' AND g.termination_reason='completed' AND g.lease_owner IS NULL
      AND g.lease_expires_at IS NULL AND g.run_version>=s.producer_run_version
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
    RAISE EXCEPTION 'round head requires the frozen plan copy of this transaction''s round and audit'
      USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER round_decision_handoff BEFORE INSERT ON agent_action_decisions
  FOR EACH ROW WHEN(NULLIF(NEW.payload->>'round_handoff_ref','')::uuid IS NOT NULL)
  EXECUTE FUNCTION app.validate_round_decision_handoff();

-- The round child's accepted review and round record, for its acceptor (or the service
-- principal), like app.manager_intent_handoff_metadata for an accepted single Case.
CREATE OR REPLACE FUNCTION app.manager_responsibility_round_handoff_metadata(p_tenant uuid,p_case uuid)
RETURNS TABLE(round_id uuid,snapshot_id uuid,store_id uuid,accepted_by uuid,intent_id uuid,review_hash text,
  initial_decision_id uuid,producer_run_id uuid,producer_run_version integer,case_id uuid,
  accepted_at timestamptz,expires_at timestamptz,recorded_at timestamptz,round_expires_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$ BEGIN
  RETURN QUERY SELECT o.round_id,s.snapshot_id,s.store_id,s.accepted_by,s.intent_id,s.review_hash,
    s.initial_decision_id,s.producer_run_id,s.producer_run_version,o.case_id,s.accepted_at,s.expires_at,
    o.recorded_at,o.expires_at
    FROM agent_responsibility_rounds o JOIN agent_accepted_responsibility_snapshots s
      ON s.tenant_id=o.tenant_id AND s.snapshot_id=o.snapshot_id
    WHERE o.tenant_id=p_tenant AND o.case_id=p_case
      AND s.expires_at>statement_timestamp() AND o.expires_at>statement_timestamp()
      AND app.manager_repository_scope_allowed(s.tenant_id,s.store_id)
      AND (s.accepted_by::text=app.current_actor_id()
        OR current_setting('app.manager_principal_kind',true)='service');
END $$;

REVOKE ALL ON FUNCTION app.validate_round_decision_handoff(),
  app.manager_responsibility_round_handoff_metadata(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_round_decision_handoff(),
  app.manager_responsibility_round_handoff_metadata(uuid,uuid) TO app;
GRANT CREATE ON SCHEMA app TO manager_decision_writer;
ALTER FUNCTION app.manager_responsibility_round_handoff_metadata(uuid,uuid) OWNER TO manager_decision_writer;
REVOKE CREATE ON SCHEMA app FROM manager_decision_writer;
