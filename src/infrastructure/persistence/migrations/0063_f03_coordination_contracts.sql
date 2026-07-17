-- PLAN_40 WP5 / F03 P2-P5: immutable self-input, coordination evidence, and
-- approval preparation. No shift commit, notification send, or contact effect.

CREATE TABLE schedule_availability_versions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  cycle_id uuid NOT NULL,
  staff_id text NOT NULL CHECK (btrim(staff_id) <> ''),
  version integer NOT NULL CHECK (version > 0),
  available_windows jsonb NOT NULL CHECK (jsonb_typeof(available_windows) = 'array'),
  unavailable_windows jsonb NOT NULL CHECK (jsonb_typeof(unavailable_windows) = 'array'),
  preferences jsonb NOT NULL CHECK (jsonb_typeof(preferences) = 'object'),
  source text NOT NULL DEFAULT 'employee_self' CHECK (source = 'employee_self'),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, cycle_id, staff_id, version),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, cycle_id) REFERENCES schedule_cycles(tenant_id, id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, staff_id) REFERENCES staff(tenant_id, staff_id),
  CHECK (created_by = staff_id)
);
CREATE INDEX schedule_availability_latest_idx
  ON schedule_availability_versions (tenant_id, cycle_id, staff_id, version DESC);

CREATE TABLE schedule_vacancy_artifacts (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  vacancy_id uuid NOT NULL,
  artifact_kind text NOT NULL CHECK (artifact_kind IN (
    'candidate_snapshot','candidate_response','withdrawal','employee_objection',
    'fairness_review','contact_bundle','selection_proposal'
  )),
  subject_staff_id text NULL CHECK (
    subject_staff_id IS NULL OR btrim(subject_staff_id) <> ''
  ),
  actor_id text NOT NULL CHECK (btrim(actor_id) <> ''),
  actor_role text NOT NULL CHECK (
    actor_role IN ('owner','hq_admin','store_manager','staff','auditor')
  ),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  risk_tier text NOT NULL CHECK (risk_tier IN ('R1','R2','R3')),
  approval_contract text NOT NULL CHECK (approval_contract IN ('NONE','A1')),
  effect_capability text NOT NULL DEFAULT 'PROPOSAL_ONLY'
    CHECK (effect_capability = 'PROPOSAL_ONLY'),
  external_effect_count integer NOT NULL DEFAULT 0 CHECK (external_effect_count = 0),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, vacancy_id) REFERENCES schedule_vacancies(tenant_id, id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (
    artifact_kind NOT IN ('candidate_response','withdrawal','employee_objection')
    OR (subject_staff_id IS NOT NULL AND actor_id = subject_staff_id AND actor_role = 'staff')
  ),
  CHECK (
    (artifact_kind = 'contact_bundle' AND approval_contract = 'A1' AND risk_tier = 'R3')
    OR (artifact_kind <> 'contact_bundle')
  )
);
CREATE INDEX schedule_vacancy_artifact_timeline_idx
  ON schedule_vacancy_artifacts (tenant_id, vacancy_id, created_at, id);

CREATE TABLE schedule_approval_preparations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  cycle_id uuid NOT NULL,
  draft_id uuid NOT NULL,
  draft_version integer NOT NULL CHECK (draft_version > 0),
  draft_payload_hash text NOT NULL CHECK (draft_payload_hash ~ '^[0-9a-f]{64}$'),
  input_watermark text NOT NULL CHECK (btrim(input_watermark) <> ''),
  recipient_ids text[] NOT NULL CHECK (
    cardinality(recipient_ids) BETWEEN 1 AND 49
    AND array_position(recipient_ids, NULL) IS NULL
  ),
  channel text NOT NULL CHECK (channel IN ('app','kakao_alimtalk')),
  expected_cost_krw integer NOT NULL CHECK (expected_cost_krw >= 0),
  execute_before timestamptz NOT NULL,
  step_payloads jsonb NOT NULL CHECK (
    jsonb_typeof(step_payloads) = 'array'
    AND jsonb_array_length(step_payloads) BETWEEN 2 AND 50
  ),
  aggregate_steps jsonb NOT NULL CHECK (
    jsonb_typeof(aggregate_steps) = 'array'
    AND jsonb_array_length(aggregate_steps) BETWEEN 2 AND 50
  ),
  aggregate_payload_hash text NOT NULL
    CHECK (aggregate_payload_hash ~ '^[0-9a-f]{64}$'),
  risk_tier text NOT NULL DEFAULT 'R3' CHECK (risk_tier = 'R3'),
  approval_contract text NOT NULL DEFAULT 'A1' CHECK (approval_contract = 'A1'),
  runtime_linkage_status text NOT NULL DEFAULT 'unavailable'
    CHECK (runtime_linkage_status = 'unavailable'),
  runtime_linkage_reason text NOT NULL CHECK (btrim(runtime_linkage_reason) <> ''),
  effect_capability text NOT NULL DEFAULT 'PROPOSAL_ONLY'
    CHECK (effect_capability = 'PROPOSAL_ONLY'),
  external_effect_count integer NOT NULL DEFAULT 0 CHECK (external_effect_count = 0),
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  prepared_by text NOT NULL CHECK (btrim(prepared_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, cycle_id) REFERENCES schedule_cycles(tenant_id, id),
  FOREIGN KEY (tenant_id, draft_id) REFERENCES schedule_draft_versions(tenant_id, id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (execute_before > created_at)
);

CREATE TRIGGER schedule_availability_versions_append_only
  BEFORE UPDATE OR DELETE ON schedule_availability_versions
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
CREATE TRIGGER schedule_vacancy_artifacts_append_only
  BEFORE UPDATE OR DELETE ON schedule_vacancy_artifacts
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
CREATE TRIGGER schedule_approval_preparations_append_only
  BEFORE UPDATE OR DELETE ON schedule_approval_preparations
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'schedule_availability_versions',
    'schedule_vacancy_artifacts',
    'schedule_approval_preparations'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_app_access ON %I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
  END LOOP;
END
$$;

CREATE POLICY schedule_availability_self_access ON schedule_availability_versions
  FOR ALL TO authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND staff_id = app.current_actor_id()
  )
  WITH CHECK (
    tenant_id = app.current_tenant_id()
    AND staff_id = app.current_actor_id()
    AND created_by = app.current_actor_id()
  );
CREATE POLICY schedule_vacancy_artifact_self_read ON schedule_vacancy_artifacts
  FOR SELECT TO authenticated
  USING (
    tenant_id = app.current_tenant_id()
    AND subject_staff_id = app.current_actor_id()
  );

GRANT SELECT,INSERT ON schedule_availability_versions TO app,authenticated;
GRANT SELECT,INSERT ON schedule_vacancy_artifacts TO app;
GRANT SELECT ON schedule_vacancy_artifacts TO authenticated;
GRANT SELECT,INSERT ON schedule_approval_preparations TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON schedule_availability_versions,
  schedule_vacancy_artifacts,schedule_approval_preparations FROM app,authenticated;

COMMENT ON TABLE schedule_availability_versions IS
  'Immutable employee-self availability versions; missing rows never imply availability';
COMMENT ON TABLE schedule_vacancy_artifacts IS
  'Immutable candidate evidence, self responses, objections, reviews, and A1 previews';
COMMENT ON TABLE schedule_approval_preparations IS
  'Exact R3/A1 aggregate saga plans; runtime linkage remains fail-closed until a durable run owns it';
