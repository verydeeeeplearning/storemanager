-- A pre-start assignment edit is not an implicit open.
-- Preserve 0062 identity/CAS/time/terminal/completion checks and existing ACLs.
-- Only the scheduled branch changes: a matching manager audit and the updated
-- assignment must exist. Generation/history agreement rejects an audit-only
-- forgery, including one targeting the already-current assignee after prior edits.
-- The existing item trigger still validates every assignment generation change.
CREATE OR REPLACE FUNCTION app.validate_operation_session_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.store_id IS DISTINCT FROM OLD.store_id
     OR NEW.session_id IS DISTINCT FROM OLD.session_id
     OR NEW.operation_kind IS DISTINCT FROM OLD.operation_kind
     OR NEW.business_date IS DISTINCT FROM OLD.business_date
     OR NEW.template_id IS DISTINCT FROM OLD.template_id
     OR NEW.template_version IS DISTINCT FROM OLD.template_version
     OR NEW.template_sha256 IS DISTINCT FROM OLD.template_sha256
     OR NEW.template_snapshot IS DISTINCT FROM OLD.template_snapshot
     OR NEW.due_at IS DISTINCT FROM OLD.due_at
     OR NEW.created_at IS DISTINCT FROM OLD.created_at
     OR NEW.version <> OLD.version + 1
     OR NEW.updated_at < OLD.updated_at THEN
    RAISE EXCEPTION 'operation session identity is frozen and updates require CAS'
      USING ERRCODE='42501';
  END IF;
  IF NOT (CASE OLD.lifecycle
    WHEN 'scheduled' THEN (
      NEW.lifecycle IN ('open','cancelled')
      OR (NEW.lifecycle='scheduled'
        AND COALESCE(app.f02_has_store_role(
          NEW.store_id,ARRAY['owner','hq_admin','store_manager']),false)
        AND EXISTS (
          SELECT 1 FROM public.operation_session_audit_events audit
          JOIN public.operation_session_items item
            ON item.tenant_id=audit.tenant_id AND item.store_id=audit.store_id
            AND item.session_id=audit.session_id AND item.item_id=audit.item_id
          WHERE audit.tenant_id=NEW.tenant_id AND audit.store_id=NEW.store_id
            AND audit.session_id=NEW.session_id AND audit.event_type='manager_reassigned'
            AND audit.actor_ref=app.current_actor_id()
            AND audit.from_session_version=OLD.version AND audit.to_session_version=NEW.version
            AND audit.previous_assignee_id<>audit.new_assignee_id
            AND item.assignee_id=audit.new_assignee_id AND item.status='missing'
            AND item.assignment_generation=1+(
              SELECT count(*) FROM public.operation_session_audit_events history
              WHERE history.tenant_id=item.tenant_id AND history.store_id=item.store_id
                AND history.session_id=item.session_id AND history.item_id=item.item_id
                AND history.event_type='manager_reassigned'
                AND history.to_session_version<=NEW.version
            )
        )
      )
    )
    WHEN 'open' THEN (NEW.lifecycle IN ('collecting','assessing','exception','cancelled'))
    WHEN 'collecting' THEN (NEW.lifecycle IN ('collecting','assessing','exception','cancelled'))
    WHEN 'assessing' THEN (NEW.lifecycle IN ('collecting','assessing','exception','closed','cancelled'))
    WHEN 'exception' THEN (NEW.lifecycle IN ('collecting','assessing','exception','closed','cancelled'))
    ELSE false
  END) THEN
    RAISE EXCEPTION 'illegal operation session lifecycle transition'
      USING ERRCODE='42501';
  END IF;
  IF OLD.opened_at IS NOT NULL AND NEW.opened_at IS DISTINCT FROM OLD.opened_at THEN
    RAISE EXCEPTION 'operation session opened_at is immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.lifecycle = 'open' AND NEW.opened_at IS NULL THEN
    RAISE EXCEPTION 'open operation session requires opened_at' USING ERRCODE='42501';
  END IF;
  IF NEW.lifecycle = 'closed' AND EXISTS (
    SELECT 1 FROM operation_session_items item
    WHERE item.tenant_id=NEW.tenant_id AND item.store_id=NEW.store_id
      AND item.session_id=NEW.session_id AND item.status NOT IN ('done','waived')
  ) THEN
    RAISE EXCEPTION 'operation session completion contract is not satisfied'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END;
$$;

