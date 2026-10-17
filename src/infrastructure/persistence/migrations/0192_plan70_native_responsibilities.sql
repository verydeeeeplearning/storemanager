-- PLAN_70 Phase 7 (7.1, 7.3): native repeating responsibility parent, its round witness and stop.
-- A human-accepted responsibility snapshot is adopted exactly once as a parent. The signed snapshot,
-- review hash and origin Case are only read. Promises use the existing wakeup ledger; the old
-- agent_responsibilities stack is neither widened nor reused (Phase 8 removes it).
--
-- Lock order for every writer: parent -> child Case(s) -> round witness -> promise -> claim -> run.
CREATE TABLE agent_manager_native_responsibilities (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  responsibility_id uuid NOT NULL,
  snapshot_id uuid NOT NULL,
  origin_case_id uuid NOT NULL,
  store_id uuid NOT NULL,
  accepted_by uuid NOT NULL,
  acting_for_role text NOT NULL CHECK(acting_for_role IN ('owner','hq_admin','store_manager')),
  feature_id text NOT NULL CHECK(btrim(feature_id)<>''),
  starts_at timestamptz NOT NULL,
  ends_at timestamptz NOT NULL,
  recurrence_seconds integer NOT NULL CHECK(recurrence_seconds>=300),
  restart_mode text NOT NULL CHECK(restart_mode='latest_only'),
  expires_at timestamptz NOT NULL,
  state text NOT NULL CHECK(state IN ('active','stopped')),
  version integer NOT NULL CHECK(version>=1),
  stop_epoch integer NOT NULL CHECK(stop_epoch>=0),
  stopped_at timestamptz,
  stopped_by uuid,
  stop_idempotency_key text CHECK(stop_idempotency_key IS NULL
    OR length(btrim(stop_idempotency_key)) BETWEEN 1 AND 200),
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,responsibility_id),
  UNIQUE(tenant_id,snapshot_id),
  FOREIGN KEY(tenant_id,snapshot_id) REFERENCES agent_accepted_intent_snapshots(tenant_id,snapshot_id),
  FOREIGN KEY(tenant_id,origin_case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,accepted_by) REFERENCES users(tenant_id,id),
  FOREIGN KEY(tenant_id,stopped_by) REFERENCES users(tenant_id,id),
  CHECK(starts_at<ends_at AND ends_at<=expires_at),
  CHECK((state='stopped')=(stop_epoch>=1)),
  CHECK((state='stopped')=(stopped_at IS NOT NULL AND stopped_by IS NOT NULL
    AND stop_idempotency_key IS NOT NULL)),
  CHECK(updated_at>=created_at)
);
CREATE INDEX native_responsibility_store ON agent_manager_native_responsibilities(tenant_id,store_id,state);

CREATE TABLE agent_manager_native_rounds (
  tenant_id uuid NOT NULL,
  round_id uuid NOT NULL,
  responsibility_id uuid NOT NULL,
  snapshot_id uuid NOT NULL,
  store_id uuid NOT NULL,
  stop_epoch integer NOT NULL CHECK(stop_epoch>=0),
  ordinal integer NOT NULL CHECK(ordinal>=0),
  slot_at timestamptz NOT NULL,
  business_date date NOT NULL,
  child_case_id uuid NOT NULL,
  commitment_id uuid NOT NULL,
  next_commitment_id uuid,
  admitted_version integer NOT NULL CHECK(admitted_version>=2),
  acting_for_actor_id uuid NOT NULL,
  acting_for_role text NOT NULL CHECK(acting_for_role IN ('owner','hq_admin','store_manager')),
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  PRIMARY KEY(tenant_id,round_id),
  UNIQUE(tenant_id,responsibility_id,stop_epoch,ordinal),
  UNIQUE(tenant_id,child_case_id),
  UNIQUE(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,responsibility_id) REFERENCES agent_manager_native_responsibilities,
  FOREIGN KEY(tenant_id,child_case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,commitment_id) REFERENCES agent_wakeup_commitments(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,acting_for_actor_id) REFERENCES users(tenant_id,id),
  CHECK(business_date=(timezone('Asia/Seoul',slot_at))::date)
);

-- The parent exists only for a real signed responsibility snapshot, in the acceptor's own session.
CREATE OR REPLACE FUNCTION app.require_native_responsibility()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.accepted_by::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.state<>'active' OR NEW.version<>1 OR NEW.stop_epoch<>0
    OR NEW.created_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR NEW.ends_at<=clock_timestamp() THEN
    RAISE EXCEPTION 'native responsibility requires its current original acceptor'
      USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s
      JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
        AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id
        AND l.producer_run_id=s.producer_run_id
      JOIN agent_intent_commands k ON k.tenant_id=s.tenant_id
        AND k.command_receipt_id=s.command_receipt_id AND k.actor_id=s.accepted_by
      JOIN graph_runs producer ON producer.tenant_id=s.tenant_id AND producer.run_id=s.producer_run_id
    WHERE s.tenant_id=NEW.tenant_id AND s.snapshot_id=NEW.snapshot_id AND s.case_id=NEW.origin_case_id
      AND s.store_id=NEW.store_id AND s.accepted_by=NEW.accepted_by AND s.producer_kind='agent'
      AND s.expires_at=NEW.expires_at
      AND producer.runtime_identity->'authority_context'->>'acting_for_role'=NEW.acting_for_role
      AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'kind'
        ='responsibility'
      AND s.payload->'reviewed_payload'->>'feature_id'=NEW.feature_id
      AND (s.payload->'reviewed_payload'->'schedule'->>'starts_at')::timestamptz=NEW.starts_at
      AND (s.payload->'reviewed_payload'->'schedule'->>'ends_at')::timestamptz=NEW.ends_at
      AND (s.payload->'reviewed_payload'->'schedule'->>'recurrence_seconds')::integer
        =NEW.recurrence_seconds
      AND s.payload->'reviewed_payload'->'schedule'->>'restart_mode'=NEW.restart_mode)
    OR NOT EXISTS(SELECT 1 FROM manager_cases c WHERE c.tenant_id=NEW.tenant_id
      AND c.case_id=NEW.origin_case_id AND c.store_id=NEW.store_id AND c.owner_kind='agent'
      AND c.source_type='manager_intent' AND c.source_ref='accepted-intent:'||NEW.snapshot_id::text) THEN
    RAISE EXCEPTION 'native responsibility differs from its signed acceptance' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER native_responsibility_binding BEFORE INSERT ON agent_manager_native_responsibilities
  FOR EACH ROW EXECUTE FUNCTION app.require_native_responsibility();

-- Only two updates exist: the activity version of an admitted round, and the one stop transition.
CREATE OR REPLACE FUNCTION app.guard_native_responsibility_update()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'native responsibilities are kept' USING ERRCODE='42501';
  END IF;
  IF OLD.state='active' AND NEW.state='active' THEN
    IF NEW.version<>OLD.version+1 OR NEW.updated_at<OLD.updated_at
      OR (to_jsonb(NEW)-ARRAY['version','updated_at'])
         IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['version','updated_at'])
      OR NOT EXISTS(SELECT 1 FROM agent_manager_native_rounds o
        WHERE o.tenant_id=NEW.tenant_id AND o.responsibility_id=NEW.responsibility_id
          AND o.stop_epoch=OLD.stop_epoch AND o.admitted_version=NEW.version) THEN
      RAISE EXCEPTION 'a native responsibility moves its activity version only for an admitted round'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state='active' AND NEW.state='stopped' THEN
    IF NEW.version<>OLD.version+1 OR NEW.stop_epoch<>OLD.stop_epoch+1 OR NEW.updated_at<OLD.updated_at
      OR NEW.stopped_by::text IS DISTINCT FROM app.current_actor_id()
      OR app.current_actor_role() NOT IN ('owner','hq_admin','store_manager')
      OR NEW.stopped_at>clock_timestamp()
      OR (to_jsonb(NEW)-ARRAY['state','version','stop_epoch','stopped_at','stopped_by',
          'stop_idempotency_key','updated_at'])
         IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','version','stop_epoch','stopped_at',
          'stopped_by','stop_idempotency_key','updated_at']) THEN
      RAISE EXCEPTION 'a native responsibility stops once by its current store manager'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'a stopped native responsibility never resumes' USING ERRCODE='42501';
END $$;
CREATE TRIGGER native_responsibility_guard BEFORE UPDATE OR DELETE ON agent_manager_native_responsibilities
  FOR EACH ROW EXECUTE FUNCTION app.guard_native_responsibility_update();

-- D-05: a stop that commits leaves no active repeating promise of that parent.
CREATE OR REPLACE FUNCTION app.require_native_stop_closes_promise()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF EXISTS(SELECT 1 FROM agent_wakeup_commitments c WHERE c.tenant_id=NEW.tenant_id
    AND c.subject_kind='responsibility' AND c.subject_id=NEW.responsibility_id
    AND c.purpose='responsibility_round' AND c.status='active') THEN
    RAISE EXCEPTION 'a stopped native responsibility leaves no active promise' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER native_responsibility_stop_closes_promise
  AFTER UPDATE OF state ON agent_manager_native_responsibilities
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.state='stopped')
  EXECUTE FUNCTION app.require_native_stop_closes_promise();

-- A round witness is written once, by the acceptor's session, for the exact claimed promise.
CREATE OR REPLACE FUNCTION app.require_native_round()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE parent agent_manager_native_responsibilities; promise agent_wakeup_commitments;
  claim agent_wakeup_claims; child manager_cases;
BEGIN
  SELECT * INTO parent FROM agent_manager_native_responsibilities
    WHERE tenant_id=NEW.tenant_id AND responsibility_id=NEW.responsibility_id;
  SELECT * INTO promise FROM agent_wakeup_commitments
    WHERE tenant_id=NEW.tenant_id AND commitment_id=NEW.commitment_id;
  SELECT * INTO claim FROM agent_wakeup_claims
    WHERE tenant_id=NEW.tenant_id AND commitment_id=NEW.commitment_id;
  SELECT * INTO child FROM manager_cases WHERE tenant_id=NEW.tenant_id AND case_id=NEW.child_case_id;
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR parent.responsibility_id IS NULL OR parent.state<>'active'
    OR parent.stop_epoch<>NEW.stop_epoch OR parent.version+1<>NEW.admitted_version
    OR parent.snapshot_id<>NEW.snapshot_id OR parent.store_id<>NEW.store_id
    OR parent.accepted_by<>NEW.acting_for_actor_id OR parent.acting_for_role<>NEW.acting_for_role
    OR parent.expires_at<>NEW.expires_at OR NEW.created_at>clock_timestamp()
    OR NEW.expires_at<=clock_timestamp()
    OR NEW.slot_at<>parent.starts_at+NEW.ordinal*make_interval(secs=>parent.recurrence_seconds)
    OR NEW.slot_at>=parent.ends_at OR NEW.slot_at>clock_timestamp()
    OR NEW.slot_at+make_interval(secs=>parent.recurrence_seconds)<=clock_timestamp()-interval '1 minute'
    OR (NEW.next_commitment_id IS NOT NULL)
       IS DISTINCT FROM (NEW.slot_at+make_interval(secs=>parent.recurrence_seconds)<parent.ends_at)
    OR promise.commitment_id IS NULL OR promise.subject_kind<>'responsibility'
    OR promise.subject_id<>NEW.responsibility_id OR promise.purpose<>'responsibility_round'
    OR promise.status<>'active' OR promise.due_at>clock_timestamp()
    OR claim.commitment_id IS NULL OR claim.status<>'claimed' OR claim.lease_until<=clock_timestamp()
    OR child.case_id IS NULL OR child.store_id<>NEW.store_id OR child.owner_kind<>'agent'
    OR child.source_type<>'manager_native_round'
    OR child.source_ref<>'native-responsibility-round:'||NEW.snapshot_id::text||':e'
      ||NEW.stop_epoch::text||':r'||NEW.ordinal::text THEN
    RAISE EXCEPTION 'native round differs from its parent, claimed promise or child Case'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER native_round_binding BEFORE INSERT ON agent_manager_native_rounds
  FOR EACH ROW EXECUTE FUNCTION app.require_native_round();
CREATE TRIGGER native_round_immutable BEFORE UPDATE OR DELETE ON agent_manager_native_rounds
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

-- Bounded recovery: accepted responsibility snapshots that no native parent has adopted yet.
CREATE OR REPLACE FUNCTION app.pending_native_responsibilities(p_tenant uuid,p_limit integer)
RETURNS TABLE(snapshot_id uuid,case_id uuid,store_id uuid,accepted_by uuid,role text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL
    OR p_limit NOT BETWEEN 1 AND 100 THEN
    RAISE EXCEPTION 'responsibility adoption is a bounded tenant worker lookup' USING ERRCODE='42501';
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
    AND s.payload->'reviewed_payload'->'tool_arguments'->'autonomous_declaration'->>'kind'
      ='responsibility'
    AND (s.payload->'reviewed_payload'->'schedule'->>'ends_at')::timestamptz>statement_timestamp()
    AND EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=s.tenant_id
      AND m.user_id=s.accepted_by::text AND m.status='active'
      AND m.role=producer.runtime_identity->'authority_context'->>'acting_for_role'
      AND (m.role IN ('owner','hq_admin') OR m.store_id=s.store_id))
    AND NOT EXISTS(SELECT 1 FROM agent_manager_native_responsibilities n
      WHERE n.tenant_id=s.tenant_id AND n.snapshot_id=s.snapshot_id)
  ORDER BY s.accepted_at,s.snapshot_id LIMIT p_limit;
END $$;

-- The tick worker (no actor) learns only who may act for a due parent; every use re-resolves it.
CREATE OR REPLACE FUNCTION app.native_responsibility_target(p_tenant uuid,p_responsibility uuid)
RETURNS TABLE(accepted_by uuid,acting_for_role text,store_id uuid)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'responsibility discovery is tenant-worker metadata only' USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT n.accepted_by,n.acting_for_role,n.store_id
  FROM agent_manager_native_responsibilities n
  WHERE n.tenant_id=p_tenant AND n.responsibility_id=p_responsibility
    AND n.expires_at>clock_timestamp() AND EXISTS(SELECT 1 FROM tenant_memberships m
      WHERE m.tenant_id=n.tenant_id AND m.user_id=n.accepted_by::text AND m.status='active'
        AND m.role=n.acting_for_role AND (m.role IN ('owner','hq_admin') OR m.store_id=n.store_id));
END $$;

-- (The worker lookup above also names a stopped parent so a claim taken before the stop is closed
-- by the round owner under the parent lock instead of being left leased.)

-- A native parent may hold the repeating promise of its own snapshot. The old branch (decision
-- writer, signed PLAN68 acceptance) stays exactly as installed.
DO $$
DECLARE
  installed text;
  anchor text := 'IF NEW.subject_kind=''responsibility'' THEN';
  added text := $branch$
  IF NEW.purpose='responsibility_round' AND NEW.subject_kind='responsibility' AND EXISTS(
      SELECT 1 FROM agent_manager_native_responsibilities n
      WHERE n.tenant_id=NEW.tenant_id AND n.responsibility_id=NEW.subject_id) THEN
    IF NOT EXISTS(SELECT 1 FROM agent_manager_native_responsibilities n
      WHERE n.tenant_id=NEW.tenant_id AND n.responsibility_id=NEW.subject_id
        AND n.store_id=NEW.store_id AND n.state='active' AND n.expires_at>clock_timestamp()
        AND n.accepted_by::text=NEW.created_by AND n.accepted_by::text=app.current_actor_id()
        AND NEW.recurrence_seconds=n.recurrence_seconds
        AND NEW.due_at>=n.starts_at AND NEW.due_at<n.ends_at
        AND ((NEW.supersedes_id IS NULL AND NEW.source_ref
              ='native-responsibility-round:'||n.snapshot_id::text||':e'||n.stop_epoch::text||':first')
          OR (NEW.supersedes_id IS NOT NULL AND EXISTS(
            SELECT 1 FROM agent_manager_native_rounds o
              JOIN agent_wakeup_commitments p ON p.tenant_id=o.tenant_id
                AND p.commitment_id=o.commitment_id
            WHERE o.tenant_id=n.tenant_id AND o.responsibility_id=n.responsibility_id
              AND o.stop_epoch=n.stop_epoch AND o.commitment_id=NEW.supersedes_id
              AND o.next_commitment_id=NEW.commitment_id
              AND p.subject_kind='responsibility' AND p.subject_id=NEW.subject_id
              AND p.purpose='responsibility_round' AND p.status='superseded'
              AND NEW.due_at=o.slot_at+make_interval(secs=>n.recurrence_seconds)
              AND NEW.source_ref='native-responsibility-round:'||n.snapshot_id::text||':e'
                ||n.stop_epoch::text||':r'||(o.ordinal+1)::text)))) THEN
      RAISE EXCEPTION 'native responsibility promise requires its active parent and exact schedule'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  $branch$;
BEGIN
  SELECT pg_get_functiondef('app.require_wakeup_commitment_binding()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'wakeup commitment binding does not match the expected prior definition';
  END IF;
  EXECUTE replace(installed,anchor,added||anchor);
END $$;

ALTER TABLE agent_manager_native_responsibilities ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_native_responsibilities FORCE ROW LEVEL SECURITY;
CREATE POLICY native_responsibility_scope ON agent_manager_native_responsibilities FOR ALL TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
ALTER TABLE agent_manager_native_rounds ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_native_rounds FORCE ROW LEVEL SECURITY;
CREATE POLICY native_round_scope ON agent_manager_native_rounds FOR ALL TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
REVOKE ALL ON agent_manager_native_responsibilities,agent_manager_native_rounds
  FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT,UPDATE ON agent_manager_native_responsibilities TO app;
GRANT SELECT,INSERT ON agent_manager_native_rounds TO app;
REVOKE ALL ON FUNCTION app.require_native_responsibility(),app.guard_native_responsibility_update(),
  app.require_native_stop_closes_promise(),app.require_native_round(),
  app.pending_native_responsibilities(uuid,integer),
  app.native_responsibility_target(uuid,uuid) FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_native_responsibility(),app.guard_native_responsibility_update(),
  app.require_native_stop_closes_promise(),app.require_native_round(),
  app.pending_native_responsibilities(uuid,integer),
  app.native_responsibility_target(uuid,uuid) TO app;
COMMENT ON TABLE agent_manager_native_responsibilities IS
  'PLAN70 Phase7 native repeating responsibility parent adopted once from a signed accepted snapshot.';
COMMENT ON TABLE agent_manager_native_rounds IS
  'PLAN70 Phase7 immutable round witness: parent, epoch, ordinal, slot, KST date, child Case, claimed promise.';
