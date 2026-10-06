-- PLAN68 K09: exact local APP publication receipt, not human read or external egress.
-- Existing server app storage only; no human/service role or execution permission.
ALTER TABLE notification_deliveries ADD CONSTRAINT notification_deliveries_tenant_id_unique UNIQUE (tenant_id,id);
CREATE TABLE manager_vacancy_contact_receipts (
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
  phase text NOT NULL CHECK (phase IN ('initial','followup')),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  result text NOT NULL CHECK (result IN ('app_available','skipped')),
  skip_reason text CHECK (skip_reason IN ('already_recorded','answered','initial_unavailable','initial_too_late')),
  notification_id uuid,
  observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  published_at timestamptz,
  publication_xid xid8 NOT NULL DEFAULT pg_current_xact_id(),
  PRIMARY KEY (tenant_id,id),
  UNIQUE (tenant_id,step_id),
  FOREIGN KEY (tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY (tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY (tenant_id,vacancy_id) REFERENCES schedule_vacancies(tenant_id,id),
  FOREIGN KEY (tenant_id,preparation_id) REFERENCES manager_vacancy_contact_preparations(tenant_id,id),
  FOREIGN KEY (tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  FOREIGN KEY (tenant_id,approval_request_id) REFERENCES approval_requests(tenant_id,id),
  FOREIGN KEY (tenant_id,step_id) REFERENCES approved_action_steps(tenant_id,step_id),
  FOREIGN KEY (tenant_id,notification_id) REFERENCES notification_deliveries(tenant_id,id),
  CHECK ((result='app_available' AND notification_id IS NOT NULL AND published_at IS NOT NULL AND skip_reason IS NULL)
    OR (result='skipped' AND notification_id IS NULL AND published_at IS NULL AND skip_reason IS NOT NULL))
);
CREATE UNIQUE INDEX manager_contact_published_phase_once ON manager_vacancy_contact_receipts
  (tenant_id,vacancy_id,recipient_id,phase) WHERE result='app_available';

-- A fresh transaction observes already committed APP content. This is a conservative
-- availability upper bound, never a human read stamp or an exact commit timestamp.
CREATE TABLE manager_vacancy_contact_availability_observations (
  tenant_id uuid NOT NULL,
  receipt_id uuid NOT NULL,
  store_id uuid NOT NULL,
  step_id uuid NOT NULL,
  observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (tenant_id,receipt_id),
  UNIQUE (tenant_id,step_id),
  FOREIGN KEY (tenant_id,receipt_id) REFERENCES manager_vacancy_contact_receipts(tenant_id,id),
  FOREIGN KEY (tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY (tenant_id,step_id) REFERENCES approved_action_steps(tenant_id,step_id)
);
CREATE OR REPLACE FUNCTION app.validate_manager_contact_availability_observation()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  NEW.observed_at := clock_timestamp();
  IF NOT EXISTS (
    SELECT 1 FROM manager_vacancy_contact_receipts receipt
    JOIN notification_deliveries d ON d.tenant_id=receipt.tenant_id AND d.id=receipt.notification_id
    JOIN graph_runs run ON run.tenant_id=receipt.tenant_id AND run.run_id=receipt.run_id
    JOIN approval_requests a ON a.tenant_id=receipt.tenant_id AND a.id=receipt.approval_request_id
    JOIN approved_action_steps s ON s.tenant_id=receipt.tenant_id AND s.step_id=receipt.step_id
    JOIN outbox o ON o.tenant_id=s.tenant_id AND o.id=s.aggregate_outbox_id
    WHERE receipt.tenant_id=NEW.tenant_id AND receipt.id=NEW.receipt_id
      AND receipt.store_id=NEW.store_id AND receipt.step_id=NEW.step_id
      AND receipt.result='app_available' AND receipt.publication_xid<>pg_current_xact_id()
      AND pg_visible_in_snapshot(receipt.publication_xid,pg_current_snapshot())
      AND d.status='app_available' AND d.channel='app'
      AND run.status='completed' AND run.stop_requested_at IS NULL
      AND a.status='approved' AND a.decided_by::text=app.current_actor_id()
      AND s.status='leased' AND s.started_at IS NOT NULL AND s.cancel_requested_at IS NULL
      AND s.lease_expires_at>NEW.observed_at AND o.lease_expires_at>NEW.observed_at
      AND o.status='leased' AND o.cancel_requested_at IS NULL
      AND EXISTS (SELECT 1 FROM tenant_memberships m JOIN staff employee
        ON employee.tenant_id=m.tenant_id AND employee.staff_id=m.user_id
        WHERE m.tenant_id=receipt.tenant_id AND m.user_id=receipt.recipient_id
          AND m.store_id=receipt.store_id AND m.role='staff' AND m.status='active'
          AND employee.employment_status='employed')
  ) THEN
    RAISE EXCEPTION 'APP availability requires an actual prior committed publication and current lease'
      USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_contact_availability_exact BEFORE INSERT ON manager_vacancy_contact_availability_observations
  FOR EACH ROW EXECUTE FUNCTION app.validate_manager_contact_availability_observation();
CREATE TRIGGER manager_contact_availability_immutable BEFORE UPDATE OR DELETE ON manager_vacancy_contact_availability_observations
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
ALTER TABLE manager_vacancy_contact_availability_observations ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_vacancy_contact_availability_observations FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_contact_availability_read ON manager_vacancy_contact_availability_observations FOR SELECT TO app USING (
  tenant_id=app.current_tenant_id() AND EXISTS (
    SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=manager_vacancy_contact_availability_observations.tenant_id
      AND m.user_id=app.current_actor_id() AND m.role=app.current_actor_role() AND m.status='active'
      AND (m.role IN ('owner','hq_admin') OR (m.role='store_manager' AND m.store_id=manager_vacancy_contact_availability_observations.store_id))
  )
);
CREATE POLICY manager_contact_availability_insert ON manager_vacancy_contact_availability_observations FOR INSERT TO app WITH CHECK (
  tenant_id=app.current_tenant_id() AND EXISTS (
    SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=manager_vacancy_contact_availability_observations.tenant_id
      AND m.user_id=app.current_actor_id() AND m.role=app.current_actor_role() AND m.status='active'
      AND (m.role IN ('owner','hq_admin') OR (m.role='store_manager' AND m.store_id=manager_vacancy_contact_availability_observations.store_id))
  )
);
REVOKE ALL ON manager_vacancy_contact_availability_observations FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON manager_vacancy_contact_availability_observations TO app;
COMMENT ON TABLE manager_vacancy_contact_availability_observations IS
  'Server DB-clock upper bound after committed APP content was observable; immutable, never human read';

CREATE OR REPLACE FUNCTION app.validate_manager_contact_receipt()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
BEGIN
  NEW.observed_at := clock_timestamp();
  NEW.publication_xid := pg_current_xact_id();
  NEW.published_at := CASE WHEN NEW.result='app_available' THEN NEW.observed_at ELSE NULL END;
  IF NOT EXISTS (
    SELECT 1 FROM manager_vacancy_contact_preparations p
    JOIN manager_vacancy_contact_runtime_links l ON l.tenant_id=p.tenant_id AND l.preparation_id=p.id
    JOIN graph_runs r ON r.tenant_id=l.tenant_id AND r.run_id=l.run_id
    JOIN approval_requests a ON a.tenant_id=r.tenant_id AND a.run_id=r.run_id
    JOIN approved_action_steps s ON s.tenant_id=a.tenant_id AND s.approval_request_id=a.id
    JOIN outbox o ON o.tenant_id=s.tenant_id AND o.id=s.aggregate_outbox_id
      AND o.approval_request_id=a.id
    WHERE p.tenant_id=NEW.tenant_id AND p.id=NEW.preparation_id AND p.store_id=NEW.store_id
      AND p.case_id=NEW.case_id AND p.vacancy_id=NEW.vacancy_id AND r.run_id=NEW.run_id
      AND r.status='completed' AND r.stop_requested_at IS NULL AND a.status='approved'
      AND a.id=NEW.approval_request_id AND a.decided_by::text=app.current_actor_id()
      AND a.target_kind='schedule_vacancy_inquire' AND a.aggregate_payload_hash=p.aggregate_payload_hash
      AND a.aggregate_steps=p.aggregate_steps
      AND a.manager_contact_preview=p.manager_contact_preview
      AND a.manager_contact_semantic_hash=p.manager_contact_semantic_hash
      AND s.step_id=NEW.step_id AND s.status='leased' AND s.started_at IS NOT NULL
      AND s.cancel_requested_at IS NULL AND s.payload_hash=NEW.payload_hash
      AND s.tool_name='manager_vacancy_contact' AND s.tool_schema_hash='schema:manager-vacancy-contact:v1'
      AND s.risk_tier='R3' AND s.target_ref='staff:'||NEW.recipient_id
      AND s.payload_hash=p.aggregate_steps->s.step_index->>'payload_hash'
      AND s.payload_ref=p.aggregate_steps->s.step_index->>'payload_ref'
      AND s.idempotency_key=p.aggregate_steps->s.step_index->>'idempotency_key'
      AND s.lease_expires_at>NEW.observed_at AND o.lease_expires_at>NEW.observed_at
      AND p.step_payloads->s.step_index->>'recipient_id'=NEW.recipient_id
      AND p.step_payloads->s.step_index->>'phase'=NEW.phase
      AND (p.step_payloads->s.step_index->>'not_before')::timestamptz<=NEW.observed_at
      AND s.execute_before>NEW.observed_at AND o.status='leased' AND o.cancel_requested_at IS NULL
      AND EXISTS (SELECT 1 FROM graph_resumes nonce WHERE nonce.tenant_id=a.tenant_id
        AND nonce.approval_request_id=a.id AND nonce.consumed_at IS NOT NULL)
      AND EXISTS (SELECT 1 FROM tenant_memberships member JOIN staff employee
        ON employee.tenant_id=member.tenant_id AND employee.staff_id=member.user_id
        WHERE member.tenant_id=NEW.tenant_id AND member.user_id=NEW.recipient_id
          AND member.store_id=NEW.store_id AND member.role='staff' AND member.status='active'
          AND employee.employment_status='employed')
      AND (NEW.result='skipped' OR EXISTS (
        SELECT 1 FROM notification_deliveries d WHERE d.tenant_id=NEW.tenant_id
          AND d.id=NEW.notification_id AND d.run_id=r.run_id AND d.channel='app'
          AND d.status='app_available' AND d.template_id='manager_vacancy_contact:v1'
          AND d.target_ref=s.target_ref AND d.idempotency_key=s.idempotency_key
          AND d.body=p.step_payloads->s.step_index->>'message'
      ))
  ) THEN
    RAISE EXCEPTION 'contact receipt differs from its actual approved APP effect' USING ERRCODE='23514';
  END IF;
  IF NEW.result='skipped' AND NOT (
    (NEW.skip_reason='already_recorded' AND EXISTS (
      SELECT 1 FROM manager_vacancy_contact_receipts prior WHERE prior.tenant_id=NEW.tenant_id
        AND prior.vacancy_id=NEW.vacancy_id AND prior.recipient_id=NEW.recipient_id
        AND prior.phase=NEW.phase AND prior.result='app_available'))
    OR (NEW.skip_reason='answered' AND EXISTS (
      SELECT 1 FROM (SELECT artifact_kind,payload FROM schedule_vacancy_artifacts
        WHERE tenant_id=NEW.tenant_id AND vacancy_id=NEW.vacancy_id
          AND subject_staff_id=NEW.recipient_id AND artifact_kind IN ('candidate_response','withdrawal')
        ORDER BY created_at DESC,id DESC LIMIT 1) latest
      WHERE latest.artifact_kind='withdrawal'
        OR latest.payload->>'response' IN ('available','partially_available','unavailable','question')))
    OR (NEW.phase='followup' AND NEW.skip_reason='initial_unavailable' AND NOT EXISTS (
      SELECT 1 FROM manager_vacancy_contact_receipts prior
        JOIN manager_vacancy_contact_availability_observations seen ON seen.tenant_id=prior.tenant_id AND seen.receipt_id=prior.id
      WHERE prior.tenant_id=NEW.tenant_id AND prior.vacancy_id=NEW.vacancy_id
        AND prior.recipient_id=NEW.recipient_id AND prior.phase='initial' AND prior.result='app_available'))
    OR (NEW.phase='followup' AND NEW.skip_reason='initial_too_late' AND EXISTS (
      SELECT 1 FROM manager_vacancy_contact_receipts prior
        JOIN manager_vacancy_contact_availability_observations seen ON seen.tenant_id=prior.tenant_id AND seen.receipt_id=prior.id
        JOIN manager_vacancy_contact_preparations p ON p.tenant_id=NEW.tenant_id AND p.id=NEW.preparation_id
      WHERE prior.tenant_id=NEW.tenant_id AND prior.vacancy_id=NEW.vacancy_id
        AND prior.recipient_id=NEW.recipient_id AND prior.phase='initial' AND prior.result='app_available'
        AND seen.observed_at >= (p.manager_contact_preview->'contact'->>'followup_at')::timestamptz))
  ) THEN
    RAISE EXCEPTION 'contact skip has no exact current no-contact evidence' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_contact_receipt_exact BEFORE INSERT ON manager_vacancy_contact_receipts
  FOR EACH ROW EXECUTE FUNCTION app.validate_manager_contact_receipt();
CREATE TRIGGER manager_contact_receipt_immutable BEFORE UPDATE OR DELETE ON manager_vacancy_contact_receipts
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
ALTER TABLE manager_vacancy_contact_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_vacancy_contact_receipts FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_contact_receipt_read ON manager_vacancy_contact_receipts FOR SELECT TO app USING (
  tenant_id=app.current_tenant_id() AND EXISTS (
    SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=manager_vacancy_contact_receipts.tenant_id
      AND m.user_id=app.current_actor_id() AND m.role=app.current_actor_role() AND m.status='active'
      AND ((m.role IN ('owner','hq_admin')) OR (m.role='store_manager' AND m.store_id=manager_vacancy_contact_receipts.store_id)
        OR (m.role='staff' AND m.store_id=manager_vacancy_contact_receipts.store_id
          AND m.user_id=manager_vacancy_contact_receipts.recipient_id AND EXISTS (
            SELECT 1 FROM staff s WHERE s.tenant_id=m.tenant_id AND s.staff_id=m.user_id AND s.employment_status='employed')))
  )
);
CREATE POLICY manager_contact_receipt_insert ON manager_vacancy_contact_receipts FOR INSERT TO app WITH CHECK (
  tenant_id=app.current_tenant_id() AND EXISTS (
    SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=manager_vacancy_contact_receipts.tenant_id
      AND m.user_id=app.current_actor_id() AND m.role=app.current_actor_role() AND m.status='active'
      AND (m.role IN ('owner','hq_admin') OR (m.role='store_manager' AND m.store_id=manager_vacancy_contact_receipts.store_id))
  )
);
REVOKE ALL ON manager_vacancy_contact_receipts FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON manager_vacancy_contact_receipts TO app;
COMMENT ON TABLE manager_vacancy_contact_receipts IS
  'Exact local APP availability or explicit no-contact receipt; DB time, stable phase counters, never human read';
