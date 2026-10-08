-- PLAN_70 Phase 3 D-23: drop public.rendered_results, the storage side of the photo
-- judgement chain that was removed in the same change (evaluate_manual_check,
-- PostgresRenderedResultStore, VisionDriver, build_vision_gateway).
-- Decision : docs/plans/PLAN_70_autonomous_manager_agent.md Phase 3, section 3.2 (D-23)
-- Report   : docs/release/plan70/phase3-triage/p3-triage-ba2.md (D-23/D-35)
-- Created  : 0009_exe01_rendered.sql (table, FORCE ROW LEVEL SECURITY, tenant_isolation
--            policy, grant to app); 0015_phase2_platform.sql added the tenant_jwt_isolation
--            policy to it.  Both policies go away with the table.
--
-- Forward-only.  Older migration files stay untouched (PLAN_70 decision 1): their
-- checksums are recorded in storeos_meta.schema_migrations.
-- No CASCADE on purpose: an unexpected dependent object must stop this migration instead
-- of disappearing silently.  No IF EXISTS on purpose: every environment applies
-- 0001..0177 first, so a wrong name has to fail loudly.
--
-- Rollback is a new migration that copies the original definition from 0009 plus the
-- tenant_jwt_isolation policy from 0015 (the policy loop at the 'rendered_results' entry).
-- Rows are not recoverable, which is why the guard below refuses to run on a non-empty table.

SET LOCAL lock_timeout = '5s';

-- Row guard.  FORCE ROW LEVEL SECURITY makes a role without BYPASSRLS see 0 rows with no
-- error, so row_security is switched off: such a role gets an error here instead of a
-- false 0.  Superuser and BYPASSRLS roles are not affected.
DO $$
DECLARE
  row_total bigint;
BEGIN
  PERFORM set_config('row_security', 'off', true);
  SELECT count(*) INTO row_total FROM public.rendered_results;
  IF row_total > 0 THEN
    RAISE EXCEPTION 'refusing to drop public.rendered_results: % row(s) present', row_total
      USING ERRCODE = '55000';
  END IF;
END
$$;

DROP TABLE public.rendered_results;
