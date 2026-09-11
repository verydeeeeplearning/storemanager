-- HQ-01: isolated draft, review and atomic publication receipts.
-- Drafts and immutable reviews are not effective declarations.
-- Existing hashes remain unchanged. New declaration writers retain the order
-- that WorkPlan canonical hashing includes; old NULL rows retain legacy ordering.
ALTER TABLE operation_template_items ADD COLUMN declaration_position integer NULL
  CHECK (declaration_position IS NULL OR declaration_position>=0);
ALTER TABLE work_plan_gates ADD COLUMN declaration_position integer NULL
  CHECK (declaration_position IS NULL OR declaration_position>=0);

-- Existing Data API rights on declarations are preserved. Even a direct brand
-- INSERT must order itself against the reviewed publication scope lock.
-- Store declarations are ordered by the parent's store FK/row locks instead:
-- their legacy API takes a store lock before inserting, so do not invert it here.
CREATE OR REPLACE FUNCTION app.lock_brand_declaration_insert() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.tenant_id::text || ':brand:' || NEW.operation_kind,6601));
  RETURN NEW;
END $$;
CREATE TRIGGER brand_declaration_scope_lock BEFORE INSERT ON operation_templates
  FOR EACH ROW WHEN (NEW.store_id IS NULL)
  EXECUTE FUNCTION app.lock_brand_declaration_insert();

CREATE TABLE hq_work_plan_drafts (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  draft_id uuid NOT NULL,
  template_id uuid NOT NULL,
  store_id uuid NULL,
  operation_kind text NOT NULL CHECK (length(btrim(operation_kind)) BETWEEN 1 AND 100),
  base_version integer NOT NULL CHECK (base_version >= 0),
  revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
  body jsonb NOT NULL CHECK (jsonb_typeof(body)='object' AND octet_length(body::text)<=262144),
  body_digest text NOT NULL CHECK (body_digest ~ '^[0-9a-f]{64}$'),
  created_by text NOT NULL CHECK (length(btrim(created_by)) BETWEEN 1 AND 200),
  updated_by text NOT NULL CHECK (length(btrim(updated_by)) BETWEEN 1 AND 200),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id,draft_id),
  FOREIGN KEY (tenant_id,store_id) REFERENCES stores(tenant_id,id)
);
CREATE INDEX hq_work_plan_drafts_recent_idx ON hq_work_plan_drafts(tenant_id,updated_at DESC);

CREATE TABLE hq_work_plan_reviews (
  tenant_id uuid NOT NULL,
  review_id uuid NOT NULL,
  draft_id uuid NOT NULL,
  draft_revision integer NOT NULL CHECK (draft_revision>0),
  review_digest text NOT NULL CHECK (review_digest ~ '^[0-9a-f]{64}$'),
  review_envelope jsonb NOT NULL CHECK (jsonb_typeof(review_envelope)='object'),
  draft_body jsonb NOT NULL CHECK (jsonb_typeof(draft_body)='object'),
  reviewed_by text NOT NULL CHECK (length(btrim(reviewed_by)) BETWEEN 1 AND 200),
  reviewed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id,review_id),
  UNIQUE (tenant_id,review_id,draft_id),
  FOREIGN KEY (tenant_id,draft_id) REFERENCES hq_work_plan_drafts(tenant_id,draft_id)
);

-- Exact publication receipt permits safe replay even after the head advances.
CREATE TABLE hq_work_plan_publications (
  tenant_id uuid NOT NULL,
  draft_id uuid NOT NULL,
  review_id uuid NOT NULL,
  command_digest text NOT NULL CHECK (command_digest ~ '^[0-9a-f]{64}$'),
  template_id uuid NOT NULL,
  template_version integer NOT NULL CHECK (template_version>0),
  content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  distribution_id uuid NOT NULL,
  effective_from timestamptz NOT NULL,
  published_by text NOT NULL CHECK (length(btrim(published_by)) BETWEEN 1 AND 200),
  published_at timestamptz NOT NULL DEFAULT now(),
  receipt jsonb NOT NULL CHECK (jsonb_typeof(receipt)='object'),
  PRIMARY KEY (tenant_id,draft_id),
  FOREIGN KEY (tenant_id,review_id,draft_id)
    REFERENCES hq_work_plan_reviews(tenant_id,review_id,draft_id),
  FOREIGN KEY (tenant_id,template_id,template_version,content_sha256)
    REFERENCES operation_templates(tenant_id,template_id,version,content_sha256),
  FOREIGN KEY (tenant_id,distribution_id)
    REFERENCES declaration_distributions(tenant_id,distribution_id)
);

CREATE OR REPLACE FUNCTION app.guard_hq_draft_update() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF ROW(NEW.tenant_id,NEW.draft_id,NEW.template_id,NEW.store_id,NEW.operation_kind,
         NEW.base_version,NEW.created_by,NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.tenant_id,OLD.draft_id,OLD.template_id,OLD.store_id,OLD.operation_kind,
         OLD.base_version,OLD.created_by,OLD.created_at)
     OR NEW.revision<>OLD.revision+1
  THEN
    RAISE EXCEPTION 'draft identity is immutable and updates require revision CAS' USING ERRCODE='42501';
  END IF;
  IF EXISTS (SELECT 1 FROM public.hq_work_plan_publications p
             WHERE p.tenant_id=OLD.tenant_id AND p.draft_id=OLD.draft_id) THEN
    RAISE EXCEPTION 'published draft is immutable' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER hq_draft_update_guard BEFORE UPDATE ON hq_work_plan_drafts
  FOR EACH ROW EXECUTE FUNCTION app.guard_hq_draft_update();

CREATE OR REPLACE FUNCTION app.reject_hq_review_mutation() RETURNS trigger LANGUAGE plpgsql
SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  RAISE EXCEPTION 'headquarters review and publication evidence is append-only' USING ERRCODE='42501';
END $$;
CREATE TRIGGER hq_review_immutable BEFORE UPDATE OR DELETE ON hq_work_plan_reviews
  FOR EACH ROW EXECUTE FUNCTION app.reject_hq_review_mutation();
CREATE TRIGGER hq_publication_immutable BEFORE UPDATE OR DELETE ON hq_work_plan_publications
  FOR EACH ROW EXECUTE FUNCTION app.reject_hq_review_mutation();

ALTER TABLE hq_work_plan_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE hq_work_plan_drafts FORCE ROW LEVEL SECURITY;
CREATE POLICY hq_drafts_scope ON hq_work_plan_drafts FOR ALL TO app,authenticated
  USING (tenant_id=app.current_tenant_id() AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin']))
  WITH CHECK (tenant_id=app.current_tenant_id() AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin']));
-- Provenance, body digest and CAS are written only by the verified API service.
-- A live HQ JWT/Data API caller may read but cannot forge those server values.
REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON hq_work_plan_drafts FROM authenticated;
REVOKE DELETE,TRUNCATE ON hq_work_plan_drafts FROM app;
GRANT SELECT ON hq_work_plan_drafts TO authenticated;
GRANT SELECT,INSERT ON hq_work_plan_drafts TO app;
GRANT UPDATE(body,body_digest,revision,updated_by,updated_at) ON hq_work_plan_drafts TO app;

ALTER TABLE hq_work_plan_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE hq_work_plan_reviews FORCE ROW LEVEL SECURITY;
CREATE POLICY hq_reviews_scope ON hq_work_plan_reviews FOR ALL TO app,authenticated
  USING (tenant_id=app.current_tenant_id() AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin']))
  WITH CHECK (tenant_id=app.current_tenant_id() AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin']));
REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON hq_work_plan_reviews FROM authenticated;
REVOKE UPDATE,DELETE,TRUNCATE ON hq_work_plan_reviews FROM app;
GRANT SELECT ON hq_work_plan_reviews TO authenticated;
GRANT SELECT,INSERT ON hq_work_plan_reviews TO app;

ALTER TABLE hq_work_plan_publications ENABLE ROW LEVEL SECURITY;
ALTER TABLE hq_work_plan_publications FORCE ROW LEVEL SECURITY;
CREATE POLICY hq_publications_scope ON hq_work_plan_publications FOR ALL TO app,authenticated
  USING (tenant_id=app.current_tenant_id() AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin']))
  WITH CHECK (tenant_id=app.current_tenant_id() AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin']));
REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON hq_work_plan_publications FROM authenticated;
REVOKE UPDATE,DELETE,TRUNCATE ON hq_work_plan_publications FROM app;
GRANT SELECT ON hq_work_plan_publications TO authenticated;
GRANT SELECT,INSERT ON hq_work_plan_publications TO app;
