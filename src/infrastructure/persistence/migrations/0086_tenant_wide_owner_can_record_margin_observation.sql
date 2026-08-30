-- PLAN_54 C2 Phase 6: a signed-up owner could read the margin screen but not record it.
--
-- 0066 gave the NULL-store membership exemption to 'hq_admin' only. That matched the
-- authorization layer of the time. On 2026-08-17 the read layer widened: `owner` became
-- tenant-wide (`authz.TENANT_WIDE_ROLES_DEFAULT`) because onboarding's only membership
-- writer creates exactly one row per owner -- `store_id IS NULL`, role 'owner'. Store
-- scoped rows are created for invited staff, never for the owner who signed up.
--
-- So `GET /v1/finance/margins` answered 200 and the INSERT below raised 42501: the screen
-- showed a loss-making menu and recording it failed with an unexplained 500. The defect
-- stayed invisible because no production code called the observation endpoint at all --
-- C2 Phase 6 is what makes it reachable.
--
-- The exemption still names roles explicitly. `store_id IS NULL` is not a pass by itself:
-- a store_manager or staff row with a NULL store must keep failing.

CREATE OR REPLACE FUNCTION app.validate_margin_observation_insert()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
DECLARE observation jsonb;
BEGIN
  IF session_user <> 'app' THEN
    RETURN NEW;
  END IF;
  observation := to_jsonb(NEW);
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
     OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
     OR (TG_TABLE_NAME = 'margin_snapshots' AND (
       (observation ->> 'created_role') IS DISTINCT FROM app.current_actor_role()
       OR app.current_actor_role() NOT IN ('owner','hq_admin','store_manager')
       OR NOT EXISTS (
         SELECT 1 FROM tenant_memberships membership
         WHERE membership.tenant_id=NEW.tenant_id
           AND membership.user_id=app.current_actor_id()
           AND membership.role=app.current_actor_role()
           AND membership.status='active'
           AND (
             membership.store_id=NEW.store_id
             OR (membership.store_id IS NULL AND membership.role IN ('owner','hq_admin'))
           )
       )
     ))
     OR (TG_TABLE_NAME = 'margin_exceptions' AND NOT EXISTS (
       SELECT 1 FROM margin_snapshots snapshot
       WHERE snapshot.tenant_id=NEW.tenant_id
         AND snapshot.id=(observation ->> 'snapshot_id')::uuid
         AND snapshot.store_id=NEW.store_id
     ))
  THEN
    RAISE EXCEPTION 'margin observation requires scoped manager membership and parent evidence'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION app.validate_margin_observation_insert() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_margin_observation_insert() TO app;
