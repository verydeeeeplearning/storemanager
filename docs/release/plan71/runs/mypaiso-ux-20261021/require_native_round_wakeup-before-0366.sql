CREATE OR REPLACE FUNCTION app.require_native_round_wakeup()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'app', 'pg_temp'
AS $function$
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
END $function$
