-- Anonymous HTML/PDF bytes; captured origin does not confirm form/requirements.
CREATE TABLE grant_application_sources (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  opportunity_id uuid NOT NULL REFERENCES grants_catalog(id),
  source_version text NOT NULL CHECK (source_version ~ '^[0-9a-f]{64}$'),
  source_url text NOT NULL CHECK (
    char_length(source_url) BETWEEN 8 AND 2048
    AND source_url ~* '^https://(www\.)?bizinfo\.go\.kr(:443)?/'
  ),
  content_type text NOT NULL CHECK (content_type IN ('text/html','application/pdf')),
  body bytea NOT NULL CHECK (octet_length(body) BETWEEN 1 AND 2097152),
  content_sha256 text NOT NULL CHECK (
    content_sha256 ~ '^[0-9a-f]{64}$' AND content_sha256=encode(digest(body,'sha256'),'hex')
  ),
  observed_at timestamptz NOT NULL,
  retention_until timestamptz NOT NULL CHECK (retention_until>observed_at),
  created_by text NOT NULL CHECK (btrim(created_by)<>''),
  idempotency_key text NOT NULL CHECK (char_length(idempotency_key) BETWEEN 1 AND 120),
  request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  UNIQUE (tenant_id,case_id,idempotency_key),
  FOREIGN KEY (tenant_id,store_id,case_id) REFERENCES grant_dossier_cases(tenant_id,store_id,case_id)
);
ALTER TABLE grant_application_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE grant_application_sources FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_read ON grant_application_sources FOR SELECT TO app
  USING (tenant_id=app.current_tenant_id());
GRANT SELECT ON grant_application_sources TO app;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON grant_application_sources FROM app;
-- The configured owner/migration DSN owns the table. Supabase additionally uses
-- its existing service_role; do not invent a runtime/app writer role.
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN
    GRANT SELECT, INSERT, DELETE ON grant_application_sources TO service_role;
  END IF;
END $$;

CREATE OR REPLACE FUNCTION app.grant_application_source_immutable()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  RAISE EXCEPTION 'captured application source is immutable' USING ERRCODE='42501';
END;
$$;
CREATE TRIGGER grant_application_source_no_update BEFORE UPDATE ON grant_application_sources
  FOR EACH ROW EXECUTE FUNCTION app.grant_application_source_immutable();
-- DELETE goes through approved governance items, legal holds and effect checks.
-- The append-only Case is not deleted and no Case cascade is assumed.
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON grant_application_sources
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
CREATE TRIGGER purged_resource_restore_fence BEFORE INSERT OR UPDATE ON grant_application_sources
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_resource_restore();
