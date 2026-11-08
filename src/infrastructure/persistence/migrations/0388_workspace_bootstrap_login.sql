-- Public API signup uses a separate restricted login, never a batch/admin DSN.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='workspace_bootstrap') THEN
    CREATE ROLE workspace_bootstrap NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='workspace_bootstrap'
      AND (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member='workspace_bootstrap'::regrole)
    OR pg_has_role('app','workspace_bootstrap','MEMBER')
    OR pg_has_role('authenticated','workspace_bootstrap','MEMBER') THEN
    RAISE EXCEPTION 'unsafe workspace bootstrap privileges';
  END IF;
END $$;
GRANT USAGE ON SCHEMA public, app TO workspace_bootstrap;
GRANT SELECT, INSERT ON tenants, users, tenant_memberships TO workspace_bootstrap;
GRANT UPDATE ON users TO workspace_bootstrap;
-- PostgreSQL requires UPDATE on at least one column for SELECT FOR UPDATE.
-- Only the identifier is eligible; role/status/store grants remain unwritable.
GRANT UPDATE(id) ON tenant_memberships TO workspace_bootstrap;
GRANT EXECUTE ON FUNCTION app.current_tenant_id(), app.current_actor_id()
  TO workspace_bootstrap;
CREATE POLICY workspace_bootstrap_tenant_scope ON tenants FOR ALL
  TO workspace_bootstrap USING (id=app.current_tenant_id())
  WITH CHECK (id=app.current_tenant_id());
CREATE POLICY workspace_bootstrap_user_scope ON users FOR ALL
  TO workspace_bootstrap USING (tenant_id=app.current_tenant_id())
  WITH CHECK (tenant_id=app.current_tenant_id());
CREATE POLICY workspace_bootstrap_member_scope ON tenant_memberships FOR ALL
  TO workspace_bootstrap USING (tenant_id=app.current_tenant_id())
  WITH CHECK (tenant_id=app.current_tenant_id());
CREATE POLICY workspace_bootstrap_user_fence ON users AS RESTRICTIVE FOR ALL
  TO workspace_bootstrap
  USING (tenant_id=app.current_tenant_id() AND id::text=app.current_actor_id())
  WITH CHECK (tenant_id=app.current_tenant_id() AND id::text=app.current_actor_id());
CREATE POLICY workspace_bootstrap_member_fence ON tenant_memberships AS RESTRICTIVE FOR ALL
  TO workspace_bootstrap
  USING (tenant_id=app.current_tenant_id() AND user_id::text=app.current_actor_id())
  WITH CHECK (tenant_id=app.current_tenant_id() AND user_id::text=app.current_actor_id());

-- Before a tenant is known, expose only an exact verified actor lookup. The login
-- has no membership in this owner role and cannot SET ROLE to enumerate users.
CREATE FUNCTION app.workspace_actor_tenant(p_actor_id text) RETURNS uuid
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE answer uuid;
BEGIN
  IF session_user <> 'workspace_bootstrap' OR p_actor_id IS NULL OR btrim(p_actor_id)='' THEN
    RAISE EXCEPTION 'workspace lookup authority denied' USING ERRCODE='insufficient_privilege';
  END IF;
  SELECT u.tenant_id INTO answer FROM public.users u WHERE u.id::text=p_actor_id;
  RETURN answer;
END $$;
REVOKE ALL ON FUNCTION app.workspace_actor_tenant(text) FROM PUBLIC, app, authenticated;
GRANT EXECUTE ON FUNCTION app.workspace_actor_tenant(text) TO workspace_bootstrap;
GRANT CREATE ON SCHEMA app TO workspace_provisioner;
ALTER FUNCTION app.workspace_actor_tenant(text) OWNER TO workspace_provisioner;
REVOKE CREATE ON SCHEMA app FROM workspace_provisioner;
