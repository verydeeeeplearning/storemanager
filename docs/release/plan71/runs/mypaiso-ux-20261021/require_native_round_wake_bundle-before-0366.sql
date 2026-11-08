CREATE OR REPLACE FUNCTION app.require_native_round_wake_bundle()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'app'
AS $function$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM agent_manager_case_run_bindings b
      JOIN agent_manager_native_rounds o ON o.tenant_id=b.tenant_id AND o.round_id=b.round_id
      JOIN agent_wakeup_claims k ON k.tenant_id=o.tenant_id AND k.commitment_id=o.commitment_id
    WHERE b.tenant_id=NEW.tenant_id AND b.run_id=NEW.run_id AND b.round_id=NEW.source_id
      AND b.case_id=NEW.subject_id AND k.run_id=NEW.run_id AND k.status IN ('linked','done')) THEN
    RAISE EXCEPTION 'round wake needs its atomic witness, binding and claim link' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $function$
