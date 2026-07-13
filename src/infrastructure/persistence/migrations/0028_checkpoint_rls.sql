-- PLAN_39 M0.4 -- tenant isolation for LangGraph PostgresSaver tables.
--
-- PostgresSaver creates its tables in setup(), which can run after Store OS
-- migrations.  This migration therefore installs an idempotent admin-only
-- policy installer and invokes it for already-created tables.  The deploy
-- setup step invokes it again immediately after PostgresSaver.setup().

CREATE OR REPLACE FUNCTION public.storeos_checkpoint_thread_tenant(value text)
RETURNS uuid
LANGUAGE plpgsql
IMMUTABLE
STRICT
PARALLEL SAFE
AS $$
DECLARE
  parts text[];
  parsed_tenant uuid;
  parsed_run uuid;
BEGIN
  parts := string_to_array(value, ':');
  IF cardinality(parts) <> 2 OR parts[1] = '' OR parts[2] = '' THEN
    RETURN NULL;
  END IF;

  parsed_tenant := parts[1]::uuid;
  parsed_run := parts[2]::uuid;
  IF parts[1] <> parsed_tenant::text OR parts[2] <> parsed_run::text THEN
    RETURN NULL;
  END IF;
  RETURN parsed_tenant;
EXCEPTION
  WHEN invalid_text_representation THEN
    RETURN NULL;
END
$$;

CREATE OR REPLACE FUNCTION public.storeos_checkpoint_current_tenant()
RETURNS uuid
LANGUAGE plpgsql
STABLE
PARALLEL SAFE
AS $$
DECLARE
  value text;
  parsed uuid;
BEGIN
  value := current_setting('app.tenant_id', true);
  IF value IS NULL OR value = '' THEN
    RETURN NULL;
  END IF;
  parsed := value::uuid;
  IF value <> parsed::text THEN
    RETURN NULL;
  END IF;
  RETURN parsed;
EXCEPTION
  WHEN invalid_text_representation THEN
    RETURN NULL;
END
$$;

REVOKE ALL ON FUNCTION public.storeos_checkpoint_thread_tenant(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.storeos_checkpoint_current_tenant() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.storeos_checkpoint_thread_tenant(text) TO app;
GRANT EXECUTE ON FUNCTION public.storeos_checkpoint_current_tenant() TO app;

CREATE OR REPLACE FUNCTION public.storeos_install_checkpoint_rls()
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
  table_name text;
BEGIN
  -- Runtime credentials must never bypass RLS.  Setup is performed by the
  -- migration/admin role; the app role only receives row-level DML grants.
  ALTER ROLE app NOBYPASSRLS;

  FOREACH table_name IN ARRAY ARRAY[
    'checkpoints', 'checkpoint_writes', 'checkpoint_blobs'
  ]
  LOOP
    IF to_regclass(format('public.%I', table_name)) IS NULL THEN
      CONTINUE;
    END IF;

    EXECUTE format(
      'ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name
    );
    EXECUTE format(
      'ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', table_name
    );
    EXECUTE format(
      'DROP POLICY IF EXISTS storeos_checkpoint_tenant_isolation ON public.%I',
      table_name
    );
    EXECUTE format(
      'CREATE POLICY storeos_checkpoint_tenant_isolation ON public.%I '
      'FOR ALL '
      'USING ('
      '  public.storeos_checkpoint_thread_tenant(thread_id) '
      '    = public.storeos_checkpoint_current_tenant()'
      ') '
      'WITH CHECK ('
      '  public.storeos_checkpoint_thread_tenant(thread_id) '
      '    = public.storeos_checkpoint_current_tenant()'
      ')',
      table_name
    );
    EXECUTE format(
      'REVOKE ALL ON TABLE public.%I FROM app', table_name
    );
    EXECUTE format(
      'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.%I TO app',
      table_name
    );
  END LOOP;
END
$$;

REVOKE ALL ON FUNCTION public.storeos_install_checkpoint_rls() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.storeos_install_checkpoint_rls() FROM app;

-- No-op when PostgresSaver.setup() has not created the tables yet.
SELECT public.storeos_install_checkpoint_rls();
