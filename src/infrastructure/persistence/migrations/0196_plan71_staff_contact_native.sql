-- PLAN70 Phase7 7.4/7.5 + decision 7: native staff contact preparation, approval evidence and
-- the 22:00-08:00 KST hold rule. Grants no principal, role, credential or external channel.
-- Existing 0157..0166 objects, v1/v2 payloads and their hashes are untouched.

-- Hold rule. `staff_contact_dispatch_now` is the single native clock; production returns the DB
-- clock. Only the schema owner can replace it, so a fixed instant in a test cannot be set by `app`.
CREATE OR REPLACE FUNCTION app.staff_contact_dispatch_now()
RETURNS timestamptz LANGUAGE sql VOLATILE SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$ SELECT clock_timestamp() $$;

CREATE OR REPLACE FUNCTION app.staff_contact_quiet(moment timestamptz)
RETURNS boolean LANGUAGE sql IMMUTABLE STRICT SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
  SELECT (moment AT TIME ZONE 'Asia/Seoul')::time >= time '22:00'
      OR (moment AT TIME ZONE 'Asia/Seoul')::time < time '08:00'
$$;

CREATE OR REPLACE FUNCTION app.staff_contact_release_at(moment timestamptz)
RETURNS timestamptz LANGUAGE sql IMMUTABLE STRICT SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
  SELECT CASE
    WHEN NOT app.staff_contact_quiet(moment) THEN moment
    WHEN (moment AT TIME ZONE 'Asia/Seoul')::time >= time '22:00'
      THEN (((moment AT TIME ZONE 'Asia/Seoul')::date + 1)::timestamp + time '08:00')
           AT TIME ZONE 'Asia/Seoul'
    ELSE ((moment AT TIME ZONE 'Asia/Seoul')::date::timestamp + time '08:00')
         AT TIME ZONE 'Asia/Seoul'
  END
$$;

-- The approval table accepts the native public schema (version 3) next to v1/v2.
ALTER TABLE approval_requests
  DROP CONSTRAINT approval_requests_manager_contact_public_preview;
ALTER TABLE approval_requests
  ADD CONSTRAINT approval_requests_manager_contact_public_preview CHECK (
    (manager_contact_preview IS NULL AND manager_contact_semantic_hash IS NULL)
    OR (
      manager_contact_preview IS NOT NULL AND manager_contact_semantic_hash IS NOT NULL
      AND manager_contact_semantic_hash ~ '^[0-9a-f]{64}$'
      AND jsonb_typeof(manager_contact_preview) = 'object'
      AND manager_contact_preview ?& ARRAY[
        'schema_version','contact','manager_binding','prepared_at',
        'review_expires_at','private_snapshot_hash']
      AND manager_contact_preview - ARRAY[
        'schema_version','contact','manager_binding','prepared_at',
        'review_expires_at','private_snapshot_hash'] = '{}'::jsonb
      AND manager_contact_preview->'schema_version' IN ('1'::jsonb,'2'::jsonb)
      AND (manager_contact_preview->>'private_snapshot_hash') ~ '^[0-9a-f]{64}$'
      AND jsonb_typeof(manager_contact_preview->'contact') = 'object'
      AND (manager_contact_preview->'contact') ?& ARRAY[
        'purpose','recipient_ids','channel','message','window_start','window_end',
        'initial_count','followup_count','sender']
      AND (
        (manager_contact_preview->'schema_version' = '1'::jsonb
         AND (manager_contact_preview->'contact') - ARRAY[
           'purpose','recipient_ids','channel','message','window_start','window_end',
           'initial_count','followup_count','sender'] = '{}'::jsonb)
        OR (manager_contact_preview->'schema_version' = '2'::jsonb
            AND (manager_contact_preview->'contact') ? 'followup_at'
            AND (manager_contact_preview->'contact') - ARRAY[
              'purpose','recipient_ids','channel','message','window_start','window_end',
              'initial_count','followup_count','sender','followup_at'] = '{}'::jsonb
            AND app.valid_reviewed_contact_window(manager_contact_preview->'contact'))
      )
      AND jsonb_typeof(manager_contact_preview->'contact'->'sender') = 'object'
      AND (manager_contact_preview->'contact'->'sender') ?& ARRAY['kind','principal_id']
      AND (manager_contact_preview->'contact'->'sender') - ARRAY['kind','principal_id'] = '{}'::jsonb
      AND jsonb_typeof(manager_contact_preview->'manager_binding') = 'object'
      AND (manager_contact_preview->'manager_binding') ?& ARRAY[
        'tenant_id','store_id','decision_id','decision_version','head_version',
        'subject_kind','subject_id','subject_version','stop_epoch','policy_version',
        'policy_hash','basis_hash','canonical_decision_hash']
      AND (manager_contact_preview->'manager_binding') - ARRAY[
        'tenant_id','store_id','decision_id','decision_version','head_version',
        'subject_kind','subject_id','subject_version','stop_epoch','policy_version',
        'policy_hash','basis_hash','canonical_decision_hash'] = '{}'::jsonb
      AND manager_contact_preview->'manager_binding'->>'subject_kind' = 'case'
      AND manager_contact_preview->'manager_binding'->'stop_epoch' = '0'::jsonb
      AND manager_contact_preview->'manager_binding'->>'tenant_id' = tenant_id::text
      AND store_id IS NOT NULL
      AND manager_contact_preview->'manager_binding'->>'store_id' = store_id::text
      AND execute_before IS NOT NULL AND action_preview IS NOT NULL
      AND preview_ref = 'manager-contact:v' || (manager_contact_preview->>'schema_version')
        || ':sha256:' || manager_contact_semantic_hash
    ) IS TRUE
    OR (
      manager_contact_preview IS NOT NULL AND manager_contact_semantic_hash IS NOT NULL
      AND manager_contact_semantic_hash ~ '^[0-9a-f]{64}$'
      AND jsonb_typeof(manager_contact_preview) = 'object'
      AND manager_contact_preview ?& ARRAY[
        'schema_version','contact','native_binding','prepared_at',
        'review_expires_at','prepared_hash']
      AND manager_contact_preview - ARRAY[
        'schema_version','contact','native_binding','prepared_at',
        'review_expires_at','prepared_hash'] = '{}'::jsonb
      AND manager_contact_preview->'schema_version' = '3'::jsonb
      AND (manager_contact_preview->>'prepared_hash') ~ '^[0-9a-f]{64}$'
      AND jsonb_typeof(manager_contact_preview->'contact') = 'object'
      AND (manager_contact_preview->'contact') ?& ARRAY[
        'purpose','recipient_ids','channel','message','window_start','window_end',
        'initial_count','followup_count','sender']
      AND (manager_contact_preview->'contact') - ARRAY[
        'purpose','recipient_ids','channel','message','window_start','window_end',
        'initial_count','followup_count','sender'] = '{}'::jsonb
      AND manager_contact_preview->'contact'->>'purpose' = 'transactional_information'
      AND manager_contact_preview->'contact'->>'channel' = 'app'
      AND manager_contact_preview->'contact'->'initial_count' = '1'::jsonb
      AND manager_contact_preview->'contact'->'followup_count' = '0'::jsonb
      AND jsonb_typeof(manager_contact_preview->'contact'->'sender') = 'object'
      AND (manager_contact_preview->'contact'->'sender') ?& ARRAY['kind','principal_id']
      AND (manager_contact_preview->'contact'->'sender') - ARRAY['kind','principal_id'] = '{}'::jsonb
      AND manager_contact_preview->'contact'->'sender'->>'kind' = 'human'
      AND jsonb_typeof(manager_contact_preview->'native_binding') = 'object'
      AND (manager_contact_preview->'native_binding') ?& ARRAY[
        'tenant_id','store_id','case_id','case_version','run_id','tool_call_ref',
        'accepted_snapshot_id','acting_for_actor_id','acting_for_role',
        'requester_actor_id','vacancy_id']
      AND (manager_contact_preview->'native_binding') - ARRAY[
        'tenant_id','store_id','case_id','case_version','run_id','tool_call_ref',
        'accepted_snapshot_id','acting_for_actor_id','acting_for_role',
        'requester_actor_id','vacancy_id'] = '{}'::jsonb
      AND manager_contact_preview->'native_binding'->>'tenant_id' = tenant_id::text
      AND store_id IS NOT NULL
      AND manager_contact_preview->'native_binding'->>'store_id' = store_id::text
      AND manager_contact_preview->'native_binding'->>'run_id' = run_id::text
      AND manager_contact_preview->'contact'->'sender'->>'principal_id'
        = manager_contact_preview->'native_binding'->>'acting_for_actor_id'
      AND execute_before IS NOT NULL AND action_preview IS NOT NULL
      AND (manager_contact_preview->>'review_expires_at')::timestamptz = execute_before
      AND (manager_contact_preview->'contact'->>'window_end')::timestamptz = execute_before
      AND preview_ref = 'manager-contact:v3:sha256:' || manager_contact_semantic_hash
    ) IS TRUE
  );

-- One native preparation per mgr01 run (UNIQUE tenant_id, run_id). The public payload is the
-- same document stored on the approval; the binding keys are mirrored as columns and checked.
CREATE TABLE manager_staff_contact_preparations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  run_id uuid NOT NULL,
  tool_call_ref uuid NOT NULL,
  accepted_snapshot_id uuid NOT NULL,
  case_version integer NOT NULL CHECK (case_version > 0),
  acting_for_actor_id uuid NOT NULL,
  acting_for_role text NOT NULL CHECK (acting_for_role IN ('owner','hq_admin','store_manager')),
  requester_actor_id uuid NOT NULL,
  vacancy_id uuid NOT NULL,
  cycle_id uuid NOT NULL,
  cycle_version integer NOT NULL CHECK (cycle_version >= 0),
  confirmed_version integer CHECK (confirmed_version > 0),
  candidate_input_watermark text NOT NULL CHECK (candidate_input_watermark ~ '^[0-9a-f]{64}$'),
  vacancy_payload_hash text NOT NULL CHECK (vacancy_payload_hash ~ '^[0-9a-f]{64}$'),
  request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  prepared_hash text NOT NULL CHECK (prepared_hash ~ '^[0-9a-f]{64}$'),
  manager_contact_preview jsonb NOT NULL CHECK (jsonb_typeof(manager_contact_preview) = 'object'),
  manager_contact_semantic_hash text NOT NULL CHECK (manager_contact_semantic_hash ~ '^[0-9a-f]{64}$'),
  step_payloads jsonb NOT NULL CHECK (
    jsonb_typeof(step_payloads) = 'array' AND jsonb_array_length(step_payloads) BETWEEN 1 AND 10),
  aggregate_steps jsonb NOT NULL CHECK (
    jsonb_typeof(aggregate_steps) = 'array'
    AND jsonb_array_length(aggregate_steps) = jsonb_array_length(step_payloads)),
  aggregate_payload_hash text NOT NULL CHECK (aggregate_payload_hash ~ '^[0-9a-f]{64}$'),
  execute_before timestamptz NOT NULL,
  created_at timestamptz NOT NULL,
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, run_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, case_id) REFERENCES manager_cases(tenant_id, case_id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id),
  FOREIGN KEY (tenant_id, vacancy_id) REFERENCES schedule_vacancies(tenant_id, id),
  FOREIGN KEY (tenant_id, cycle_id) REFERENCES schedule_cycles(tenant_id, id),
  FOREIGN KEY (tenant_id, accepted_snapshot_id) REFERENCES agent_accepted_intent_snapshots,
  CHECK (execute_before > created_at),
  CHECK (requester_actor_id <> acting_for_actor_id),
  CHECK ((
    manager_contact_preview->>'prepared_hash' = prepared_hash
    AND manager_contact_preview->'schema_version' = '3'::jsonb
    AND manager_contact_preview->'native_binding'->>'tenant_id' = tenant_id::text
    AND manager_contact_preview->'native_binding'->>'store_id' = store_id::text
    AND manager_contact_preview->'native_binding'->>'case_id' = case_id::text
    AND manager_contact_preview->'native_binding'->>'run_id' = run_id::text
    AND manager_contact_preview->'native_binding'->>'tool_call_ref' = tool_call_ref::text
    AND manager_contact_preview->'native_binding'->>'accepted_snapshot_id' = accepted_snapshot_id::text
    AND manager_contact_preview->'native_binding'->'case_version' = to_jsonb(case_version)
    AND manager_contact_preview->'native_binding'->>'acting_for_actor_id' = acting_for_actor_id::text
    AND manager_contact_preview->'native_binding'->>'acting_for_role' = acting_for_role
    AND manager_contact_preview->'native_binding'->>'requester_actor_id' = requester_actor_id::text
    AND manager_contact_preview->'native_binding'->>'vacancy_id' = vacancy_id::text
    AND (manager_contact_preview->>'prepared_at')::timestamptz = created_at
    AND (manager_contact_preview->>'review_expires_at')::timestamptz = execute_before
    AND (manager_contact_preview->'contact'->>'window_end')::timestamptz = execute_before
  ) IS TRUE)
);
CREATE TRIGGER manager_staff_contact_preparations_append_only
  BEFORE UPDATE OR DELETE ON manager_staff_contact_preparations
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();

CREATE OR REPLACE FUNCTION app.validate_staff_contact_preparation()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
DECLARE
  recipient text;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM graph_runs r
      JOIN agent_manager_case_run_bindings b ON b.tenant_id = r.tenant_id AND b.run_id = r.run_id
      JOIN manager_cases c ON c.tenant_id = r.tenant_id AND c.case_id = b.case_id
    WHERE r.tenant_id = NEW.tenant_id AND r.run_id = NEW.run_id AND r.store_id = NEW.store_id
      AND r.capability = 'mgr01' AND r.execution_mode = 'live' AND r.stop_requested_at IS NULL
      AND r.status NOT IN ('completed','failed','timed_out','budget_exhausted','cancelled',
        'cancelling','approval_rejected','policy_denied','model_blocked','policy_drift')
      AND r.runtime_identity->>'actor_id' = NEW.requester_actor_id::text
      AND r.runtime_identity->>'auth_type' = 'platform_service_account'
      AND r.runtime_identity->>'caller_actor_id' = NEW.acting_for_actor_id::text
      AND r.runtime_identity->'authority_context'->>'manager_case_id' = NEW.case_id::text
      AND r.runtime_identity->'authority_context'->>'acting_for_actor_id' = NEW.acting_for_actor_id::text
      AND r.runtime_identity->'authority_context'->>'acting_for_role' = NEW.acting_for_role
      AND b.case_id = NEW.case_id AND b.store_id = NEW.store_id
      AND b.accepted_snapshot_id = NEW.accepted_snapshot_id
      AND c.store_id = NEW.store_id AND c.feature_id = 'F03' AND c.primary_capability_id = 'peo01'
      AND c.owner_kind = 'agent' AND c.version = NEW.case_version
      AND c.lifecycle IN ('detected','assessing','planned','executing','monitoring')
  ) THEN
    RAISE EXCEPTION 'staff contact preparation differs from its live native run and Case'
      USING ERRCODE = '23514';
  END IF;
  FOR recipient IN
    SELECT jsonb_array_elements_text(NEW.manager_contact_preview->'contact'->'recipient_ids')
  LOOP
    IF NOT EXISTS (
      SELECT 1 FROM tenant_memberships m JOIN staff s
        ON s.tenant_id = m.tenant_id AND s.staff_id = m.user_id
      WHERE m.tenant_id = NEW.tenant_id AND m.user_id = recipient AND m.store_id = NEW.store_id
        AND m.role = 'staff' AND m.status = 'active' AND s.employment_status = 'employed'
    ) THEN
      RAISE EXCEPTION 'staff contact recipient is not an active employee of the store'
        USING ERRCODE = '23514';
    END IF;
  END LOOP;
  IF app.staff_contact_release_at(greatest(
       NEW.created_at, (NEW.manager_contact_preview->'contact'->>'window_start')::timestamptz
     )) >= NEW.execute_before THEN
    RAISE EXCEPTION 'staff contact window has no sendable time outside 22:00-08:00 KST'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_staff_contact_preparations_exact
  BEFORE INSERT ON manager_staff_contact_preparations
  FOR EACH ROW EXECUTE FUNCTION app.validate_staff_contact_preparation();
ALTER TABLE manager_staff_contact_preparations ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_staff_contact_preparations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_app_access ON manager_staff_contact_preparations FOR ALL TO app
  USING (tenant_id = app.current_tenant_id()) WITH CHECK (tenant_id = app.current_tenant_id());
GRANT SELECT, INSERT ON manager_staff_contact_preparations TO app;
REVOKE UPDATE, DELETE, TRUNCATE ON manager_staff_contact_preparations FROM app, authenticated;

-- Approval evidence for a native contact. It replaces the graph resume nonce only for this
-- preparation: the producer run has already completed and nothing resumes after a decision.
CREATE TABLE manager_staff_contact_grants (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  approval_request_id uuid NOT NULL,
  preparation_id uuid NOT NULL,
  run_id uuid NOT NULL,
  store_id uuid NOT NULL,
  decided_by uuid NOT NULL,
  prepared_hash text NOT NULL CHECK (prepared_hash ~ '^[0-9a-f]{64}$'),
  aggregate_payload_hash text NOT NULL CHECK (aggregate_payload_hash ~ '^[0-9a-f]{64}$'),
  granted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (tenant_id, approval_request_id),
  UNIQUE (tenant_id, preparation_id),
  FOREIGN KEY (tenant_id, approval_request_id) REFERENCES approval_requests(tenant_id, id),
  FOREIGN KEY (tenant_id, preparation_id) REFERENCES manager_staff_contact_preparations(tenant_id, id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);
CREATE OR REPLACE FUNCTION app.validate_staff_contact_grant()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
BEGIN
  NEW.granted_at := clock_timestamp();
  IF NOT EXISTS (
    SELECT 1 FROM manager_staff_contact_preparations p
      JOIN approval_requests a ON a.tenant_id = p.tenant_id AND a.id = NEW.approval_request_id
      JOIN outbox o ON o.tenant_id = a.tenant_id AND o.approval_request_id = a.id
        AND o.job_type = 'aggregate_saga'
    WHERE p.tenant_id = NEW.tenant_id AND p.id = NEW.preparation_id AND p.run_id = NEW.run_id
      AND p.store_id = NEW.store_id AND p.prepared_hash = NEW.prepared_hash
      AND p.aggregate_payload_hash = NEW.aggregate_payload_hash
      AND a.run_id = p.run_id AND a.store_id = p.store_id AND a.status = 'approved'
      AND a.decided_by = NEW.decided_by AND a.decided_by <> p.requester_actor_id
      AND a.target_kind = 'manager_prepare_staff_contact'
      AND a.auth_type = 'platform_service_account' AND a.caller_actor_id IS NULL
      AND a.requester_actor_id = p.requester_actor_id
      AND a.aggregate_payload_hash = p.aggregate_payload_hash
      AND a.aggregate_steps = p.aggregate_steps
      AND a.manager_contact_preview = p.manager_contact_preview
      AND a.manager_contact_semantic_hash = p.manager_contact_semantic_hash
      AND a.execute_before = p.execute_before
      AND o.aggregate_payload_hash = p.aggregate_payload_hash
      AND (SELECT count(*) FROM approved_action_steps s
           WHERE s.tenant_id = a.tenant_id AND s.approval_request_id = a.id)
          = jsonb_array_length(p.aggregate_steps)
  ) THEN
    RAISE EXCEPTION 'staff contact grant differs from its exact approved preparation'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_staff_contact_grants_exact BEFORE INSERT ON manager_staff_contact_grants
  FOR EACH ROW EXECUTE FUNCTION app.validate_staff_contact_grant();
CREATE TRIGGER manager_staff_contact_grants_immutable BEFORE UPDATE OR DELETE ON manager_staff_contact_grants
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
ALTER TABLE manager_staff_contact_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_staff_contact_grants FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_staff_contact_grants_read ON manager_staff_contact_grants FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
CREATE POLICY manager_staff_contact_grants_insert ON manager_staff_contact_grants FOR INSERT TO app
  WITH CHECK (
    tenant_id = app.current_tenant_id() AND decided_by::text = app.current_actor_id()
    AND EXISTS (
      SELECT 1 FROM tenant_memberships m
      WHERE m.tenant_id = manager_staff_contact_grants.tenant_id
        AND m.user_id = app.current_actor_id() AND m.role = app.current_actor_role()
        AND m.status = 'active'
        AND (m.role IN ('owner','hq_admin')
          OR (m.role = 'store_manager' AND m.store_id = manager_staff_contact_grants.store_id))
    )
  );
GRANT SELECT, INSERT ON manager_staff_contact_grants TO app;
REVOKE UPDATE, DELETE, TRUNCATE ON manager_staff_contact_grants FROM app, authenticated;
COMMENT ON TABLE manager_staff_contact_grants IS
  'Human approval evidence for one native staff contact preparation; not a send, a read or a completion';
