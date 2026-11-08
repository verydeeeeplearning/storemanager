CREATE OR REPLACE FUNCTION app.require_native_round_run_binding()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'app', 'pg_temp'
AS $function$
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
END $function$
