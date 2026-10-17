-- PLAN_70 Phase 7.2: a native round is a third, exact source of an operational mgr01 run.
-- The accepted-snapshot and deadline branches keep their installed functions untouched; a round
-- gets its own wake and binding guards, and the shared run-authority lists admit the new kind.
ALTER TABLE agent_manager_case_run_bindings ADD COLUMN round_id uuid;
ALTER TABLE agent_manager_case_run_bindings ADD CONSTRAINT case_run_binding_round_fk
  FOREIGN KEY(tenant_id,round_id) REFERENCES agent_manager_native_rounds(tenant_id,round_id);
DO $$
DECLARE old_check text;
BEGIN
  SELECT conname INTO old_check FROM pg_constraint
    WHERE conrelid='agent_manager_case_run_bindings'::regclass AND contype='c'
      AND pg_get_constraintdef(oid) LIKE '%accepted_snapshot_id IS NULL%grant_alert_id IS NULL%';
  IF old_check IS NULL THEN
    RAISE EXCEPTION 'case run binding source constraint was not found';
  END IF;
  EXECUTE format('ALTER TABLE agent_manager_case_run_bindings DROP CONSTRAINT %I',old_check);
END $$;
ALTER TABLE agent_manager_case_run_bindings ADD CONSTRAINT case_run_binding_one_source
  CHECK(num_nonnulls(accepted_snapshot_id,grant_alert_id,round_id)=1);
CREATE UNIQUE INDEX case_run_binding_round_once ON agent_manager_case_run_bindings(tenant_id,round_id)
  WHERE round_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.require_native_round_wakeup()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE run_identity jsonb; run_authority jsonb; case_row manager_cases;
  round_row agent_manager_native_rounds; parent agent_manager_native_responsibilities;
BEGIN
  IF TG_OP='UPDATE' OR NEW.kind<>'responsibility_round'
    OR NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.acting_for_actor_id::text IS DISTINCT FROM app.current_actor_id()
    OR NEW.acting_for_role IS DISTINCT FROM app.current_actor_role()
    OR NOT app.manager_conversation_member(NEW.tenant_id,NEW.store_id)
    OR NEW.conversation_id IS NOT NULL OR NEW.message_id IS NOT NULL
    OR NEW.prepared_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR NEW.expires_at>NEW.prepared_at+interval '1 hour' THEN
    RAISE EXCEPTION 'round wake requires its current bounded acceptor' USING ERRCODE='42501';
  END IF;
  SELECT * INTO round_row FROM agent_manager_native_rounds
    WHERE tenant_id=NEW.tenant_id AND round_id=NEW.source_id;
  SELECT * INTO parent FROM agent_manager_native_responsibilities
    WHERE tenant_id=NEW.tenant_id AND responsibility_id=round_row.responsibility_id FOR SHARE;
  SELECT * INTO case_row FROM manager_cases
    WHERE tenant_id=NEW.tenant_id AND case_id=NEW.subject_id FOR UPDATE;
  IF round_row.round_id IS NULL OR parent.responsibility_id IS NULL OR case_row.case_id IS NULL
    OR round_row.child_case_id<>NEW.subject_id OR round_row.store_id<>NEW.store_id
    OR round_row.acting_for_actor_id<>NEW.acting_for_actor_id
    OR round_row.acting_for_role<>NEW.acting_for_role
    OR parent.state<>'active' OR parent.stop_epoch<>round_row.stop_epoch
    OR parent.expires_at<NEW.expires_at
    OR case_row.store_id<>NEW.store_id OR case_row.owner_kind<>'agent'
    OR case_row.lifecycle NOT IN ('detected','assessing','planned','executing','monitoring')
    OR case_row.source_type<>'manager_native_round'
    OR case_row.source_ref<>'native-responsibility-round:'||round_row.snapshot_id::text||':e'
      ||round_row.stop_epoch::text||':r'||round_row.ordinal::text
    OR NEW.occurrence_key IS DISTINCT FROM 'r'||round_row.ordinal::text
    OR NEW.idempotency_key IS DISTINCT FROM 'manager-agent:responsibility_round:'
      ||NEW.source_id::text||':'||NEW.subject_id::text||':'||NEW.occurrence_key
    OR NOT EXISTS(SELECT 1 FROM agent_wakeup_claims k
      WHERE k.tenant_id=NEW.tenant_id AND k.commitment_id=round_row.commitment_id
        AND k.status='claimed' AND k.lease_until>clock_timestamp()) THEN
    RAISE EXCEPTION 'round wake differs from its exact parent, witness, Case or live claim'
      USING ERRCODE='42501';
  END IF;
  SELECT r.runtime_identity INTO run_identity FROM graph_runs r JOIN proactive_service_principals p
    ON p.tenant_id=r.tenant_id WHERE r.tenant_id=NEW.tenant_id AND r.run_id=NEW.run_id
    AND r.capability='mgr01' AND p.active AND r.runtime_identity->>'actor_id'=p.principal_id::text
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
    RAISE EXCEPTION 'round wake differs from its frozen service run' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app.require_native_round_run_binding()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE wake_row agent_manager_wakeups; case_row manager_cases;
  round_row agent_manager_native_rounds; snapshot_row agent_accepted_intent_snapshots;
  source_hash text; expected_hash text;
BEGIN
  SELECT * INTO wake_row FROM agent_manager_wakeups WHERE tenant_id=NEW.tenant_id AND run_id=NEW.run_id;
  SELECT * INTO round_row FROM agent_manager_native_rounds
    WHERE tenant_id=NEW.tenant_id AND round_id=NEW.round_id;
  SELECT * INTO case_row FROM manager_cases WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id FOR UPDATE;
  SELECT * INTO snapshot_row FROM agent_accepted_intent_snapshots
    WHERE tenant_id=NEW.tenant_id AND snapshot_id=round_row.snapshot_id;
  IF NEW.accepted_snapshot_id IS NOT NULL OR NEW.grant_alert_id IS NOT NULL
    OR wake_row.kind IS DISTINCT FROM 'responsibility_round'
    OR wake_row.source_id IS DISTINCT FROM NEW.round_id
    OR wake_row.subject_id IS DISTINCT FROM NEW.case_id OR wake_row.store_id IS DISTINCT FROM NEW.store_id
    OR wake_row.expires_at IS DISTINCT FROM NEW.expires_at OR NEW.expires_at<=clock_timestamp()
    OR round_row.round_id IS NULL OR round_row.child_case_id<>NEW.case_id
    OR round_row.store_id<>NEW.store_id OR NEW.business_date IS DISTINCT FROM round_row.business_date
    OR case_row.store_id IS DISTINCT FROM NEW.store_id
    OR case_row.version IS DISTINCT FROM NEW.frozen_case_version
    OR snapshot_row.snapshot_id IS NULL OR snapshot_row.accepted_by<>wake_row.acting_for_actor_id
    OR snapshot_row.expires_at<NEW.expires_at
    OR snapshot_row.retention_policy_ref<>NEW.retention_policy_ref THEN
    RAISE EXCEPTION 'round run binding differs from its exact witness, Case and acceptance'
      USING ERRCODE='42501';
  END IF;
  source_hash:=encode(digest(convert_to('{"commitment_id":'||to_jsonb(round_row.commitment_id::text)::text||
    ',"ordinal":'||round_row.ordinal::text||',"round_id":'||to_jsonb(round_row.round_id::text)::text||
    ',"snapshot_id":'||to_jsonb(round_row.snapshot_id::text)::text||
    ',"stop_epoch":'||round_row.stop_epoch::text||'}','UTF8'),'sha256'),'hex');
  expected_hash:=encode(digest(convert_to('{"business_date":'||COALESCE(to_jsonb(NEW.business_date::text)::text,'null')||
    ',"case_id":'||to_jsonb(NEW.case_id::text)::text||
    ',"review_hash":'||COALESCE(to_jsonb(snapshot_row.review_hash)::text,'null')||
    ',"snapshot_id":'||to_jsonb(snapshot_row.snapshot_id::text)::text||
    ',"source_hash":'||to_jsonb(source_hash)::text||'}','UTF8'),'sha256'),'hex');
  IF NEW.source_payload_sha256 IS DISTINCT FROM source_hash
    OR wake_row.source_sha256 IS DISTINCT FROM expected_hash THEN
    RAISE EXCEPTION 'round source hash differs from its canonical witness' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

-- The wake, the binding, the witness and the claim link commit together or not at all.
CREATE OR REPLACE FUNCTION app.require_native_round_wake_bundle()
RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_manager_case_run_bindings b
      JOIN agent_manager_native_rounds o ON o.tenant_id=b.tenant_id AND o.round_id=b.round_id
      JOIN agent_wakeup_claims k ON k.tenant_id=o.tenant_id AND k.commitment_id=o.commitment_id
    WHERE b.tenant_id=NEW.tenant_id AND b.run_id=NEW.run_id AND b.round_id=NEW.source_id
      AND b.case_id=NEW.subject_id AND k.run_id=NEW.run_id AND k.status IN ('linked','done')) THEN
    RAISE EXCEPTION 'round wake needs its atomic witness, binding and claim link' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;

DROP TRIGGER manager_case_run_binding ON agent_manager_case_run_bindings;
CREATE TRIGGER manager_case_run_binding BEFORE INSERT ON agent_manager_case_run_bindings
  FOR EACH ROW WHEN(NEW.round_id IS NULL) EXECUTE FUNCTION app.require_manager_case_run_binding();
CREATE TRIGGER native_round_run_binding BEFORE INSERT ON agent_manager_case_run_bindings
  FOR EACH ROW WHEN(NEW.round_id IS NOT NULL) EXECUTE FUNCTION app.require_native_round_run_binding();
DROP TRIGGER operational_manager_wakeup_binding ON agent_manager_wakeups;
CREATE TRIGGER operational_manager_wakeup_binding BEFORE INSERT OR UPDATE ON agent_manager_wakeups
  FOR EACH ROW WHEN(NEW.kind IN ('scheduled','source_receipt'))
  EXECUTE FUNCTION app.require_operational_manager_wakeup();
CREATE TRIGGER native_round_wakeup_binding BEFORE INSERT OR UPDATE ON agent_manager_wakeups
  FOR EACH ROW WHEN(NEW.kind='responsibility_round') EXECUTE FUNCTION app.require_native_round_wakeup();
CREATE CONSTRAINT TRIGGER native_round_atomic_wake AFTER INSERT ON agent_manager_wakeups
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.kind='responsibility_round')
  EXECUTE FUNCTION app.require_native_round_wake_bundle();

-- Shared run-authority lists keep their installed bodies; only the new kind and source are added.
DO $$
DECLARE installed text;
  kinds text := 'w.kind IN (''scheduled'',''source_receipt'')';
  widened text := 'w.kind IN (''scheduled'',''source_receipt'',''responsibility_round'')';
BEGIN
  SELECT pg_get_functiondef('app.require_manager_agent_case_tool_receipt()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,kinds,'')))/length(kinds)<>1 THEN
    RAISE EXCEPTION 'tool receipt guard does not match the expected prior definition';
  END IF;
  EXECUTE replace(installed,kinds,widened);
END $$;
DO $$
DECLARE installed text;
  kinds text := 'w.kind IN (''scheduled'',''source_receipt'')';
  widened text := 'w.kind IN (''scheduled'',''source_receipt'',''responsibility_round'')';
  deadline_join text := 'LEFT JOIN agent_manager_deadline_sources d ON d.tenant_id=b.tenant_id AND d.source_id=b.grant_alert_id';
  with_round text := 'LEFT JOIN agent_manager_deadline_sources d ON d.tenant_id=b.tenant_id AND d.source_id=b.grant_alert_id
    LEFT JOIN agent_manager_native_rounds nr ON nr.tenant_id=b.tenant_id AND nr.round_id=b.round_id';
  expiry text := 'COALESCE(s.expires_at,d.expires_at)';
  expiry_round text := 'COALESCE(s.expires_at,d.expires_at,nr.expires_at)';
BEGIN
  SELECT pg_get_functiondef('app.require_manager_operational_output()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,kinds,'')))/length(kinds)<>1
    OR (length(installed)-length(replace(installed,deadline_join,'')))/length(deadline_join)<>1
    OR (length(installed)-length(replace(installed,expiry,'')))/length(expiry)<>1 THEN
    RAISE EXCEPTION 'operational output guard does not match the expected prior definition';
  END IF;
  installed:=replace(replace(replace(installed,kinds,widened),deadline_join,with_round),expiry,expiry_round);
  EXECUTE installed;
END $$;
DO $$
DECLARE installed text;
  kinds text := 'w.kind IN (''scheduled'',''source_receipt'')';
  widened text := 'w.kind IN (''scheduled'',''source_receipt'',''responsibility_round'')';
  tail text := 'AND current_case.source_ref=''grant-deadline:''||d.source_id::text))';
  round_source text := 'AND current_case.source_ref=''grant-deadline:''||d.source_id::text)
          OR EXISTS(SELECT 1 FROM agent_manager_native_rounds nr
            JOIN agent_manager_native_responsibilities np ON np.tenant_id=nr.tenant_id
              AND np.responsibility_id=nr.responsibility_id
            JOIN agent_accepted_intent_snapshots rs ON rs.tenant_id=np.tenant_id
              AND rs.snapshot_id=np.snapshot_id
            WHERE nr.tenant_id=b.tenant_id AND nr.round_id=b.round_id
              AND nr.child_case_id=NEW.case_id AND nr.store_id=NEW.store_id
              AND nr.expires_at=NEW.expires_at AND np.state=''active'' AND np.stop_epoch=nr.stop_epoch
              AND np.accepted_by=NEW.acting_for_actor_id AND np.acting_for_role=NEW.acting_for_role
              AND rs.retention_policy_ref=NEW.retention_policy_ref
              AND current_case.source_type=''manager_native_round''
              AND current_case.source_ref=''native-responsibility-round:''||nr.snapshot_id::text
                ||'':e''||nr.stop_epoch::text||'':r''||nr.ordinal::text))';
BEGIN
  SELECT pg_get_functiondef('app.require_manager_action_choice()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,kinds,'')))/length(kinds)<>1
    OR (length(installed)-length(replace(installed,tail,'')))/length(tail)<>1 THEN
    RAISE EXCEPTION 'action choice guard does not match the expected prior definition';
  END IF;
  EXECUTE replace(replace(installed,kinds,widened),tail,round_source);
END $$;

REVOKE ALL ON FUNCTION app.require_native_round_wakeup(),app.require_native_round_run_binding(),
  app.require_native_round_wake_bundle() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_native_round_wakeup(),app.require_native_round_run_binding(),
  app.require_native_round_wake_bundle() TO app;
