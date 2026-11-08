-- Pre-tenant identity lookup is a service privilege, never a runtime app privilege.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='workspace_provisioner') THEN
    CREATE ROLE workspace_provisioner NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='workspace_provisioner'
      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member='workspace_provisioner'::regrole)
    OR pg_has_role('app','workspace_provisioner','MEMBER')
    OR pg_has_role('authenticated','workspace_provisioner','MEMBER') THEN
    RAISE EXCEPTION 'unsafe workspace provisioner privileges';
  END IF;
END $$;
GRANT workspace_provisioner TO CURRENT_USER WITH INHERIT TRUE;
GRANT USAGE ON SCHEMA public, app TO workspace_provisioner;
GRANT SELECT, INSERT ON tenants, users, tenant_memberships TO workspace_provisioner;
GRANT UPDATE ON users TO workspace_provisioner;
GRANT EXECUTE ON FUNCTION app.current_tenant_id() TO workspace_provisioner;
CREATE POLICY workspace_identity_lookup ON users FOR SELECT
  TO workspace_provisioner USING (true);
CREATE POLICY workspace_membership_lookup ON tenant_memberships FOR SELECT
  TO workspace_provisioner USING (tenant_id=app.current_tenant_id());
CREATE POLICY workspace_tenant_read ON tenants FOR SELECT
  TO workspace_provisioner USING (id=app.current_tenant_id());
CREATE POLICY workspace_tenant_create ON tenants FOR INSERT
  TO workspace_provisioner WITH CHECK (id=app.current_tenant_id());
CREATE POLICY workspace_user_create ON users FOR INSERT
  TO workspace_provisioner WITH CHECK (tenant_id=app.current_tenant_id());
CREATE POLICY workspace_user_update ON users FOR UPDATE
  TO workspace_provisioner USING (tenant_id=app.current_tenant_id())
  WITH CHECK (tenant_id=app.current_tenant_id());
CREATE POLICY workspace_membership_create ON tenant_memberships FOR INSERT
  TO workspace_provisioner WITH CHECK (tenant_id=app.current_tenant_id());
