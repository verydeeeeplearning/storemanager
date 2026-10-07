-- PLAN_70 Phase 2: drop DB objects that no running code path reads or writes.
-- Inventory : docs/release/plan70/dead-code-inventory-20261007.md  (3.6, 4.6)
-- Manifest  : docs/release/plan70/phase2-manifests/p2-manifest-db.md
--
-- Forward-only.  Older migration files stay untouched (PLAN_70 decision 1): their
-- checksums are recorded in storeos_meta.schema_migrations.
-- Order: guard, functions, tables (the objects dropped here have no views).  Triggers
-- that were bound to a dropped table (0117 fences on sessions) go away with the table.
-- No CASCADE on purpose: an unexpected dependent object must stop this migration
-- instead of disappearing silently.  No IF EXISTS on purpose: every environment applies
-- 0001..0176 first, so a wrong name or argument list has to fail loudly.
--
-- Kept on purpose (live readers, other PLAN_70 phases, or a pending decision):
--   rendered_results (rendered_result_store.py is tied to deferred photo judgement B6f),
--   inner_model_results and the inner model replay functions and trigger (P2-Q8),
--   app.heartbeat_sandbox_execution_v2 and every other *_v2 sandbox function (P2-Q8),
--   pos_connections, review_connections, telemetry, labor_calcs (D-45),
--   autonomy_state, delegation_policy_revocations, every soft memory object, and
--   every manager_* and agent_* object.
--
-- Rollback is a new migration that copies the original definitions: 0001:192-211
-- (sessions, messages), 0015:85-93 and 0015:268-277 (break_glass_grants,
-- tax_review_packages) plus their RLS policies, 0013:11-31 (payment_obligations),
-- 0014:9-30 (sales_snapshots), 0040 and 0045:619-785 (sandbox v1 wrappers).  Rows are
-- not recoverable, which is why the guard below refuses to run on a non-empty table.

SET LOCAL lock_timeout = '5s';

-- Group 0. Row guard.  FORCE ROW LEVEL SECURITY makes a role without BYPASSRLS see
-- 0 rows with no error, so row_security is switched off: such a role gets an error
-- here instead of a false 0.  Superuser and BYPASSRLS roles are not affected.
DO $$
DECLARE
  target_table text;
  row_total bigint;
BEGIN
  PERFORM set_config('row_security', 'off', true);
  FOREACH target_table IN ARRAY ARRAY[
    'messages', 'sessions', 'break_glass_grants', 'tax_review_packages',
    'sales_snapshots', 'payment_obligations'
  ] LOOP
    EXECUTE format('SELECT count(*) FROM public.%I', target_table) INTO row_total;
    IF row_total > 0 THEN
      RAISE EXCEPTION 'refusing to drop public.%: % row(s) present', target_table, row_total
        USING ERRCODE = '55000';
    END IF;
  END LOOP;
END
$$;

-- Group C. sandbox v1 wrappers.  0045 kept them for rolling deploys; the application
-- calls only the *_v2 functions (src/infrastructure/sandbox/remote.py).
DROP FUNCTION app.admit_sandbox_execution(
  uuid, uuid, uuid, text, text, text, text, text, jsonb, jsonb, jsonb, text, text, uuid, integer
);
DROP FUNCTION app.heartbeat_sandbox_execution(uuid, uuid, text, uuid, integer);
DROP FUNCTION app.record_sandbox_teardown(uuid, uuid, text, uuid, text);
DROP FUNCTION app.finalize_sandbox_execution(
  uuid, uuid, text, uuid, text, text, jsonb, text, jsonb
);
DROP FUNCTION app.recover_sandbox_execution(uuid, uuid, text, uuid);

-- Group A. scaffolding tables (child first: messages references sessions).
DROP TABLE public.messages;
DROP TABLE public.sessions;
DROP TABLE public.break_glass_grants;
DROP TABLE public.tax_review_packages;

-- Group B. tables whose only writers were modules that no entry point imports any more
-- (ingest_sales_from_source, notify_payment_obligation were removed in PLAN_70 C2, C9).
DROP TABLE public.sales_snapshots;
DROP TABLE public.payment_obligations;
