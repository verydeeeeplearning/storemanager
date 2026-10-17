-- PLAN70 Phase7 7.4 + decision 7: exact local APP receipt for one native staff contact step.
-- Existing server app storage only: no external channel, human read stamp or completion claim.
-- The 22:00-08:00 KST hold is checked here against the native dispatch clock, so no code path
-- can create APP content for a staff member during quiet hours even if a caller skips the saga.

CREATE OR REPLACE FUNCTION app.reject_quiet_staff_contact_notification()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
BEGIN
  IF app.staff_contact_quiet(app.staff_contact_dispatch_now()) THEN
    RAISE EXCEPTION 'staff contact is held from 22:00 until 08:00 KST'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER staff_contact_notification_quiet_hours
  BEFORE INSERT ON notification_deliveries
  FOR EACH ROW WHEN (NEW.template_id = 'manager_staff_contact:v1')
  EXECUTE FUNCTION app.reject_quiet_staff_contact_notification();

CREATE TABLE manager_staff_contact_receipts (
  tenant_id uuid NOT NULL,
  id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  vacancy_id uuid NOT NULL,
  preparation_id uuid NOT NULL,
  run_id uuid NOT NULL,
  approval_request_id uuid NOT NULL,
  step_id uuid NOT NULL,
  recipient_id text NOT NULL,
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  result text NOT NULL CHECK (result IN ('app_available','skipped')),
  skip_reason text CHECK (skip_reason IN ('answered','already_recorded')),
  notification_id uuid,
  observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  published_at timestamptz,
  PRIMARY KEY (tenant_id, id),
  UNIQUE (tenant_id, step_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, case_id) REFERENCES manager_cases(tenant_id, case_id),
  FOREIGN KEY (tenant_id, vacancy_id) REFERENCES schedule_vacancies(tenant_id, id),
  FOREIGN KEY (tenant_id, preparation_id) REFERENCES manager_staff_contact_preparations(tenant_id, id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id),
  FOREIGN KEY (tenant_id, approval_request_id) REFERENCES approval_requests(tenant_id, id),
  FOREIGN KEY (tenant_id, step_id) REFERENCES approved_action_steps(tenant_id, step_id),
  FOREIGN KEY (tenant_id, notification_id) REFERENCES notification_deliveries(tenant_id, id),
  CHECK ((result = 'app_available' AND notification_id IS NOT NULL AND published_at IS NOT NULL
          AND skip_reason IS NULL)
      OR (result = 'skipped' AND notification_id IS NULL AND published_at IS NULL
          AND skip_reason IS NOT NULL))
);
-- A staff member receives at most one native APP contact per vacancy, whatever the preparation.
CREATE UNIQUE INDEX manager_staff_contact_published_once ON manager_staff_contact_receipts
  (tenant_id, vacancy_id, recipient_id) WHERE result = 'app_available';

CREATE OR REPLACE FUNCTION app.validate_staff_contact_receipt()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
DECLARE
  real_now timestamptz := clock_timestamp();
BEGIN
  NEW.observed_at := real_now;
  NEW.published_at := CASE WHEN NEW.result = 'app_available' THEN real_now ELSE NULL END;
  IF app.staff_contact_quiet(app.staff_contact_dispatch_now()) THEN
    RAISE EXCEPTION 'staff contact is held from 22:00 until 08:00 KST' USING ERRCODE = '23514';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM manager_staff_contact_preparations p
      JOIN manager_staff_contact_grants g ON g.tenant_id = p.tenant_id AND g.preparation_id = p.id
      JOIN graph_runs r ON r.tenant_id = p.tenant_id AND r.run_id = p.run_id
      JOIN approval_requests a ON a.tenant_id = g.tenant_id AND a.id = g.approval_request_id
      JOIN approved_action_steps s ON s.tenant_id = a.tenant_id AND s.approval_request_id = a.id
      JOIN outbox o ON o.tenant_id = s.tenant_id AND o.id = s.aggregate_outbox_id
        AND o.approval_request_id = a.id
    WHERE p.tenant_id = NEW.tenant_id AND p.id = NEW.preparation_id AND p.store_id = NEW.store_id
      AND p.case_id = NEW.case_id AND p.vacancy_id = NEW.vacancy_id AND r.run_id = NEW.run_id
      AND r.status = 'completed' AND r.stop_requested_at IS NULL
      AND a.id = NEW.approval_request_id AND a.status = 'approved'
      AND a.decided_by::text = app.current_actor_id()
      AND a.target_kind = 'manager_prepare_staff_contact'
      AND a.aggregate_payload_hash = p.aggregate_payload_hash
      AND a.aggregate_steps = p.aggregate_steps
      AND a.manager_contact_preview = p.manager_contact_preview
      AND a.manager_contact_semantic_hash = p.manager_contact_semantic_hash
      AND s.step_id = NEW.step_id AND s.status = 'leased' AND s.started_at IS NOT NULL
      AND s.cancel_requested_at IS NULL AND s.payload_hash = NEW.payload_hash
      AND s.tool_name = 'manager_staff_contact'
      AND s.tool_schema_hash = 'schema:manager-staff-contact:v1'
      AND s.risk_tier = 'R3' AND s.target_ref = 'staff:' || NEW.recipient_id
      AND s.payload_hash = p.aggregate_steps->s.step_index->>'payload_hash'
      AND s.payload_ref = p.aggregate_steps->s.step_index->>'payload_ref'
      AND s.idempotency_key = p.aggregate_steps->s.step_index->>'idempotency_key'
      AND p.step_payloads->s.step_index->>'recipient_id' = NEW.recipient_id
      AND (p.step_payloads->s.step_index->>'not_before')::timestamptz <= real_now
      AND s.not_before IS NOT DISTINCT FROM
        (p.step_payloads->s.step_index->>'not_before')::timestamptz
      AND s.execute_before > real_now AND s.lease_expires_at > real_now
      AND o.lease_expires_at > real_now AND o.status = 'leased' AND o.cancel_requested_at IS NULL
      AND EXISTS (SELECT 1 FROM tenant_memberships member JOIN staff employee
        ON employee.tenant_id = member.tenant_id AND employee.staff_id = member.user_id
        WHERE member.tenant_id = NEW.tenant_id AND member.user_id = NEW.recipient_id
          AND member.store_id = NEW.store_id AND member.role = 'staff'
          AND member.status = 'active' AND employee.employment_status = 'employed')
      AND (NEW.result = 'skipped' OR EXISTS (
        SELECT 1 FROM notification_deliveries d WHERE d.tenant_id = NEW.tenant_id
          AND d.id = NEW.notification_id AND d.run_id = r.run_id AND d.channel = 'app'
          AND d.status = 'app_available' AND d.template_id = 'manager_staff_contact:v1'
          AND d.target_ref = s.target_ref AND d.idempotency_key = s.idempotency_key
          AND d.body = p.step_payloads->s.step_index->>'message'))
  ) THEN
    RAISE EXCEPTION 'staff contact receipt differs from its actual approved APP effect'
      USING ERRCODE = '23514';
  END IF;
  IF NEW.result = 'skipped' AND NOT (
    (NEW.skip_reason = 'already_recorded' AND EXISTS (
      SELECT 1 FROM manager_staff_contact_receipts prior WHERE prior.tenant_id = NEW.tenant_id
        AND prior.vacancy_id = NEW.vacancy_id AND prior.recipient_id = NEW.recipient_id
        AND prior.result = 'app_available'))
    OR (NEW.skip_reason = 'answered' AND EXISTS (
      SELECT 1 FROM (SELECT artifact_kind, payload FROM schedule_vacancy_artifacts
        WHERE tenant_id = NEW.tenant_id AND vacancy_id = NEW.vacancy_id
          AND subject_staff_id = NEW.recipient_id
          AND artifact_kind IN ('candidate_response','withdrawal')
        ORDER BY created_at DESC, id DESC LIMIT 1) latest
      WHERE latest.artifact_kind = 'withdrawal'
        OR latest.payload->>'response' IN ('available','partially_available','unavailable','question')))
  ) THEN
    RAISE EXCEPTION 'staff contact skip has no exact current no-contact evidence'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_staff_contact_receipt_exact BEFORE INSERT ON manager_staff_contact_receipts
  FOR EACH ROW EXECUTE FUNCTION app.validate_staff_contact_receipt();
CREATE TRIGGER manager_staff_contact_receipt_immutable
  BEFORE UPDATE OR DELETE ON manager_staff_contact_receipts
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
ALTER TABLE manager_staff_contact_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_staff_contact_receipts FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_staff_contact_receipt_read ON manager_staff_contact_receipts FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id() AND EXISTS (
    SELECT 1 FROM tenant_memberships m
    WHERE m.tenant_id = manager_staff_contact_receipts.tenant_id
      AND m.user_id = app.current_actor_id() AND m.role = app.current_actor_role()
      AND m.status = 'active'
      AND ((m.role IN ('owner','hq_admin'))
        OR (m.role = 'store_manager' AND m.store_id = manager_staff_contact_receipts.store_id)
        OR (m.role = 'staff' AND m.store_id = manager_staff_contact_receipts.store_id
          AND m.user_id = manager_staff_contact_receipts.recipient_id AND EXISTS (
            SELECT 1 FROM staff s WHERE s.tenant_id = m.tenant_id AND s.staff_id = m.user_id
              AND s.employment_status = 'employed')))));
CREATE POLICY manager_staff_contact_receipt_insert ON manager_staff_contact_receipts FOR INSERT TO app
  WITH CHECK (tenant_id = app.current_tenant_id() AND EXISTS (
    SELECT 1 FROM tenant_memberships m
    WHERE m.tenant_id = manager_staff_contact_receipts.tenant_id
      AND m.user_id = app.current_actor_id() AND m.role = app.current_actor_role()
      AND m.status = 'active'
      AND (m.role IN ('owner','hq_admin')
        OR (m.role = 'store_manager' AND m.store_id = manager_staff_contact_receipts.store_id))));
REVOKE ALL ON manager_staff_contact_receipts FROM PUBLIC, app, authenticated;
GRANT SELECT, INSERT ON manager_staff_contact_receipts TO app;
COMMENT ON TABLE manager_staff_contact_receipts IS
  'Exact local APP availability or explicit no-contact receipt for a native staff contact; never human read';
