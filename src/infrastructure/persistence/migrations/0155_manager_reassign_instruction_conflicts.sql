-- PLAN68 K08-B first slice: immutable human REASSIGN proposals, independent
-- target/head CAS and action HOLD. No coordinator/resolution authority is added.
-- The existing manager decision proof attests a repository check, not approval.

CREATE TABLE manager_reassign_heads (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  target_version integer NOT NULL CHECK(target_version>=1),
  target jsonb NOT NULL CHECK(jsonb_typeof(target)='object'),
  head_version integer NOT NULL CHECK(head_version>=1),
  state text NOT NULL CHECK(state IN ('compatible','hold','applied')),
  expires_at timestamptz NOT NULL,
  apply_txid bigint NULL,
  apply_actor text NULL,
  apply_event_id uuid NULL,
  apply_command_ref text NULL,
  apply_command_hash text NULL CHECK(apply_command_hash IS NULL OR apply_command_hash ~ '^[0-9a-f]{64}$'),
  apply_owner_kind text NULL,
  apply_owner_ref uuid NULL,
  applied_case_version integer NULL,
  PRIMARY KEY(tenant_id,case_id,target_version),
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  CHECK((state='applied')=(applied_case_version IS NOT NULL)),
  CHECK(applied_case_version IS NULL OR applied_case_version=target_version+1)
);
CREATE UNIQUE INDEX manager_reassign_one_pending_target
  ON manager_reassign_heads(tenant_id,case_id) WHERE state<>'applied';

CREATE TABLE manager_reassign_requests (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  target_version integer NOT NULL,
  request_id uuid NOT NULL,
  recorded_by text NOT NULL,
  idempotency_key text NOT NULL CHECK(length(idempotency_key) BETWEEN 8 AND 200),
  source_hash text NOT NULL CHECK(source_hash ~ '^[0-9a-f]{64}$'),
  desired_hash text NOT NULL CHECK(desired_hash ~ '^[0-9a-f]{64}$'),
  payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND pg_column_size(payload)<65536),
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  retention_policy_ref text NOT NULL CHECK(length(retention_policy_ref) BETWEEN 1 AND 512),
  PRIMARY KEY(tenant_id,request_id),
  UNIQUE(tenant_id,recorded_by,idempotency_key),
  FOREIGN KEY(tenant_id,case_id,target_version)
    REFERENCES manager_reassign_heads(tenant_id,case_id,target_version)
);

CREATE TABLE manager_reassign_audit (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  target_version integer NOT NULL,
  audit_id bigint GENERATED ALWAYS AS IDENTITY,
  operation text NOT NULL CHECK(operation IN ('record','prepare','applied')),
  head_version integer NOT NULL,
  request_id uuid NULL,
  event_id uuid NULL,
  recorded_by text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  PRIMARY KEY(tenant_id,audit_id),
  FOREIGN KEY(tenant_id,case_id,target_version)
    REFERENCES manager_reassign_heads(tenant_id,case_id,target_version)
);

DO $$ DECLARE tbl text; BEGIN
  FOREACH tbl IN ARRAY ARRAY['manager_reassign_heads','manager_reassign_requests','manager_reassign_audit'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',tbl);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',tbl);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,app,authenticated',tbl);
    EXECUTE format('GRANT SELECT ON %I TO app',tbl);
    IF tbl='manager_reassign_requests' THEN
      EXECUTE format('CREATE POLICY reassign_current_read ON %I FOR SELECT TO app '
        'USING(app.manager_repository_scope_allowed(tenant_id,store_id) AND expires_at>statement_timestamp())',tbl);
    ELSE
      EXECUTE format('CREATE POLICY reassign_current_read ON %I FOR SELECT TO app '
        'USING(app.manager_repository_scope_allowed(tenant_id,store_id))',tbl);
    END IF;
    EXECUTE format('CREATE POLICY reassign_writer_insert ON %I FOR INSERT TO manager_decision_writer '
      'WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id))',tbl);
  END LOOP;
END $$;
GRANT INSERT,UPDATE ON manager_reassign_heads TO manager_decision_writer;
GRANT INSERT ON manager_reassign_requests,manager_reassign_audit TO manager_decision_writer;
GRANT SELECT ON manager_reassign_heads,manager_reassign_requests,manager_reassign_audit TO manager_decision_writer;
GRANT USAGE ON SEQUENCE manager_reassign_audit_audit_id_seq TO manager_decision_writer;
-- A trigger must see a HOLD even when a raw app caller clears manager GUCs.
-- Only the pre-existing non-login writer has this tenant-only operational read.
CREATE POLICY reassign_guard_read ON manager_reassign_heads FOR SELECT TO manager_decision_writer
  USING(tenant_id=app.current_tenant_id());
CREATE POLICY reassign_original_read ON manager_reassign_requests FOR SELECT TO manager_decision_writer
  USING(tenant_id=app.current_tenant_id());
CREATE POLICY reassign_writer_update ON manager_reassign_heads FOR UPDATE TO manager_decision_writer
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
CREATE TRIGGER reassign_request_append_only BEFORE UPDATE OR DELETE ON manager_reassign_requests
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_case_audit_mutation();
CREATE TRIGGER reassign_audit_append_only BEFORE UPDATE OR DELETE ON manager_reassign_audit
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_case_audit_mutation();

CREATE OR REPLACE FUNCTION app.guard_manager_reassign_head_mutation()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF TG_OP='DELETE' OR current_user<>'manager_decision_writer'
      OR (session_user<>'app' AND current_setting('role',true)<>'app') THEN
    RAISE EXCEPTION 'reassignment head requires the closed proof writer' USING ERRCODE='42501';
  END IF;
  IF TG_OP='INSERT' THEN
    IF NEW.head_version<>1 OR NEW.state='applied' OR NEW.apply_txid IS NOT NULL
        OR NEW.target->'scope'->>'tenant_id' IS DISTINCT FROM NEW.tenant_id::text
        OR NEW.target->'scope'->>'store_id' IS DISTINCT FROM NEW.store_id::text
        OR NEW.target->>'subject_id' IS DISTINCT FROM NEW.case_id::text
        OR (NEW.target->>'version')::integer IS DISTINCT FROM NEW.target_version THEN
      RAISE EXCEPTION 'invalid reassignment initial head' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  IF (NEW.tenant_id,NEW.store_id,NEW.case_id,NEW.target_version,NEW.target)
      IS DISTINCT FROM (OLD.tenant_id,OLD.store_id,OLD.case_id,OLD.target_version,OLD.target)
      OR OLD.state='applied' OR NEW.expires_at>OLD.expires_at THEN
    RAISE EXCEPTION 'reassignment target/applied history is immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.state='applied' THEN
    IF OLD.state<>'compatible' OR NEW.head_version<>OLD.head_version+1
        OR OLD.apply_txid IS DISTINCT FROM txid_current()
        OR NEW.applied_case_version IS DISTINCT FROM OLD.target_version+1 THEN
      RAISE EXCEPTION 'invalid reassignment application' USING ERRCODE='40001';
    END IF;
  ELSIF NEW.apply_txid IS NOT NULL THEN
    IF NEW.state<>'compatible' OR NEW.head_version<>OLD.head_version
        OR NEW.apply_txid IS DISTINCT FROM txid_current() OR NEW.apply_actor IS DISTINCT FROM app.current_actor_id()
        OR NEW.apply_event_id IS NULL OR NEW.apply_command_ref IS NULL OR NEW.apply_command_hash IS NULL THEN
      RAISE EXCEPTION 'invalid reassignment prepare binding' USING ERRCODE='40001';
    END IF;
  ELSIF NEW.head_version<>OLD.head_version+1 THEN
    RAISE EXCEPTION 'reassignment append requires head CAS increment' USING ERRCODE='40001';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_reassign_head_closed_writer BEFORE INSERT OR UPDATE OR DELETE ON manager_reassign_heads
  FOR EACH ROW EXECUTE FUNCTION app.guard_manager_reassign_head_mutation();

CREATE OR REPLACE FUNCTION app.manager_reassign_value_hash(p_kind text,p_ref uuid)
RETURNS text LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT encode(public.digest(convert_to(
    '{"action":"reassign_case","owner_kind":'||to_jsonb(p_kind)::text||
    ',"owner_ref":'||to_jsonb(p_ref::text)::text||'}','UTF8'),'sha256'),'hex')
$$;

CREATE OR REPLACE FUNCTION app.require_manager_reassign_current(p jsonb)
RETURNS manager_cases LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE c manager_cases; t uuid:=(p->'scope'->>'tenant_id')::uuid;
  s uuid:=(p->'scope'->>'store_id')::uuid;
BEGIN
  IF s IS NULL OR current_setting('app.manager_principal_kind',true) IS DISTINCT FROM 'human'
      OR NOT app.manager_repository_scope_allowed(t,s) THEN
    RAISE EXCEPTION 'current human Case authority required' USING ERRCODE='42501';
  END IF;
  SELECT * INTO c FROM manager_cases WHERE tenant_id=t AND case_id=(p->'target'->>'subject_id')::uuid
    AND store_id=s FOR UPDATE;
  IF c.case_id IS NULL OR c.version IS DISTINCT FROM (p->'target'->>'version')::integer
      OR c.lifecycle NOT IN ('detected','assessing','needs_takeover')
      OR p->'target'->'scope' IS DISTINCT FROM p->'scope'
      OR p->'target'->>'subject_kind' IS DISTINCT FROM 'case'
      OR (p->'target'->>'stop_epoch')::integer IS DISTINCT FROM 0 THEN
    RAISE EXCEPTION 'current reassignment Case target changed' USING ERRCODE='40001';
  END IF;
  RETURN c;
END $$;

CREATE OR REPLACE FUNCTION app.record_manager_reassign_request(p_body jsonb,p_proof text)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE p jsonb:=p_body->'payload'; r jsonb:=p->'request'; c manager_cases;
  h manager_reassign_heads; next_version integer; desired text; new_state text;
  expires timestamptz:=(r->>'expires_at')::timestamptz;
BEGIN
  PERFORM app.require_manager_decision_proof('reassign_record',p_body,p_proof);
  c:=app.require_manager_reassign_current(p);
  IF r->'target' IS DISTINCT FROM p->'target'
      OR r->'actor'->>'principal_kind' IS DISTINCT FROM 'human'
      OR r->'actor'->>'principal_id' IS DISTINCT FROM app.current_actor_id()
      OR r->'actor'->>'tenant_id' IS DISTINCT FROM c.tenant_id::text
      OR r->'actor'->>'authorization_ref' IS DISTINCT FROM
        'membership:'||current_setting('app.manager_membership_ref',true)
      OR (r->'actor'->>'revocation_epoch')::integer IS DISTINCT FROM 0
      OR r->>'goal_ref' IS DISTINCT FROM c.goal_ref
      OR r->'canonical_refs' IS DISTINCT FROM to_jsonb(c.canonical_refs)
      OR r->'approval_refs' IS DISTINCT FROM to_jsonb(c.approval_refs)
      OR r->>'owner_kind' NOT IN ('owner','hq_admin','store_manager')
      OR expires<=statement_timestamp() OR expires>statement_timestamp()+interval '366 days'
      OR (r->>'created_at')::timestamptz>statement_timestamp()
      OR NOT EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=c.tenant_id
        AND m.user_id=r->>'owner_ref' AND m.status='active' AND m.role=r->>'owner_kind'
        AND (m.role IN ('owner','hq_admin') OR m.store_id=c.store_id)) THEN
    RAISE EXCEPTION 'server human reassignment provenance differs' USING ERRCODE='42501';
  END IF;
  SELECT * INTO h FROM manager_reassign_heads WHERE tenant_id=c.tenant_id AND case_id=c.case_id
    AND state<>'applied' FOR UPDATE;
  IF COALESCE(h.head_version,0) IS DISTINCT FROM (p_body->>'expected_head_version')::integer
      OR (h.case_id IS NOT NULL AND (h.target IS DISTINCT FROM p->'target' OR h.apply_txid=txid_current()
        OR h.expires_at<=statement_timestamp())) THEN
    RAISE EXCEPTION 'reassignment head CAS differs' USING ERRCODE='40001';
  END IF;
  IF EXISTS(SELECT 1 FROM manager_reassign_requests WHERE tenant_id=c.tenant_id AND case_id=c.case_id
      AND target_version=c.version AND expires_at<=statement_timestamp())
      OR (SELECT count(*) FROM manager_reassign_requests WHERE tenant_id=c.tenant_id AND case_id=c.case_id
          AND target_version=c.version)>=100 THEN
    RAISE EXCEPTION 'original request metadata unavailable or bound exceeded' USING ERRCODE='40001';
  END IF;
  desired:=app.manager_reassign_value_hash(r->>'owner_kind',(r->>'owner_ref')::uuid);
  new_state:=CASE WHEN EXISTS(SELECT 1 FROM manager_reassign_requests WHERE tenant_id=c.tenant_id
    AND case_id=c.case_id AND target_version=c.version AND desired_hash<>desired) THEN 'hold' ELSE 'compatible' END;
  IF p->>'state' IS DISTINCT FROM new_state THEN
    RAISE EXCEPTION 'reassignment assessment differs' USING ERRCODE='40001';
  END IF;
  next_version:=COALESCE(h.head_version,0)+1;
  IF h.case_id IS NULL THEN
    INSERT INTO manager_reassign_heads(tenant_id,store_id,case_id,target_version,target,head_version,state,expires_at)
      VALUES(c.tenant_id,c.store_id,c.case_id,c.version,p->'target',next_version,new_state,expires);
  ELSE
    UPDATE manager_reassign_heads SET head_version=next_version,state=new_state,expires_at=LEAST(expires_at,expires),
      apply_txid=NULL,apply_actor=NULL,apply_event_id=NULL,apply_command_ref=NULL,
      apply_command_hash=NULL,apply_owner_kind=NULL,apply_owner_ref=NULL
      WHERE tenant_id=c.tenant_id AND case_id=c.case_id AND target_version=c.version
        AND head_version=(p_body->>'expected_head_version')::integer AND state<>'applied';
    IF NOT FOUND THEN RAISE EXCEPTION 'reassignment CAS failed' USING ERRCODE='40001'; END IF;
  END IF;
  INSERT INTO manager_reassign_requests(tenant_id,store_id,case_id,target_version,request_id,
    recorded_by,idempotency_key,source_hash,desired_hash,payload,created_at,expires_at,retention_policy_ref)
    VALUES(c.tenant_id,c.store_id,c.case_id,c.version,(r->>'request_id')::uuid,app.current_actor_id(),
      p_body->>'idempotency_key',r->>'source_hash',desired,r,(r->>'created_at')::timestamptz,
      expires,p_body->>'retention_policy_ref');
  INSERT INTO manager_reassign_audit(tenant_id,store_id,case_id,target_version,operation,head_version,request_id,recorded_by)
    VALUES(c.tenant_id,c.store_id,c.case_id,c.version,'record',next_version,(r->>'request_id')::uuid,app.current_actor_id());
  RETURN next_version;
END $$;

CREATE OR REPLACE FUNCTION app.prepare_manager_reassign_apply(p_body jsonb,p_proof text)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE p jsonb:=p_body->'payload'; c manager_cases; h manager_reassign_heads;
BEGIN
  PERFORM app.require_manager_decision_proof('reassign_prepare',p_body,p_proof);
  c:=app.require_manager_reassign_current(p);
  SELECT * INTO h FROM manager_reassign_heads WHERE tenant_id=c.tenant_id AND case_id=c.case_id
    AND state<>'applied' FOR UPDATE;
  IF h.case_id IS NULL OR h.state<>'compatible' OR h.target IS DISTINCT FROM p->'target'
      OR h.expires_at<=statement_timestamp()
      OR h.head_version IS DISTINCT FROM (p_body->>'expected_head_version')::integer
      OR p->>'desired_hash' IS DISTINCT FROM app.manager_reassign_value_hash(p->>'owner_kind',(p->>'owner_ref')::uuid)
      OR NOT EXISTS(SELECT 1 FROM manager_reassign_requests WHERE tenant_id=c.tenant_id
          AND case_id=c.case_id AND target_version=c.version)
      OR EXISTS(SELECT 1 FROM manager_reassign_requests WHERE tenant_id=c.tenant_id AND case_id=c.case_id
        AND target_version=c.version AND (desired_hash IS DISTINCT FROM p->>'desired_hash' OR expires_at<=statement_timestamp())) THEN
    RAISE EXCEPTION 'reassignment HOLD/current target differs' USING ERRCODE='40001';
  END IF;
  UPDATE manager_reassign_heads SET apply_txid=txid_current(),apply_actor=app.current_actor_id(),
    apply_event_id=(p->>'event_id')::uuid,apply_command_ref=p->>'command_ref',
    apply_command_hash=p->>'command_hash',apply_owner_kind=p->>'owner_kind',apply_owner_ref=(p->>'owner_ref')::uuid
    WHERE tenant_id=c.tenant_id AND case_id=c.case_id AND target_version=c.version
      AND head_version=(p_body->>'expected_head_version')::integer AND state='compatible';
  IF NOT FOUND THEN RAISE EXCEPTION 'reassignment prepare CAS failed' USING ERRCODE='40001'; END IF;
  INSERT INTO manager_reassign_audit(tenant_id,store_id,case_id,target_version,operation,head_version,event_id,recorded_by)
    VALUES(c.tenant_id,c.store_id,c.case_id,c.version,'prepare',h.head_version,(p->>'event_id')::uuid,app.current_actor_id());
  RETURN h.head_version;
END $$;

CREATE OR REPLACE FUNCTION app.finish_manager_reassign_apply(p_body jsonb,p_proof text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE p jsonb:=p_body->'payload'; h manager_reassign_heads;
  t uuid:=(p->'scope'->>'tenant_id')::uuid; s uuid:=(p->'scope'->>'store_id')::uuid;
BEGIN
  PERFORM app.require_manager_decision_proof('reassign_applied',p_body,p_proof);
  SELECT * INTO h FROM manager_reassign_heads WHERE tenant_id=t AND case_id=(p->>'case_id')::uuid
    AND apply_txid=txid_current() AND apply_event_id=(p->>'event_id')::uuid AND state='compatible' FOR UPDATE;
  -- No pending head, or an exact historical Case replay, creates no new application.
  IF h.case_id IS NULL THEN RETURN false; END IF;
  IF h.store_id IS DISTINCT FROM s OR h.apply_actor IS DISTINCT FROM app.current_actor_id()
      OR h.apply_command_ref IS DISTINCT FROM p->>'command_ref'
      OR h.apply_command_hash IS DISTINCT FROM p->>'command_hash'
      OR h.target_version+1 IS DISTINCT FROM (p->>'case_version')::integer
      OR NOT EXISTS(SELECT 1 FROM manager_cases c WHERE c.tenant_id=t AND c.case_id=h.case_id
        AND c.store_id=s AND c.version=h.target_version+1
        AND c.owner_kind=h.apply_owner_kind AND c.owner_ref=h.apply_owner_ref::text)
      OR NOT EXISTS(SELECT 1 FROM manager_case_events e WHERE e.tenant_id=t AND e.case_id=h.case_id
        AND e.store_id=s AND e.event_id=h.apply_event_id AND e.event_type='case.assigned'
        AND e.actor_type='product_user' AND e.actor_ref=h.apply_actor
        AND e.payload_hash=h.apply_command_hash AND h.apply_command_ref=ANY(e.evidence_refs)) THEN
    RAISE EXCEPTION 'Case/event and exact reassignment command differ' USING ERRCODE='40001';
  END IF;
  UPDATE manager_reassign_heads SET state='applied',head_version=head_version+1,applied_case_version=h.target_version+1
    WHERE tenant_id=t AND case_id=h.case_id AND target_version=h.target_version
      AND head_version=h.head_version AND state='compatible' AND apply_txid=txid_current();
  IF NOT FOUND THEN RAISE EXCEPTION 'reassignment applied CAS failed' USING ERRCODE='40001'; END IF;
  INSERT INTO manager_reassign_audit(tenant_id,store_id,case_id,target_version,operation,head_version,event_id,recorded_by)
    VALUES(t,s,h.case_id,h.target_version,'applied',h.head_version+1,h.apply_event_id,app.current_actor_id());
  RETURN true;
END $$;

CREATE OR REPLACE FUNCTION app.guard_manager_case_reassign_hold()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE h manager_reassign_heads; t uuid; cid uuid; prior_tenant text;
BEGIN
  IF TG_TABLE_NAME='manager_cases' THEN
    IF TG_OP='UPDATE' AND NEW.owner_kind IS NOT DISTINCT FROM OLD.owner_kind
        AND NEW.owner_ref IS NOT DISTINCT FROM OLD.owner_ref THEN RETURN NEW; END IF;
    t:=OLD.tenant_id; cid:=OLD.case_id;
  ELSE
    IF NEW.event_type<>'case.assigned' THEN RETURN NEW; END IF;
    t:=NEW.tenant_id; cid:=NEW.case_id;
  END IF;
  -- Trigger scope comes from the actual row, including administrative/direct SQL.
  -- Restore the caller context before checking the exact prepared actor.
  prior_tenant:=current_setting('app.tenant_id',true);
  PERFORM set_config('app.tenant_id',t::text,true);
  IF TG_TABLE_NAME='manager_case_events' THEN
    -- Serialize the head read with its writer before the event's later FK check.
    -- A first head may still be uncommitted while its writer holds this Case.
    PERFORM 1 FROM manager_cases WHERE tenant_id=t AND case_id=cid FOR UPDATE;
  END IF;
  -- The row lock alone does not refresh a fixed snapshot when the head writer
  -- only locked, without updating, the Case. Both assignment surfaces need it.
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'Case reassignment writes require READ COMMITTED transactions'
      USING ERRCODE='40001';
  END IF;
  SELECT * INTO h FROM manager_reassign_heads WHERE tenant_id=t AND case_id=cid AND state<>'applied';
  PERFORM set_config('app.tenant_id',COALESCE(prior_tenant,''),true);
  IF h.case_id IS NULL THEN
    IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
  END IF;
  IF TG_OP='DELETE' OR h.state<>'compatible' OR h.apply_txid IS DISTINCT FROM txid_current()
      OR h.apply_actor IS DISTINCT FROM app.current_actor_id() THEN
    RAISE EXCEPTION 'Case reassignment is held or not atomically fenced' USING ERRCODE='40001';
  END IF;
  IF TG_TABLE_NAME='manager_cases' THEN
    IF OLD.version<>h.target_version OR NEW.version<>h.target_version+1
        OR NEW.owner_kind IS DISTINCT FROM h.apply_owner_kind OR NEW.owner_ref IS DISTINCT FROM h.apply_owner_ref::text THEN
      RAISE EXCEPTION 'Case assignment target differs' USING ERRCODE='40001';
    END IF;
  ELSE
    IF NEW.event_id IS DISTINCT FROM h.apply_event_id OR NEW.payload_hash IS DISTINCT FROM h.apply_command_hash
        OR NEW.actor_type<>'product_user' OR NEW.actor_ref IS DISTINCT FROM h.apply_actor
        OR NOT h.apply_command_ref=ANY(NEW.evidence_refs) THEN
      RAISE EXCEPTION 'Case assignment event differs' USING ERRCODE='40001';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_case_reassign_hold BEFORE UPDATE OR DELETE ON manager_cases
  FOR EACH ROW EXECUTE FUNCTION app.guard_manager_case_reassign_hold();
CREATE TRIGGER manager_case_assignment_hold BEFORE INSERT ON manager_case_events
  FOR EACH ROW EXECUTE FUNCTION app.guard_manager_case_reassign_hold();

-- A caller cannot commit only prepare or only Case UPDATE and omit the receipt.
CREATE OR REPLACE FUNCTION app.require_manager_reassign_atomic_application()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE pending boolean; prior_tenant text;
BEGIN
  prior_tenant:=current_setting('app.tenant_id',true);
  PERFORM set_config('app.tenant_id',NEW.tenant_id::text,true);
  SELECT EXISTS(SELECT 1 FROM manager_reassign_heads h
      WHERE h.tenant_id=NEW.tenant_id AND h.case_id=NEW.case_id AND h.target_version=NEW.target_version
        AND h.apply_txid=txid_current() AND h.state<>'applied') INTO pending;
  PERFORM set_config('app.tenant_id',COALESCE(prior_tenant,''),true);
  IF NEW.apply_txid=txid_current() AND pending THEN
    RAISE EXCEPTION 'prepared reassignment requires the same transaction Case/event receipt' USING ERRCODE='40001';
  END IF;
  RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER manager_reassign_application_atomic AFTER INSERT OR UPDATE ON manager_reassign_heads
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_manager_reassign_atomic_application();

-- Reuse the existing restricted writer; no new grant hierarchy or bypass role.
GRANT USAGE,CREATE ON SCHEMA app TO manager_decision_writer;
ALTER FUNCTION app.record_manager_reassign_request(jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.prepare_manager_reassign_apply(jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.finish_manager_reassign_apply(jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.guard_manager_case_reassign_hold() OWNER TO manager_decision_writer;
ALTER FUNCTION app.require_manager_reassign_atomic_application() OWNER TO manager_decision_writer;
REVOKE CREATE ON SCHEMA app FROM manager_decision_writer;
REVOKE ALL ON FUNCTION app.manager_reassign_value_hash(text,uuid),app.require_manager_reassign_current(jsonb),
  app.record_manager_reassign_request(jsonb,text),app.prepare_manager_reassign_apply(jsonb,text),
  app.finish_manager_reassign_apply(jsonb,text),app.guard_manager_case_reassign_hold(),
  app.require_manager_reassign_atomic_application(),app.guard_manager_reassign_head_mutation() FROM PUBLIC,app,authenticated;
GRANT EXECUTE ON FUNCTION app.manager_reassign_value_hash(text,uuid),app.require_manager_reassign_current(jsonb)
  TO manager_decision_writer;
GRANT EXECUTE ON FUNCTION app.record_manager_reassign_request(jsonb,text),
  app.prepare_manager_reassign_apply(jsonb,text),app.finish_manager_reassign_apply(jsonb,text) TO app;

COMMENT ON TABLE manager_reassign_requests IS
  'Immutable server-derived Case REASSIGN proposals. Original goal/canonical/approval refs are provenance only; no raw employee reason or new approval authority. K15 purge must remove audit/requests/heads before Case; expired pending HOLD is never silently cleared.';
