-- PLAN66 HQ02/04: parsed sources and explicit document revision requests.
-- Source links are neutral provenance, never M3 rule-admission groundings.
CREATE TABLE document_page_manifests (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  track_id uuid NOT NULL REFERENCES okf_ingest_jobs(track_id) ON DELETE CASCADE,
  digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
  manifest jsonb NOT NULL CHECK(jsonb_typeof(manifest)='object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(tenant_id,track_id)
);

CREATE OR REPLACE FUNCTION app.can_read_document_manifest(tenant uuid, track uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
  SELECT tenant=app.current_tenant_id() AND EXISTS (
    SELECT 1 FROM public.okf_ingest_jobs j
    WHERE j.tenant_id=tenant AND j.track_id=track AND j.scope='tenant'
      AND j.status='processed'
      AND app.f02_has_store_role(j.store_id::uuid,
            ARRAY['owner','hq_admin','store_manager','auditor'])
  )
$$;
REVOKE ALL ON FUNCTION app.can_read_document_manifest(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.can_read_document_manifest(uuid,uuid) TO app,authenticated;

ALTER TABLE document_page_manifests ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_page_manifests FORCE ROW LEVEL SECURITY;
CREATE POLICY document_manifests_read ON document_page_manifests
  FOR SELECT TO app,authenticated
  USING(app.can_read_document_manifest(tenant_id,track_id));
GRANT SELECT ON document_page_manifests TO app,authenticated;
-- Only the ingestion worker records the parser's evidence.

CREATE TABLE standard_document_sources (
  tenant_id uuid NOT NULL,
  template_id uuid NOT NULL,
  template_version integer NOT NULL,
  item_id text NOT NULL,
  track_id uuid NOT NULL,
  page_idx integer NOT NULL CHECK(page_idx>=0),
  manifest_digest text NOT NULL CHECK(manifest_digest ~ '^[0-9a-f]{64}$'),
  excerpt_hash text NOT NULL CHECK(excerpt_hash ~ '^[0-9a-f]{64}$'),
  linked_by text NOT NULL,
  linked_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(tenant_id,template_id,template_version,item_id,track_id,page_idx),
  FOREIGN KEY(tenant_id,template_id,template_version,item_id)
    REFERENCES operation_template_items(tenant_id,template_id,template_version,item_id),
  FOREIGN KEY(tenant_id,track_id) REFERENCES document_page_manifests(tenant_id,track_id)
    ON DELETE CASCADE
);
ALTER TABLE standard_document_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE standard_document_sources FORCE ROW LEVEL SECURITY;
CREATE POLICY document_sources_read ON standard_document_sources
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id()
    AND app.can_read_document_manifest(tenant_id,track_id)
    AND EXISTS(SELECT 1 FROM operation_templates p
      WHERE p.tenant_id=standard_document_sources.tenant_id
        AND p.template_id=standard_document_sources.template_id
        AND p.version=standard_document_sources.template_version)
  );
CREATE POLICY document_sources_write ON standard_document_sources
  FOR INSERT TO app WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin'])
    AND app.can_read_document_manifest(tenant_id,track_id)
    AND EXISTS(SELECT 1 FROM operation_templates p JOIN okf_ingest_jobs j
      ON j.tenant_id=p.tenant_id
      WHERE p.tenant_id=standard_document_sources.tenant_id
        AND p.template_id=standard_document_sources.template_id
        AND p.version=standard_document_sources.template_version
        AND j.track_id=standard_document_sources.track_id
        AND (j.store_id IS NULL OR j.store_id=p.store_id::text))
  );
GRANT SELECT ON standard_document_sources TO app,authenticated;
GRANT INSERT ON standard_document_sources TO app;

CREATE OR REPLACE FUNCTION app.guard_document_source_insert() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text || ':' || NEW.track_id::text,6611));
  IF NOT EXISTS(SELECT 1 FROM document_page_manifests m
    WHERE m.tenant_id=NEW.tenant_id AND m.track_id=NEW.track_id
      AND m.digest=NEW.manifest_digest
      AND m.manifest->'pages'->NEW.page_idx->>'digest'=NEW.excerpt_hash) THEN
    RAISE EXCEPTION 'source must match a verified document page' USING ERRCODE='42501';
  END IF;
  IF EXISTS(SELECT 1 FROM document_revision_requests r
    WHERE r.tenant_id=NEW.tenant_id AND r.old_track_id=NEW.track_id
      AND r.state='processed' AND r.old_digest<>r.new_digest)
    AND NOT EXISTS(SELECT 1 FROM standard_document_sources s
      WHERE s.tenant_id=NEW.tenant_id AND s.template_id=NEW.template_id
        AND s.template_version=NEW.template_version AND s.item_id=NEW.item_id
        AND s.track_id=NEW.track_id AND s.page_idx=NEW.page_idx) THEN
    RAISE EXCEPTION 'source document has already been revised' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER document_source_verified BEFORE INSERT ON standard_document_sources
  FOR EACH ROW EXECUTE FUNCTION app.guard_document_source_insert();

CREATE TABLE document_revision_requests (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  revision_id uuid NOT NULL,
  old_track_id uuid NOT NULL,
  new_track_id uuid NOT NULL,
  old_digest text NOT NULL CHECK(old_digest ~ '^[0-9a-f]{64}$'),
  new_digest text NOT NULL CHECK(new_digest ~ '^[0-9a-f]{64}$'),
  page_mapping jsonb NOT NULL CHECK(jsonb_typeof(page_mapping)='array'),
  command_digest text NOT NULL CHECK(command_digest ~ '^[0-9a-f]{64}$'),
  submitted_by text NOT NULL,
  submitted_role text NOT NULL CHECK(submitted_role IN ('owner','hq_admin')),
  submitted_store_id uuid NULL,
  submitted_at timestamptz NOT NULL DEFAULT now(),
  state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','processed','failed')),
  processed_at timestamptz NULL,
  error text NULL,
  opened_review_ids uuid[] NOT NULL DEFAULT '{}',
  PRIMARY KEY(tenant_id,revision_id)
);
CREATE INDEX document_revisions_pending ON document_revision_requests(submitted_at)
  WHERE state='pending';
ALTER TABLE document_revision_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_revision_requests FORCE ROW LEVEL SECURITY;
CREATE POLICY document_revisions_read ON document_revision_requests
  FOR SELECT TO app,authenticated USING (
    app.can_read_document_manifest(tenant_id,old_track_id)
    AND app.can_read_document_manifest(tenant_id,new_track_id)
  );
CREATE POLICY document_revisions_write ON document_revision_requests
  FOR INSERT TO app WITH CHECK (
    app.f02_has_store_role(NULL,ARRAY['owner','hq_admin'])
    AND app.can_read_document_manifest(tenant_id,old_track_id)
    AND app.can_read_document_manifest(tenant_id,new_track_id)
  );
GRANT SELECT ON document_revision_requests TO app,authenticated;
GRANT INSERT ON document_revision_requests TO app;

-- Preserve old review IDs and rows, but separate identical changes on distinct pages.
DO $$ DECLARE key_name text; BEGIN
  SELECT conname INTO key_name FROM pg_constraint
    WHERE conrelid='standard_revision_reviews'::regclass AND contype='u';
  EXECUTE format('ALTER TABLE standard_revision_reviews DROP CONSTRAINT %I', key_name);
END $$;
ALTER TABLE standard_revision_reviews
  ADD CONSTRAINT standard_revision_exact_span UNIQUE
    (tenant_id,template_id,template_version,item_id,doc_id,page_idx,new_excerpt_hash),
  ADD COLUMN document_revision_id uuid NULL,
  ADD COLUMN old_track_id uuid NULL,
  ADD COLUMN new_track_id uuid NULL,
  ADD COLUMN new_page_idx integer NULL CHECK(new_page_idx>=0),
  ADD FOREIGN KEY(tenant_id,document_revision_id)
    REFERENCES document_revision_requests(tenant_id,revision_id),
  ADD CHECK((document_revision_id IS NULL AND old_track_id IS NULL
             AND new_track_id IS NULL AND new_page_idx IS NULL)
         OR (document_revision_id IS NOT NULL AND old_track_id IS NOT NULL
             AND new_track_id IS NOT NULL AND new_page_idx IS NOT NULL));
DROP POLICY standard_revision_reviews_read ON standard_revision_reviews;
CREATE POLICY standard_revision_reviews_read ON standard_revision_reviews
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin','store_manager','auditor'])
    AND EXISTS(SELECT 1 FROM operation_templates p
      WHERE p.tenant_id=standard_revision_reviews.tenant_id
        AND p.template_id=standard_revision_reviews.template_id
        AND p.version=standard_revision_reviews.template_version)
    AND (document_revision_id IS NULL OR (
      app.can_read_document_manifest(tenant_id,old_track_id)
      AND app.can_read_document_manifest(tenant_id,new_track_id)))
  );

CREATE TABLE standard_document_review_decisions (
  tenant_id uuid NOT NULL,
  review_id uuid NOT NULL,
  decision_id uuid NOT NULL,
  decision text NOT NULL CHECK(decision IN ('keep','replace')),
  reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 2000),
  publication_draft_id uuid NULL,
  decided_by text NOT NULL,
  membership_id uuid NOT NULL REFERENCES tenant_memberships(id),
  decided_at timestamptz NOT NULL DEFAULT now(),
  command_digest text NOT NULL CHECK(command_digest ~ '^[0-9a-f]{64}$'),
  PRIMARY KEY(tenant_id,review_id),
  UNIQUE(tenant_id,decision_id),
  FOREIGN KEY(tenant_id,review_id) REFERENCES standard_revision_reviews(tenant_id,review_id),
  FOREIGN KEY(tenant_id,publication_draft_id)
    REFERENCES hq_work_plan_publications(tenant_id,draft_id),
  CHECK((decision='replace')=(publication_draft_id IS NOT NULL))
);
ALTER TABLE standard_document_review_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE standard_document_review_decisions FORCE ROW LEVEL SECURITY;
CREATE POLICY document_decisions_read ON standard_document_review_decisions
  FOR SELECT TO app,authenticated USING (
    EXISTS(SELECT 1 FROM standard_revision_reviews r
      WHERE r.tenant_id=standard_document_review_decisions.tenant_id
        AND r.review_id=standard_document_review_decisions.review_id)
  );
CREATE POLICY document_decisions_write ON standard_document_review_decisions
  FOR INSERT TO app WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin'])
    AND EXISTS(SELECT 1 FROM standard_revision_reviews r
      WHERE r.tenant_id=standard_document_review_decisions.tenant_id
        AND r.review_id=standard_document_review_decisions.review_id AND r.state='pending')
  );
GRANT SELECT ON standard_document_review_decisions TO app,authenticated;
GRANT INSERT ON standard_document_review_decisions TO app;
REVOKE UPDATE(state) ON standard_revision_reviews FROM authenticated;

CREATE OR REPLACE FUNCTION app.guard_document_review_decision() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF OLD.document_revision_id IS NOT NULL AND NEW.state IS DISTINCT FROM OLD.state THEN
    IF OLD.state<>'pending' OR NOT EXISTS(
      SELECT 1 FROM standard_document_review_decisions d
      WHERE d.tenant_id=OLD.tenant_id AND d.review_id=OLD.review_id
        AND NEW.state=CASE d.decision WHEN 'replace' THEN 'accepted' ELSE 'rejected' END
    ) THEN
      RAISE EXCEPTION 'document review requires an immutable human decision' USING ERRCODE='42501';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER document_review_decision_guard BEFORE UPDATE OF state ON standard_revision_reviews
  FOR EACH ROW EXECUTE FUNCTION app.guard_document_review_decision();
