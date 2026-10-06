-- U08: preserve immutable confirmation history, atomically replace only owned shifts.
-- Nullable provenance leaves historical rows untouched. Existing app column privileges
-- apply; no new role, credential, membership or grant is created.
ALTER TABLE shifts ADD COLUMN schedule_confirmation_id uuid NULL,
                   ADD COLUMN schedule_assignment_id text NULL;
ALTER TABLE schedule_confirmations ADD CONSTRAINT schedule_confirmation_store_identity
  UNIQUE (tenant_id,store_id,id);
ALTER TABLE shifts ADD CONSTRAINT shifts_schedule_confirmation_fk
  FOREIGN KEY (tenant_id,store_id,schedule_confirmation_id)
  REFERENCES schedule_confirmations(tenant_id,store_id,id);
ALTER TABLE shifts ADD CONSTRAINT shifts_schedule_provenance_paired CHECK (
  (schedule_confirmation_id IS NULL AND schedule_assignment_id IS NULL)
  OR (schedule_confirmation_id IS NOT NULL AND schedule_assignment_id IS NOT NULL
      AND btrim(schedule_assignment_id) <> '')
);
CREATE UNIQUE INDEX schedule_confirmation_version_once_idx
  ON schedule_confirmations(tenant_id,cycle_id,draft_version);

CREATE OR REPLACE FUNCTION app.validate_schedule_cycle_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'planning'
       OR NEW.current_draft_version <> 0
       OR NEW.confirmed_version IS NOT NULL THEN
      RAISE EXCEPTION 'schedule cycle must begin as an unconfirmed planning row'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;

  IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.store_id IS DISTINCT FROM OLD.store_id
     OR NEW.week_start IS DISTINCT FROM OLD.week_start
     OR NEW.timezone IS DISTINCT FROM OLD.timezone
     OR NEW.input_deadline IS DISTINCT FROM OLD.input_deadline
     OR NEW.planning_deadline IS DISTINCT FROM OLD.planning_deadline
     OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
     OR NEW.created_by IS DISTINCT FROM OLD.created_by
     OR NEW.created_at IS DISTINCT FROM OLD.created_at
     OR NEW.updated_at < OLD.updated_at THEN
    RAISE EXCEPTION 'schedule cycle immutable fields cannot change'
      USING ERRCODE='42501';
  END IF;

  IF NEW.status = 'draft_ready'
     AND NEW.current_draft_version = OLD.current_draft_version + 1
     AND NEW.confirmed_version IS NOT DISTINCT FROM OLD.confirmed_version THEN
    RETURN NEW;
  END IF;

  IF OLD.status IN ('draft_ready','approval_required')
     AND (OLD.confirmed_version IS NULL
          OR OLD.confirmed_version < OLD.current_draft_version)
     AND NEW.status = 'confirmed'
     AND NEW.current_draft_version = OLD.current_draft_version
     AND NEW.confirmed_version = OLD.current_draft_version THEN
    RETURN NEW;
  END IF;

  RAISE EXCEPTION 'schedule cycle update is not an allowed draft or confirmation CAS'
    USING ERRCODE='42501';
END
$$;

