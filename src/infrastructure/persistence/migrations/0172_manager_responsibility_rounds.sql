-- PLAN68 responsibility rounds (docs/release/plan68/responsibility-rounds-implementation-plan-20261007.md).
-- A round never writes the parent. One immutable row per consumed parent occurrence binds the
-- round key (accepted review, parent stop epoch, slot ordinal), its child Case and the next
-- reviewed slot. Only the signed writer below records a round, so raw app SQL cannot record a
-- round, open a responsibility child Case or register a successor parent wakeup. Every shared
-- function redefined here starts from its latest body (binding 0170, heartbeat 0154) and is
-- diff-checked against it.
CREATE TABLE agent_responsibility_rounds (
  tenant_id uuid NOT NULL REFERENCES tenants,
  round_id uuid NOT NULL,
  store_id uuid NOT NULL,
  responsibility_id uuid NOT NULL,
  snapshot_id uuid NOT NULL,
  stop_epoch integer NOT NULL CHECK(stop_epoch>=0),
  ordinal integer NOT NULL CHECK(ordinal>=0),
  slot_at timestamptz NOT NULL,
  case_id uuid NOT NULL,
  commitment_id uuid NOT NULL,
  next_commitment_id uuid NULL,
  run_id uuid NOT NULL,
  recorded_by uuid NOT NULL,
  recorded_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>recorded_at),
  PRIMARY KEY(tenant_id,round_id),
  UNIQUE(tenant_id,responsibility_id,snapshot_id,stop_epoch,ordinal),
  UNIQUE(tenant_id,case_id),
  UNIQUE(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,responsibility_id) REFERENCES agent_responsibilities,
  FOREIGN KEY(tenant_id,snapshot_id) REFERENCES agent_accepted_responsibility_snapshots,
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,commitment_id) REFERENCES agent_wakeup_commitments,
  FOREIGN KEY(tenant_id,next_commitment_id) REFERENCES agent_wakeup_commitments
    DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY(tenant_id,recorded_by) REFERENCES users(tenant_id,id),
  CHECK(next_commitment_id IS NULL OR next_commitment_id<>commitment_id)
);
ALTER TABLE agent_responsibility_rounds ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_responsibility_rounds FORCE ROW LEVEL SECURITY;
CREATE TRIGGER responsibility_round_immutable BEFORE UPDATE OR DELETE ON agent_responsibility_rounds
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();
REVOKE ALL ON agent_responsibility_rounds FROM PUBLIC,app,authenticated;
GRANT SELECT ON agent_responsibility_rounds TO app;
GRANT INSERT ON agent_responsibility_rounds TO manager_decision_writer;
CREATE POLICY responsibility_round_read ON agent_responsibility_rounds FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id) AND expires_at>statement_timestamp());
CREATE POLICY responsibility_round_writer ON agent_responsibility_rounds FOR INSERT TO manager_decision_writer
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id)
    AND recorded_by::text=app.current_actor_id());

-- A responsibility child Case exists only beside its recorded round, like an intent Case beside
-- its accepted snapshot (0140 accepted_case_snapshot).
CREATE OR REPLACE FUNCTION app.require_manager_responsibility_round_case()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_responsibility_rounds o
      JOIN agent_accepted_responsibility_snapshots s ON s.tenant_id=o.tenant_id AND s.snapshot_id=o.snapshot_id
      WHERE o.tenant_id=NEW.tenant_id AND o.case_id=NEW.case_id AND o.store_id=NEW.store_id
        AND NEW.source_ref='responsibility-round:'||o.snapshot_id::text||':e'||o.stop_epoch::text
          ||':r'||o.ordinal::text
        AND NEW.goal_ref='accepted-responsibility:'||o.snapshot_id::text
        AND NEW.feature_id=s.payload->'reviewed_payload'->>'feature_id'
        AND NEW.primary_capability_id=s.payload->'reviewed_payload'->>'capability_ref') THEN
    RAISE EXCEPTION 'responsibility round Case requires its exact recorded round' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER responsibility_round_case AFTER INSERT ON manager_cases
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.source_type='manager_responsibility')
  EXECUTE FUNCTION app.require_manager_responsibility_round_case();

-- 0170 body; only the responsibility branch changes. A first wakeup keeps the 0170 rule. A
-- successor names the round recorded in this transaction for its superseded predecessor and the
-- very next reviewed slot of the same stop epoch.
CREATE OR REPLACE FUNCTION app.require_wakeup_commitment_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.status<>'active' OR NEW.version<>1 OR NEW.closed_at IS NOT NULL THEN
    RAISE EXCEPTION 'a wakeup commitment starts active at version 1' USING ERRCODE='42501';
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

-- The tick wakeup worker has no human actor, so it cannot read the accepted review. Like
-- app.manager_recheck_owner (0153), this answers only for a claimed active parent occurrence and
-- returns a candidate role; the caller re-verifies the current membership itself.
CREATE OR REPLACE FUNCTION app.manager_responsibility_round_owner(p_tenant uuid,p_commitment uuid)
RETURNS TABLE(responsibility_id uuid,snapshot_id uuid,store_id uuid,accepted_by uuid,role text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'round owner lookup is for the tenant wakeup worker only'
      USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT r.responsibility_id,s.snapshot_id,s.store_id,s.accepted_by,
    (SELECT m.role FROM tenant_memberships m
      WHERE m.tenant_id=s.tenant_id AND m.user_id=s.accepted_by::text AND m.status='active'
        AND m.role IN ('owner','hq_admin','store_manager')
        AND (m.store_id IS NULL OR m.store_id=s.store_id)
      ORDER BY array_position(ARRAY['owner','hq_admin','store_manager'],m.role),m.id
      LIMIT 1)
    FROM agent_wakeup_commitments w
    JOIN agent_wakeup_claims k ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id
    JOIN agent_responsibilities r ON r.tenant_id=w.tenant_id AND r.responsibility_id=w.subject_id
    JOIN agent_accepted_responsibility_snapshots s
      ON s.tenant_id=r.tenant_id AND s.snapshot_id=r.accepted_snapshot_id
    WHERE w.tenant_id=p_tenant AND w.commitment_id=p_commitment AND w.status='active'
      AND w.subject_kind='responsibility' AND w.purpose='responsibility_round'
      AND k.status IN ('claimed','linked','attention')
      AND r.store_id=w.store_id AND s.expires_at>statement_timestamp();
END $$;

-- The signed round writer. The proof binds the body to this transaction and to the acceptor's
-- current membership session; the checks below re-derive the slot, the next slot and the round
-- key from the reviewed schedule instead of trusting the caller's arithmetic. The caller picks
-- the slot at the same transaction timestamp, so a slot boundary cannot fall between the two.
CREATE OR REPLACE FUNCTION app.append_manager_responsibility_round(p_body jsonb,p_proof text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE p jsonb:=p_body->'payload'; t uuid; ordinal_v integer; now_at timestamptz:=transaction_timestamp();
  snap agent_accepted_responsibility_snapshots; parent agent_responsibilities;
  due agent_wakeup_commitments; saved agent_responsibility_rounds;
  cadence integer; ends timestamptz; slot timestamptz; following timestamptz; goal text; round_key text;
BEGIN
  PERFORM app.require_manager_decision_proof('record_responsibility_round',p_body,p_proof);
  t:=(p->'scope'->>'tenant_id')::uuid;
  ordinal_v:=(p->>'ordinal')::integer;
  IF current_setting('app.manager_principal_kind',true) IS DISTINCT FROM 'human' THEN
    RAISE EXCEPTION 'a round is recorded for its human acceptor only' USING ERRCODE='42501';
  END IF;
  -- A replay never reaches this writer: the claim gate closes the run first, and a recorded
  -- occurrence's wakeup is no longer active, so the checks below refuse a second record.
  SELECT * INTO snap FROM agent_accepted_responsibility_snapshots s
    WHERE s.tenant_id=t AND s.snapshot_id=(p->>'snapshot_id')::uuid
      AND s.responsibility_id=(p->>'responsibility_id')::uuid
      AND s.store_id::text=p->'scope'->>'store_id' AND s.accepted_by::text=app.current_actor_id()
      AND s.expires_at>now_at;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'a round requires the current acceptor of its reviewed parent' USING ERRCODE='42501';
  END IF;
  -- FOR SHARE waits for a concurrent stop, then sees the stopped parent and refuses the round.
  SELECT * INTO parent FROM agent_responsibilities r
    WHERE r.tenant_id=t AND r.responsibility_id=snap.responsibility_id
      AND r.accepted_snapshot_id=snap.snapshot_id FOR SHARE;
  IF NOT FOUND OR parent.state NOT IN ('ACTIVE','SCHEDULED') OR parent.store_id IS DISTINCT FROM snap.store_id
    OR parent.stop_epoch IS DISTINCT FROM (p->>'stop_epoch')::integer THEN
    RAISE EXCEPTION 'a stopped or changed parent opens no round' USING ERRCODE='42501';
  END IF;
  SELECT * INTO due FROM agent_wakeup_commitments w
    WHERE w.tenant_id=t AND w.commitment_id=(p->>'commitment_id')::uuid FOR UPDATE;
  IF NOT FOUND OR due.subject_kind<>'responsibility' OR due.subject_id<>parent.responsibility_id
    OR due.purpose<>'responsibility_round' OR due.status<>'active' OR due.due_at>now_at
    OR NOT EXISTS(SELECT 1 FROM agent_wakeup_claims k WHERE k.tenant_id=t
      AND k.commitment_id=due.commitment_id AND k.status='linked' AND k.run_id::text=p->>'run_id') THEN
    RAISE EXCEPTION 'a round is recorded only by the run linked to its due parent occurrence' USING ERRCODE='42501';
  END IF;
  cadence:=(snap.payload->'reviewed_payload'->'schedule'->>'recurrence_seconds')::integer;
  ends:=(snap.payload->'reviewed_payload'->'schedule'->>'ends_at')::timestamptz;
  slot:=(snap.payload->'reviewed_payload'->'schedule'->>'starts_at')::timestamptz
    +make_interval(secs=>cadence::double precision*ordinal_v);
  following:=slot+make_interval(secs=>cadence);
  goal:='accepted-responsibility:'||snap.snapshot_id::text;
  round_key:='responsibility-round:'||snap.snapshot_id::text||':e'||parent.stop_epoch::text||':r'||ordinal_v::text;
  -- Only the latest reviewed slot opens: missed slots merge into it (restart_mode latest_only).
  IF ordinal_v<0 OR (p->>'slot_at')::timestamptz IS DISTINCT FROM slot OR slot>now_at OR slot>=ends
    OR following<=now_at OR (following<ends) IS DISTINCT FROM (p->>'next_commitment_id' IS NOT NULL)
    OR NOT EXISTS(SELECT 1 FROM manager_cases c WHERE c.tenant_id=t AND c.case_id::text=p->>'case_id'
      AND c.store_id=snap.store_id AND c.source_type='manager_responsibility'
      AND c.source_ref=round_key AND c.goal_ref=goal) THEN
    RAISE EXCEPTION 'a round requires its exact latest reviewed slot and its child Case' USING ERRCODE='42501';
  END IF;
  INSERT INTO agent_responsibility_rounds(tenant_id,round_id,store_id,responsibility_id,snapshot_id,
    stop_epoch,ordinal,slot_at,case_id,commitment_id,next_commitment_id,run_id,recorded_by,
    recorded_at,expires_at)
  VALUES(t,(p->>'round_id')::uuid,snap.store_id,parent.responsibility_id,snap.snapshot_id,
    parent.stop_epoch,ordinal_v,slot,(p->>'case_id')::uuid,due.commitment_id,
    (p->>'next_commitment_id')::uuid,(p->>'run_id')::uuid,snap.accepted_by,now_at,snap.expires_at)
  RETURNING * INTO saved;
  IF following<ends THEN
    UPDATE agent_wakeup_commitments SET status='superseded',version=version+1,
        closed_at=GREATEST(now_at,created_at),reason_code='responsibility_round_opened'
      WHERE tenant_id=t AND commitment_id=due.commitment_id;
    INSERT INTO agent_wakeup_commitments(tenant_id,commitment_id,subject_kind,subject_id,store_id,
      purpose,due_at,recurrence_seconds,status,version,supersedes_id,source_ref,reason_code,
      created_by,created_at,closed_at)
    VALUES(t,(p->>'next_commitment_id')::uuid,'responsibility',parent.responsibility_id,snap.store_id,
      'responsibility_round',following,cadence,'active',1,due.commitment_id,
      goal||':e'||parent.stop_epoch::text||':r'||(ordinal_v+1)::text,'responsibility_round_scheduled',
      snap.accepted_by::text,now_at,NULL);
  ELSE
    UPDATE agent_wakeup_commitments SET status='consumed',version=version+1,
        closed_at=GREATEST(now_at,created_at),reason_code='responsibility_last_round'
      WHERE tenant_id=t AND commitment_id=due.commitment_id;
  END IF;
  RETURN to_jsonb(saved);
END $$;

-- 0154 body; only the purpose filter widens. A waiting parent round is a waiting worker because
-- the same tick stage claims it. The existing grant to manager_message_maintenance is kept.
CREATE OR REPLACE FUNCTION app.record_manager_worker_heartbeat(p_success boolean)
RETURNS agent_manager_worker_heartbeats
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE
  now_at timestamptz := clock_timestamp();
  leases integer;
  oldest timestamptz;
  saved agent_manager_worker_heartbeats;
BEGIN
  IF p_success IS NULL THEN
    RAISE EXCEPTION 'heartbeat success must be explicit' USING ERRCODE='22004';
  END IF;
  SELECT (SELECT count(*) FROM agent_message_processing
            WHERE status='processing' AND lease_until>now_at)
       + (SELECT count(*) FROM agent_wakeup_claims
            WHERE status='claimed' AND lease_until>now_at)
    INTO leases;
  SELECT min(due) INTO oldest FROM (
    SELECT p.available_at AS due FROM agent_message_processing p
      WHERE p.status IN ('pending','processing') AND p.available_at<=now_at
    UNION ALL
    SELECT w.due_at FROM agent_wakeup_commitments w
      LEFT JOIN agent_wakeup_claims k
        ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id
      WHERE w.status='active'
        AND w.purpose IN ('case_monitoring_recheck','case_reassessment','responsibility_round')
        AND w.due_at<=now_at
        -- Same occurrences the claim query hands out again: unclaimed, leased, waiting
        -- for a person, or linked to a run that ended without applying a result.
        AND (k.commitment_id IS NULL OR k.status IN ('claimed','attention')
          OR (k.status='linked' AND EXISTS(SELECT 1 FROM graph_runs r
            WHERE r.tenant_id=k.tenant_id AND r.run_id=k.run_id
              AND r.status IN ('completed','failed','timed_out','budget_exhausted','cancelled',
                'approval_rejected','policy_denied','model_blocked','policy_drift'))))
  ) waiting;
  INSERT INTO agent_manager_worker_heartbeats AS h(
      worker,last_attempt_at,last_success_at,in_flight_leases,oldest_due_wait_seconds)
    VALUES ('manager_tick',now_at,CASE WHEN p_success THEN now_at END,leases,
      CASE WHEN oldest IS NOT NULL THEN floor(extract(epoch FROM now_at-oldest))::integer END)
    ON CONFLICT (worker) DO UPDATE SET
      last_attempt_at=EXCLUDED.last_attempt_at,
      last_success_at=COALESCE(EXCLUDED.last_success_at,h.last_success_at),
      in_flight_leases=EXCLUDED.in_flight_leases,
      oldest_due_wait_seconds=EXCLUDED.oldest_due_wait_seconds
    RETURNING * INTO saved;
  RETURN saved;
END $$;

REVOKE ALL ON FUNCTION app.require_manager_responsibility_round_case(),
  app.manager_responsibility_round_owner(uuid,uuid),
  app.append_manager_responsibility_round(jsonb,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_manager_responsibility_round_case(),
  app.manager_responsibility_round_owner(uuid,uuid),
  app.append_manager_responsibility_round(jsonb,text) TO app;
GRANT CREATE ON SCHEMA app TO manager_decision_writer;
ALTER FUNCTION app.append_manager_responsibility_round(jsonb,text) OWNER TO manager_decision_writer;
REVOKE CREATE ON SCHEMA app FROM manager_decision_writer;
