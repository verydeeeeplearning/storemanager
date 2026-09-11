-- A staff projection may hide a predecessor assigned to another person.
-- Return only readiness for the caller's visible target; do not broaden item,
-- evidence or audit SELECT policies, or return another assignee's result.
CREATE OR REPLACE FUNCTION app.f02_operation_dependencies_satisfied(
  p_tenant_id uuid, p_store_id uuid, p_session_id uuid, p_item_id text
) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
DECLARE
  target_assignee text;
  session_version integer;
  pinned_template uuid;
  pinned_version integer;
  dependencies text[];
BEGIN
  IF p_tenant_id IS DISTINCT FROM app.current_tenant_id() THEN
    RETURN false;
  END IF;
  SELECT item.assignee_id,session.version,session.template_id,session.template_version
    INTO target_assignee,session_version,pinned_template,pinned_version
    FROM public.operation_session_items item
    JOIN public.operation_sessions session
      ON session.tenant_id=item.tenant_id AND session.store_id=item.store_id
      AND session.session_id=item.session_id
    WHERE item.tenant_id=p_tenant_id AND item.store_id=p_store_id
      AND item.session_id=p_session_id AND item.item_id=p_item_id;
  IF NOT FOUND OR NOT COALESCE((
    app.f02_has_store_role(p_store_id,ARRAY['owner','hq_admin','store_manager','auditor'])
    OR (app.f02_has_store_role(p_store_id,ARRAY['staff'])
      AND target_assignee=app.current_actor_id())
  ),false) THEN
    RETURN false;
  END IF;
  -- The parent FK binds this exact declaration version/SHA and 0130 seals its
  -- contents. JSON is an instruction snapshot, not dependency authority: raw
  -- SQL can supply a legacy array or omit rich JSON fields without changing FK.
  SELECT item.depends_on INTO dependencies FROM public.operation_template_items item
    WHERE item.tenant_id=p_tenant_id AND item.template_id=pinned_template
      AND item.template_version=pinned_version AND item.item_id=p_item_id;
  IF NOT FOUND THEN
    RETURN false;
  END IF;
  RETURN NOT EXISTS (
    SELECT 1
    FROM unnest(dependencies) AS dependency(value)
    WHERE NOT EXISTS (
      SELECT 1 FROM public.operation_session_items predecessor
      WHERE predecessor.tenant_id=p_tenant_id AND predecessor.store_id=p_store_id
        AND predecessor.session_id=p_session_id AND predecessor.item_id=dependency.value
        -- The existing UPDATE contract audits WAIVED, but historical/raw INSERT
        -- can contain a waiver status without an audit. Readiness requires the
        -- actual matching committed manager exception, never the status alone.
        AND (predecessor.status='done' OR (predecessor.status='waived' AND EXISTS (
          SELECT 1 FROM public.operation_session_audit_events audit
          WHERE audit.tenant_id=predecessor.tenant_id AND audit.store_id=predecessor.store_id
            AND audit.session_id=predecessor.session_id AND audit.item_id=predecessor.item_id
            AND audit.event_type='manager_waived' AND audit.reason_ref=predecessor.override_ref
            AND audit.previous_assignee_id=predecessor.assignee_id
            AND audit.to_session_version<=session_version
        )))
    )
  );
END $$;
REVOKE ALL ON FUNCTION app.f02_operation_dependencies_satisfied(uuid,uuid,uuid,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.f02_operation_dependencies_satisfied(uuid,uuid,uuid,text)
  TO app,authenticated;

-- All supported API changes already lock the parent before loading results.
-- Direct item writes acquire the same lock too: dependencies, waiver and
-- reassignment cannot race a successful DONE admission on a stale snapshot.
-- Direct SQL has already acquired the child tuple before this trigger runs.
-- NOWAIT makes that inverse lock order fail/retry instead of deadlocking an
-- API transaction that already holds the parent and needs the child tuple.
CREATE OR REPLACE FUNCTION app.guard_operation_item_dependencies()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  PERFORM 1 FROM public.operation_sessions session
    WHERE session.tenant_id=NEW.tenant_id AND session.store_id=NEW.store_id
      AND session.session_id=NEW.session_id FOR UPDATE NOWAIT;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'operation item dependencies are unavailable' USING ERRCODE='42501';
  END IF;
  IF NEW.status='done' AND NOT app.f02_operation_dependencies_satisfied(
    NEW.tenant_id,NEW.store_id,NEW.session_id,NEW.item_id
  ) THEN
    RAISE EXCEPTION 'operation item dependencies are unresolved' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.guard_operation_item_dependencies() FROM PUBLIC;
CREATE TRIGGER operation_session_items_dependencies
  AFTER INSERT OR UPDATE ON operation_session_items
  FOR EACH ROW EXECUTE FUNCTION app.guard_operation_item_dependencies();
