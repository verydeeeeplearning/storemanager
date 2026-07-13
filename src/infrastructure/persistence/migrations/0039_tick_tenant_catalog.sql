-- Expose only the tenant identifiers needed by the global /tick scheduler.
-- The API runtime keeps the tenant-scoped app role and never receives an admin DSN.

CREATE OR REPLACE FUNCTION app.list_tick_tenants()
RETURNS TABLE(tenant_id uuid)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
  SELECT tenants.id
  FROM public.tenants
  ORDER BY tenants.id
$$;

REVOKE ALL ON FUNCTION app.list_tick_tenants() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.list_tick_tenants() TO app;
