-- HQ03 first F02 execution pin. No new session cardinality or FK changes:
-- 0097 already removed declaration scope from the session -> template FK.
ALTER TABLE operation_sessions DROP CONSTRAINT operation_sessions_template_snapshot_check;
ALTER TABLE operation_sessions ADD CONSTRAINT operation_sessions_template_snapshot_check
  CHECK (jsonb_typeof(template_snapshot) = 'array' OR COALESCE((
    jsonb_typeof(template_snapshot) = 'object'
    AND template_snapshot->>'schema_version' = '1'
    AND jsonb_typeof(template_snapshot->'canonical_body') = 'object'
    AND jsonb_typeof(template_snapshot->'canonical_body'->'items') = 'array'
    AND template_snapshot ?& ARRAY['tenant_id','effective_from','created_by']
  ),false));
CREATE INDEX operation_sessions_declaration_pin_idx
  ON operation_sessions(tenant_id,template_id,template_version);

-- 0128's invoker trigger first verifies parent visibility and takes the
-- content lock. Its name (distributed_...) sorts before executed_... below.
-- The narrow trigger reads only whether this exact declaration has executions;
-- it does not give declaration-only bootstrap roles session SELECT access.
-- Trigger functions cannot be called as SQL functions outside a trigger.
CREATE OR REPLACE FUNCTION app.guard_executed_declaration_append()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.operation_sessions s
    WHERE s.tenant_id=NEW.tenant_id AND s.template_id=NEW.template_id
      AND s.template_version=NEW.template_version) THEN
    RAISE EXCEPTION 'an executed declaration cannot gain new contents' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.guard_executed_declaration_append() FROM PUBLIC;
CREATE TRIGGER executed_items_sealed BEFORE INSERT ON operation_template_items
  FOR EACH ROW EXECUTE FUNCTION app.guard_executed_declaration_append();
CREATE TRIGGER executed_gates_sealed BEFORE INSERT ON work_plan_gates
  FOR EACH ROW EXECUTE FUNCTION app.guard_executed_declaration_append();

CREATE OR REPLACE FUNCTION app.guard_operation_session_declaration_pin()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  PERFORM app.lock_declaration_content(NEW.tenant_id,NEW.template_id,NEW.template_version);
  IF NOT EXISTS (SELECT 1 FROM public.operation_templates p
    WHERE p.tenant_id=NEW.tenant_id AND p.template_id=NEW.template_id
      AND p.version=NEW.template_version AND p.operation_kind=NEW.operation_kind
      AND (p.store_id IS NULL OR p.store_id=NEW.store_id)) THEN
    RAISE EXCEPTION 'execution pin differs from declaration scope or kind' USING ERRCODE='42501';
  END IF;
  IF EXISTS (SELECT 1 FROM public.work_plan_gates g
    WHERE g.tenant_id=NEW.tenant_id AND g.template_id=NEW.template_id
      AND g.template_version=NEW.template_version) THEN
    RAISE EXCEPTION 'gate_evaluation_unavailable' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER operation_session_declaration_pin BEFORE INSERT ON operation_sessions
  FOR EACH ROW EXECUTE FUNCTION app.guard_operation_session_declaration_pin();
