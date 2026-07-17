-- PLAN_40 WP5 / F03: local schedule-cycle, immutable draft and vacancy proposals.
-- Confirm/share/contact execution intentionally remains outside this migration.

ALTER TABLE shifts
  ADD CONSTRAINT shifts_tenant_id_id_store_id_key
  UNIQUE (tenant_id, store_id, id);

CREATE TABLE schedule_cycles (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  week_start date NOT NULL CHECK (extract(isodow FROM week_start) = 1),
  timezone text NOT NULL CHECK (btrim(timezone) <> ''),
  status text NOT NULL DEFAULT 'planning' CHECK (
    status IN ('planning','draft_ready','approval_required','confirmed','cancelled')
  ),
  current_draft_version integer NOT NULL DEFAULT 0 CHECK (current_draft_version >= 0),
  confirmed_version integer NULL CHECK (confirmed_version IS NULL OR confirmed_version > 0),
  input_deadline timestamptz NULL,
  planning_deadline timestamptz NULL,
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, week_start),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (
    (status = 'confirmed' AND confirmed_version IS NOT NULL)
    OR (status <> 'confirmed')
  )
);

CREATE TABLE schedule_draft_versions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  cycle_id uuid NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  base_version integer NOT NULL CHECK (base_version >= 0),
  assignments jsonb NOT NULL CHECK (jsonb_typeof(assignments) = 'array'),
  uncovered_slots jsonb NOT NULL CHECK (jsonb_typeof(uncovered_slots) = 'array'),
  hard_violations jsonb NOT NULL CHECK (jsonb_typeof(hard_violations) = 'array'),
  soft_tradeoffs jsonb NOT NULL CHECK (jsonb_typeof(soft_tradeoffs) = 'array'),
  diff jsonb NOT NULL CHECK (jsonb_typeof(diff) = 'object'),
  input_watermark text NOT NULL CHECK (btrim(input_watermark) <> ''),
  ruleset_version text NOT NULL CHECK (btrim(ruleset_version) <> ''),
  blocking_inputs text[] NOT NULL DEFAULT '{staff_availability}',
  approval_ready boolean NOT NULL DEFAULT false,
  source_mode text NOT NULL DEFAULT 'USER_INPUT' CHECK (source_mode = 'USER_INPUT'),
  effect_capability text NOT NULL DEFAULT 'PROPOSAL_ONLY'
    CHECK (effect_capability = 'PROPOSAL_ONLY'),
  approval_contract text NOT NULL DEFAULT 'A1' CHECK (approval_contract = 'A1'),
  execution_status text NOT NULL DEFAULT 'approval_required'
    CHECK (execution_status = 'approval_required'),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, cycle_id, version),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, cycle_id) REFERENCES schedule_cycles(tenant_id, id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (array_position(blocking_inputs, NULL) IS NULL)
);
CREATE INDEX schedule_draft_versions_latest_idx
  ON schedule_draft_versions (tenant_id, store_id, cycle_id, version DESC);

CREATE TABLE schedule_vacancies (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  affected_shift_id uuid NOT NULL,
  attendance_record_id uuid NOT NULL,
  absence_evidence_ref text NOT NULL CHECK (btrim(absence_evidence_ref) <> ''),
  staff_id text NOT NULL CHECK (btrim(staff_id) <> ''),
  shift_start_at timestamptz NOT NULL,
  shift_end_at timestamptz NOT NULL,
  reason text NOT NULL DEFAULT 'confirmed_absence' CHECK (reason = 'confirmed_absence'),
  state text NOT NULL DEFAULT 'detected' CHECK (state = 'detected'),
  candidate_order jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(candidate_order) = 'array'),
  contact_state text NOT NULL DEFAULT 'not_prepared' CHECK (contact_state = 'not_prepared'),
  blocking_inputs text[] NOT NULL DEFAULT '{availability_submissions}',
  effect_capability text NOT NULL DEFAULT 'PROPOSAL_ONLY'
    CHECK (effect_capability = 'PROPOSAL_ONLY'),
  approval_contract text NOT NULL DEFAULT 'A1' CHECK (approval_contract = 'A1'),
  execution_status text NOT NULL DEFAULT 'approval_required'
    CHECK (execution_status = 'approval_required'),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  detected_by text NOT NULL CHECK (btrim(detected_by) <> ''),
  detected_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, attendance_record_id, affected_shift_id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, store_id, affected_shift_id)
    REFERENCES shifts(tenant_id, store_id, id),
  FOREIGN KEY (tenant_id, store_id, attendance_record_id)
    REFERENCES attendance_records(tenant_id, store_id, id),
  CHECK (shift_end_at > shift_start_at),
  CHECK (array_position(blocking_inputs, NULL) IS NULL)
);
CREATE INDEX schedule_vacancies_range_idx
  ON schedule_vacancies (tenant_id, store_id, shift_start_at, id);

CREATE OR REPLACE FUNCTION app.reject_schedule_proposal_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'schedule draft and vacancy proposals are append-only'
    USING ERRCODE='42501';
END
$$;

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
     OR NEW.confirmed_version IS DISTINCT FROM OLD.confirmed_version
     OR NEW.status <> 'draft_ready'
     OR NEW.current_draft_version <> OLD.current_draft_version + 1
     OR NEW.updated_at < OLD.updated_at THEN
    RAISE EXCEPTION 'schedule cycle update is limited to one proposal CAS step'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER schedule_draft_versions_append_only
  BEFORE UPDATE OR DELETE ON schedule_draft_versions
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
CREATE TRIGGER schedule_vacancies_append_only
  BEFORE UPDATE OR DELETE ON schedule_vacancies
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
CREATE TRIGGER schedule_cycle_cas_only
  BEFORE INSERT OR UPDATE ON schedule_cycles
  FOR EACH ROW EXECUTE FUNCTION app.validate_schedule_cycle_update();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['schedule_cycles','schedule_draft_versions','schedule_vacancies'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
  END LOOP;
END
$$;

GRANT SELECT,INSERT,UPDATE ON schedule_cycles TO app;
GRANT SELECT,INSERT ON schedule_draft_versions,schedule_vacancies TO app;
REVOKE DELETE,TRUNCATE ON schedule_cycles FROM app;
REVOKE UPDATE,DELETE,TRUNCATE ON schedule_draft_versions,schedule_vacancies FROM app;
REVOKE ALL ON FUNCTION app.reject_schedule_proposal_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.reject_schedule_proposal_mutation() TO app;
REVOKE ALL ON FUNCTION app.validate_schedule_cycle_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_schedule_cycle_update() TO app;
