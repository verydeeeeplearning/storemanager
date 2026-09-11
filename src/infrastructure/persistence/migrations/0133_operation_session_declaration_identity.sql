-- HQ allocation: retain every historical row; pin identity and predecessor identify a run.
ALTER TABLE operation_sessions ADD COLUMN predecessor_session_id uuid NULL;
ALTER TABLE operation_sessions ADD CONSTRAINT operation_session_predecessor_scope
  FOREIGN KEY(tenant_id,store_id,predecessor_session_id)
  REFERENCES operation_sessions(tenant_id,store_id,session_id);
ALTER TABLE operation_sessions ADD CONSTRAINT operation_session_not_self_replacement
  CHECK(predecessor_session_id IS DISTINCT FROM session_id);

DO $$ DECLARE old_constraint name; BEGIN
  SELECT c.conname INTO STRICT old_constraint FROM pg_constraint c
  WHERE c.conrelid='public.operation_sessions'::regclass AND c.contype='u'
    AND (SELECT array_agg(a.attname::text ORDER BY k.ordinality)
      FROM unnest(c.conkey) WITH ORDINALITY k(attnum,ordinality)
      JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.attnum)
      = ARRAY['tenant_id','store_id','operation_kind','business_date','template_version'];
  EXECUTE format('ALTER TABLE public.operation_sessions DROP CONSTRAINT %I',old_constraint);
END $$;
ALTER TABLE operation_sessions ADD CONSTRAINT operation_session_declaration_identity
  UNIQUE NULLS NOT DISTINCT
  (tenant_id,store_id,operation_kind,business_date,template_id,template_version,predecessor_session_id);
CREATE UNIQUE INDEX operation_session_single_successor
  ON operation_sessions(tenant_id,predecessor_session_id) WHERE predecessor_session_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.guard_operation_session_predecessor() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.predecessor_session_id IS DISTINCT FROM OLD.predecessor_session_id THEN
    RAISE EXCEPTION 'session predecessor is immutable' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER operation_session_predecessor_immutable BEFORE UPDATE ON operation_sessions
  FOR EACH ROW EXECUTE FUNCTION app.guard_operation_session_predecessor();
