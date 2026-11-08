-- A replacement needs new scope approval; its predecessor keeps the store stopped.
ALTER TABLE store_offboarding_requests ADD COLUMN replaced_by_request_id uuid;
ALTER TABLE store_offboarding_requests
  ADD CONSTRAINT store_offboarding_request_store_identity UNIQUE (tenant_id,store_id,request_id),
  ADD CONSTRAINT store_offboarding_replacement_same_store
    FOREIGN KEY (tenant_id,store_id,replaced_by_request_id)
    REFERENCES store_offboarding_requests (tenant_id,store_id,request_id)
    DEFERRABLE INITIALLY DEFERRED,
  ADD CONSTRAINT store_offboarding_replacement_not_self
    CHECK (replaced_by_request_id IS NULL OR replaced_by_request_id<>request_id);
CREATE UNIQUE INDEX store_offboarding_replacement_target_idx
  ON store_offboarding_requests (tenant_id,replaced_by_request_id)
  WHERE replaced_by_request_id IS NOT NULL;
DROP INDEX store_offboarding_active_store_idx;
CREATE UNIQUE INDEX store_offboarding_active_store_idx
  ON store_offboarding_requests (tenant_id,store_id)
  WHERE status IN ('requested','approved','effective','exported','purging')
    AND replaced_by_request_id IS NULL;

ALTER TABLE store_offboarding_events DROP CONSTRAINT store_offboarding_events_event_type_check;
ALTER TABLE store_offboarding_events ADD CONSTRAINT store_offboarding_events_event_type_check
  CHECK (event_type IN ('requested','approved','effective','exported','purging',
    'completed','cancelled','failed','return_scope_replaced'));

CREATE OR REPLACE FUNCTION app.preserve_offboarding_replacement()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF OLD.replaced_by_request_id IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
    RAISE EXCEPTION 'a replaced return request is immutable' USING ERRCODE='23514';
  END IF;
  IF OLD.replaced_by_request_id IS NULL AND NEW.replaced_by_request_id IS NOT NULL THEN
    IF OLD.status NOT IN ('effective','exported') OR
      (to_jsonb(NEW)-'replaced_by_request_id'-'updated_at') IS DISTINCT FROM
      (to_jsonb(OLD)-'replaced_by_request_id'-'updated_at') THEN
      RAISE EXCEPTION 'return replacement must preserve the prior effective request'
        USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER store_offboarding_replacement_immutable
  BEFORE UPDATE ON store_offboarding_requests
  FOR EACH ROW EXECUTE FUNCTION app.preserve_offboarding_replacement();
