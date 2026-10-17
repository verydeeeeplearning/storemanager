-- PLAN70 Phase7 decision 7: durable evidence that an approved staff contact was held for quiet
-- hours. The reviewed `approved_action_steps.not_before` is immutable and is never rewritten;
-- a hold only returns the unstarted step to the queue without spending its single attempt.
CREATE TABLE manager_staff_contact_deferrals (
  tenant_id uuid NOT NULL,
  id uuid NOT NULL,
  store_id uuid NOT NULL,
  approval_request_id uuid NOT NULL,
  step_id uuid NOT NULL,
  reviewed_not_before timestamptz NOT NULL,
  execute_before timestamptz NOT NULL,
  deferred_at timestamptz NOT NULL,
  release_at timestamptz NOT NULL,
  will_expire boolean NOT NULL,
  PRIMARY KEY (tenant_id, id),
  UNIQUE (tenant_id, step_id, release_at),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, approval_request_id) REFERENCES approval_requests(tenant_id, id),
  FOREIGN KEY (tenant_id, step_id) REFERENCES approved_action_steps(tenant_id, step_id),
  CHECK (release_at > deferred_at),
  CHECK (will_expire = (release_at >= execute_before))
);
CREATE OR REPLACE FUNCTION app.validate_staff_contact_deferral()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
BEGIN
  NEW.deferred_at := app.staff_contact_dispatch_now();
  NEW.release_at := app.staff_contact_release_at(NEW.deferred_at);
  NEW.will_expire := NEW.release_at >= NEW.execute_before;
  IF NOT app.staff_contact_quiet(NEW.deferred_at) THEN
    RAISE EXCEPTION 'staff contact is only held during quiet hours' USING ERRCODE = '23514';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM approved_action_steps s
    WHERE s.tenant_id = NEW.tenant_id AND s.step_id = NEW.step_id
      AND s.approval_request_id = NEW.approval_request_id
      AND s.tool_name = 'manager_staff_contact'
      AND s.status IN ('pending','failed','leased') AND s.started_at IS NULL
      AND s.not_before IS NOT DISTINCT FROM NEW.reviewed_not_before
      AND s.execute_before = NEW.execute_before
  ) THEN
    RAISE EXCEPTION 'staff contact hold differs from its exact reviewed step'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_staff_contact_deferrals_exact BEFORE INSERT ON manager_staff_contact_deferrals
  FOR EACH ROW EXECUTE FUNCTION app.validate_staff_contact_deferral();
CREATE TRIGGER manager_staff_contact_deferrals_immutable
  BEFORE UPDATE OR DELETE ON manager_staff_contact_deferrals
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
ALTER TABLE manager_staff_contact_deferrals ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_staff_contact_deferrals FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_app_access ON manager_staff_contact_deferrals FOR ALL TO app
  USING (tenant_id = app.current_tenant_id()) WITH CHECK (tenant_id = app.current_tenant_id());
REVOKE ALL ON manager_staff_contact_deferrals FROM PUBLIC, app, authenticated;
GRANT SELECT, INSERT ON manager_staff_contact_deferrals TO app;
COMMENT ON TABLE manager_staff_contact_deferrals IS
  'Immutable evidence of a 22:00-08:00 KST hold; the reviewed not_before is never changed';
