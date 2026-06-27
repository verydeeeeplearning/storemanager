-- PLAN_38 9B sec-okf-rls: KP reader role for okf_embeddings.
-- Reader is NOBYPASSRLS and read-only. Writers must use the service-role writer path.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kp_app') THEN
    -- Local/CI bootstrap only. Production must rotate this password through secrets.
    CREATE ROLE kp_app LOGIN PASSWORD 'kp_app' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO kp_app;
GRANT SELECT ON okf_embeddings TO kp_app;
REVOKE INSERT, UPDATE, DELETE ON okf_embeddings FROM kp_app;

-- AGE Cypher execution support for adapter-mediated reads only.
GRANT USAGE ON SCHEMA ag_catalog TO kp_app;
GRANT SELECT ON ALL TABLES IN SCHEMA ag_catalog TO kp_app;
GRANT USAGE ON SCHEMA okf TO kp_app;
GRANT SELECT ON ALL TABLES IN SCHEMA okf TO kp_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA okf GRANT SELECT ON TABLES TO kp_app;

ALTER ROLE kp_app SET session_preload_libraries = 'age';

ALTER TABLE okf_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE okf_embeddings FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS kp_emb_tenant_isolation ON okf_embeddings;
CREATE POLICY kp_emb_tenant_isolation ON okf_embeddings
  FOR SELECT
  USING (
    current_setting('app.tenant_id', true) IS NOT NULL
    AND current_setting('app.tenant_id', true) <> ''
    AND (tenant = current_setting('app.tenant_id', true) OR tenant = '')
  );
