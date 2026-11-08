-- Repair legacy installers that were applied before managed-PG compatibility.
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
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='app' AND NOT rolsuper AND NOT rolbypassrls) THEN
    RAISE EXCEPTION 'runtime app role must not bypass RLS' USING ERRCODE='insufficient_privilege';
  END IF;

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
