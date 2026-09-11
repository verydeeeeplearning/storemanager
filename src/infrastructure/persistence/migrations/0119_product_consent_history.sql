-- GOV-01: the existing product projection is fed by the immutable event ledger.
-- No synthetic grants, approvals or historical ordering are backfilled.
ALTER TABLE consent_event_history
  ADD COLUMN content_digest text NULL CHECK (content_digest ~ '^[0-9a-f]{64}$'),
  ADD COLUMN source_ref text NULL,
  ADD COLUMN approval_ref text NULL,
  ADD COLUMN expected_event_id uuid NULL,
  ADD COLUMN legacy_record_id uuid NULL,
  ADD COLUMN event_sequence bigint NULL UNIQUE;
CREATE SEQUENCE consent_event_sequence;
ALTER TABLE consent_records ADD COLUMN current_event_id uuid NULL;
ALTER TABLE consent_records ADD CONSTRAINT consent_records_current_event_fk
  FOREIGN KEY (tenant_id, current_event_id) REFERENCES consent_event_history(tenant_id,event_id);
-- A legacy record can be revoked without inventing a missing terms approval.
DO $$ DECLARE fk_name text; BEGIN
  SELECT conname INTO fk_name FROM pg_constraint
    WHERE conrelid='consent_event_history'::regclass
      AND confrelid='consent_term_revisions'::regclass;
  EXECUTE format('ALTER TABLE consent_event_history DROP CONSTRAINT %I', fk_name);
END $$;

CREATE OR REPLACE FUNCTION app.validate_product_consent_event()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, app AS $$
DECLARE
  term_row public.consent_term_revisions%ROWTYPE;
  previous_event uuid;
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
     OR NEW.subject_id IS DISTINCT FROM app.current_actor_id()
     OR NEW.actor_id IS DISTINCT FROM app.current_actor_id()
     OR NOT EXISTS (SELECT 1 FROM public.tenant_memberships
       WHERE tenant_id=NEW.tenant_id AND user_id=NEW.actor_id
         AND role=app.current_actor_role() AND status='active') THEN
    RAISE EXCEPTION 'consent event requires its active subject' USING ERRCODE='42501';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text || ':' || NEW.subject_id || ':' || NEW.purpose || ':' || NEW.channel, 0));
  SELECT event_id INTO previous_event FROM public.consent_current_projection
    WHERE tenant_id=NEW.tenant_id AND subject_id=NEW.subject_id
      AND purpose=NEW.purpose AND channel=NEW.channel;
  IF previous_event IS DISTINCT FROM NEW.expected_event_id THEN
    RAISE EXCEPTION 'consent state changed; reload before deciding' USING ERRCODE='40001';
  END IF;
  IF NEW.legacy_record_id IS NOT NULL THEN
    IF NEW.event_type <> 'revoked' OR previous_event IS NOT NULL
       OR NOT EXISTS (SELECT 1 FROM public.consent_records
         WHERE tenant_id=NEW.tenant_id AND id=NEW.legacy_record_id
           AND subject_id=NEW.subject_id AND purpose=NEW.purpose
           AND channel=NEW.channel AND version=NEW.terms_version
           AND current_event_id IS NULL) THEN
      RAISE EXCEPTION 'invalid legacy consent revocation' USING ERRCODE='23514';
    END IF;
    NEW.content_digest := NULL;
    NEW.source_ref := NULL;
    NEW.approval_ref := NULL;
  ELSE
    SELECT * INTO term_row FROM public.consent_term_revisions
      WHERE tenant_id=NEW.tenant_id AND purpose=NEW.purpose
        AND channel=NEW.channel AND version=NEW.terms_version;
    IF NOT FOUND OR NEW.content_digest IS DISTINCT FROM term_row.content_digest THEN
      RAISE EXCEPTION 'consent terms digest does not match' USING ERRCODE='23514';
    END IF;
    IF NEW.event_type IN ('granted','objected') AND (
      term_row.approval_state <> 'approved' OR term_row.approved_at > clock_timestamp()
      OR term_row.version LIKE 'draft-%'
      OR EXISTS (SELECT 1 FROM public.consent_term_revisions newer
        WHERE newer.tenant_id=NEW.tenant_id AND newer.purpose=NEW.purpose
          AND newer.channel=NEW.channel AND newer.approved_at <= clock_timestamp()
          AND (newer.approved_at,newer.created_at,newer.id) >
              (term_row.approved_at,term_row.created_at,term_row.id))
    ) THEN
      RAISE EXCEPTION 'current approved consent terms required' USING ERRCODE='23514';
    END IF;
    IF NEW.event_type='revoked' AND NOT EXISTS (
      SELECT 1 FROM public.consent_current_projection
        WHERE event_id=previous_event AND terms_version=NEW.terms_version
          AND status='granted') THEN
      RAISE EXCEPTION 'only the current grant can be revoked' USING ERRCODE='40001';
    END IF;
    NEW.source_ref := term_row.source_ref;
    NEW.approval_ref := term_row.approval_ref;
  END IF;
  NEW.event_sequence := nextval('public.consent_event_sequence');
  NEW.occurred_at := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER validate_product_consent_event BEFORE INSERT ON consent_event_history
  FOR EACH ROW EXECUTE FUNCTION app.validate_product_consent_event();

CREATE OR REPLACE FUNCTION app.project_consent_event()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, app AS $$
BEGIN
  INSERT INTO public.consent_current_projection
    (tenant_id,subject_id,purpose,channel,status,terms_version,event_id,recorded_at)
    VALUES (NEW.tenant_id,NEW.subject_id,NEW.purpose,NEW.channel,NEW.event_type,
      NEW.terms_version,NEW.event_id,NEW.occurred_at)
    ON CONFLICT (tenant_id,subject_id,purpose,channel) DO UPDATE SET
      status=EXCLUDED.status,terms_version=EXCLUDED.terms_version,
      event_id=EXCLUDED.event_id,recorded_at=EXCLUDED.recorded_at;
  INSERT INTO public.consent_records
    (id,tenant_id,subject_id,purpose,channel,status,version,recorded_at,current_event_id)
    VALUES (coalesce(NEW.legacy_record_id,NEW.event_id),NEW.tenant_id,NEW.subject_id,
      NEW.purpose,NEW.channel,NEW.event_type,NEW.terms_version,NEW.occurred_at,NEW.event_id)
    ON CONFLICT (tenant_id,subject_id,purpose,channel,version) DO UPDATE SET
      status=EXCLUDED.status,recorded_at=EXCLUDED.recorded_at,current_event_id=EXCLUDED.current_event_id;
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION app.protect_product_consent_projection()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
BEGIN
  IF current_user IN ('app','authenticated') AND (
    (TG_OP='INSERT' AND NEW.current_event_id IS NOT NULL)
    OR (TG_OP='UPDATE' AND (OLD.current_event_id IS NOT NULL OR NEW.current_event_id IS NOT NULL))
    OR (TG_OP='DELETE' AND OLD.current_event_id IS NOT NULL)
  ) THEN
    RAISE EXCEPTION 'managed consent projection only changes through an event' USING ERRCODE='42501';
  END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER protect_product_consent_projection BEFORE INSERT OR UPDATE OR DELETE
  ON consent_records FOR EACH ROW EXECUTE FUNCTION app.protect_product_consent_projection();
REVOKE ALL ON FUNCTION app.validate_product_consent_event() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.project_consent_event() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.protect_product_consent_projection() FROM PUBLIC;

