-- PLAN_40 WP4-B / F04: append-only attendance correction and dispute ledger.
-- Original attendance rows remain immutable; accepted changes are represented by
-- a chained A2 decision event and consumed only by read projections.

ALTER TABLE attendance_records
  ADD CONSTRAINT attendance_records_tenant_store_id_unique
  UNIQUE (tenant_id, store_id, id);

CREATE TABLE attendance_corrections (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  staff_id text NOT NULL CHECK (btrim(staff_id) <> ''),
  original_attendance_id uuid NOT NULL,
  proposed_change jsonb NOT NULL CHECK (
    jsonb_typeof(proposed_change) = 'object' AND proposed_change <> '{}'::jsonb
  ),
  reason text NOT NULL CHECK (btrim(reason) <> ''),
  evidence_refs text[] NOT NULL DEFAULT '{}',
  payroll_impact boolean NOT NULL DEFAULT true CHECK (payroll_impact),
  approval_contract text NOT NULL DEFAULT 'A2' CHECK (approval_contract = 'A2'),
  preview_hash text NOT NULL CHECK (preview_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  requested_by text NOT NULL CHECK (btrim(requested_by) <> ''),
  requested_role text NOT NULL CHECK (
    requested_role IN ('owner','hq_admin','store_manager','staff')
  ),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, store_id, original_attendance_id)
    REFERENCES attendance_records(tenant_id, store_id, id),
  CHECK (array_position(evidence_refs, NULL) IS NULL)
);

CREATE INDEX attendance_corrections_subject_idx
  ON attendance_corrections (tenant_id, store_id, staff_id, created_at, id);

CREATE TABLE attendance_correction_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  correction_id uuid NOT NULL,
  sequence integer NOT NULL CHECK (sequence > 0),
  event_type text NOT NULL CHECK (
    event_type IN ('requested','approved','rejected','withdrawn','disputed')
  ),
  resulting_state text NOT NULL CHECK (
    resulting_state IN ('pending','approved','rejected','withdrawn','disputed')
  ),
  actor_id text NOT NULL CHECK (btrim(actor_id) <> ''),
  actor_role text NOT NULL CHECK (
    actor_role IN ('owner','hq_admin','store_manager','staff')
  ),
  reason text NOT NULL CHECK (btrim(reason) <> ''),
  evidence_refs text[] NOT NULL DEFAULT '{}',
  decision_ref text NULL,
  supersedes_event_id uuid NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, correction_id, sequence),
  FOREIGN KEY (tenant_id, correction_id)
    REFERENCES attendance_corrections(tenant_id, id),
  FOREIGN KEY (tenant_id, supersedes_event_id)
    REFERENCES attendance_correction_events(tenant_id, id),
  CHECK (array_position(evidence_refs, NULL) IS NULL),
  CHECK (
    (event_type = 'requested' AND resulting_state = 'pending')
    OR (event_type = 'approved' AND resulting_state = 'approved')
    OR (event_type = 'rejected' AND resulting_state = 'rejected')
    OR (event_type = 'withdrawn' AND resulting_state = 'withdrawn')
    OR (event_type = 'disputed' AND resulting_state = 'disputed')
  ),
  CHECK (
    (event_type IN ('approved','rejected') AND decision_ref ~ '^a2:[0-9a-f]{64}$')
    OR (event_type NOT IN ('approved','rejected') AND decision_ref IS NULL)
  )
);

CREATE INDEX attendance_correction_events_timeline_idx
  ON attendance_correction_events (tenant_id, correction_id, sequence, id);

CREATE OR REPLACE FUNCTION app.validate_attendance_correction_event_chain()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  correction attendance_corrections%ROWTYPE;
  prior_state text;
BEGIN
  SELECT * INTO correction FROM attendance_corrections c
  WHERE c.tenant_id = NEW.tenant_id AND c.id = NEW.correction_id;
  IF NOT FOUND OR correction.store_id IS DISTINCT FROM NEW.store_id THEN
    RAISE EXCEPTION 'attendance correction event store scope mismatch'
      USING ERRCODE='23503';
  END IF;
  IF NEW.sequence = 1 THEN
    IF NEW.event_type <> 'requested'
       OR NEW.resulting_state <> 'pending'
       OR NEW.supersedes_event_id IS NOT NULL
       OR NEW.actor_id IS DISTINCT FROM correction.requested_by
       OR NEW.actor_role IS DISTINCT FROM correction.requested_role THEN
      RAISE EXCEPTION 'attendance correction must begin with requested'
        USING ERRCODE='23514';
    END IF;
  ELSE
    SELECT prior.resulting_state INTO prior_state
    FROM attendance_correction_events prior
    WHERE prior.tenant_id = NEW.tenant_id
      AND prior.correction_id = NEW.correction_id
      AND prior.id = NEW.supersedes_event_id
      AND prior.sequence = NEW.sequence - 1;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'attendance correction event chain is not contiguous'
        USING ERRCODE='23503';
    END IF;
    IF NOT (
      (prior_state = 'pending' AND NEW.event_type IN ('approved','rejected','withdrawn'))
      OR (prior_state IN ('approved','rejected') AND NEW.event_type = 'disputed')
      OR (prior_state = 'disputed' AND NEW.event_type IN ('approved','rejected'))
    ) THEN
      RAISE EXCEPTION 'invalid attendance correction transition'
        USING ERRCODE='23514';
    END IF;
    IF NEW.event_type IN ('approved','rejected') AND (
      NEW.actor_role NOT IN ('owner','hq_admin','store_manager')
      OR NEW.actor_id = correction.requested_by
    ) THEN
      RAISE EXCEPTION 'A2 attendance correction requires maker-checker review'
        USING ERRCODE='42501';
    END IF;
    IF NEW.event_type = 'disputed' AND (
      NEW.actor_role <> 'staff' OR NEW.actor_id <> correction.staff_id
    ) THEN
      RAISE EXCEPTION 'only the employee subject may dispute a correction'
        USING ERRCODE='42501';
    END IF;
    IF NEW.event_type = 'withdrawn' AND NEW.actor_id <> correction.requested_by THEN
      RAISE EXCEPTION 'only the requester may withdraw a correction'
        USING ERRCODE='42501';
    END IF;
  END IF;
  RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION app.reject_attendance_correction_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'attendance correction ledger is append-only' USING ERRCODE='42501';
END
$$;

CREATE TRIGGER validate_attendance_correction_event_chain
  BEFORE INSERT ON attendance_correction_events
  FOR EACH ROW EXECUTE FUNCTION app.validate_attendance_correction_event_chain();
CREATE TRIGGER attendance_correction_request_append_only
  BEFORE UPDATE OR DELETE ON attendance_corrections
  FOR EACH ROW EXECUTE FUNCTION app.reject_attendance_correction_mutation();
CREATE TRIGGER attendance_correction_event_append_only
  BEFORE UPDATE OR DELETE ON attendance_correction_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_attendance_correction_mutation();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['attendance_corrections','attendance_correction_events'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_select ON %I FOR SELECT TO app '
      'USING (tenant_id = app.current_tenant_id())', t
    );
    EXECUTE format(
      'CREATE POLICY tenant_insert ON %I FOR INSERT TO app '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
  END LOOP;
END
$$;

GRANT SELECT,INSERT ON attendance_corrections,attendance_correction_events TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON attendance_corrections,attendance_correction_events FROM app;
REVOKE ALL ON FUNCTION app.validate_attendance_correction_event_chain() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.reject_attendance_correction_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_attendance_correction_event_chain() TO app;
GRANT EXECUTE ON FUNCTION app.reject_attendance_correction_mutation() TO app;
