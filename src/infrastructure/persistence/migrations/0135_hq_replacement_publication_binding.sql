-- Bind each replacement to the review and declaration that were actually published.
-- Publication is inserted after replacement rows, so validation must be deferred.
-- The migration runner executes this file in one transaction. Exclude concurrent
-- legacy inserts until existing-row validation and trigger creation both finish.
LOCK TABLE operation_session_replacements IN SHARE ROW EXCLUSIVE MODE;

DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM public.operation_session_replacements link
    LEFT JOIN public.hq_work_plan_publications publication
      ON publication.tenant_id=link.tenant_id AND publication.draft_id=link.draft_id
    WHERE publication.review_id IS DISTINCT FROM link.review_id
      OR link.new_declaration_ref IS DISTINCT FROM
        ('template:'||publication.template_id||'@'||publication.template_version)
      OR publication.content_sha256 IS DISTINCT FROM link.new_content_sha256
      OR publication.published_by IS DISTINCT FROM link.created_by
  ) THEN
    RAISE EXCEPTION 'existing replacement differs from its actual publication'
      USING ERRCODE='23514';
  END IF;
END $$;

CREATE OR REPLACE FUNCTION app.validate_replacement_publication() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM public.hq_work_plan_publications publication
    WHERE publication.tenant_id=NEW.tenant_id AND publication.draft_id=NEW.draft_id
      AND publication.review_id=NEW.review_id
      AND NEW.new_declaration_ref=
        ('template:'||publication.template_id||'@'||publication.template_version)
      AND publication.content_sha256=NEW.new_content_sha256
      AND publication.published_by=NEW.created_by
  ) THEN
    RAISE EXCEPTION 'replacement differs from its actual publication'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;

CREATE CONSTRAINT TRIGGER session_replacement_publication_binding
  AFTER INSERT ON operation_session_replacements
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
  EXECUTE FUNCTION app.validate_replacement_publication();
