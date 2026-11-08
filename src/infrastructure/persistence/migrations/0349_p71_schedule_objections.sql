-- F022: an employee can object to the exact published schedule, and the manager answers it.
--
-- Acknowledgement receipts (0161) only say "I saw it". There was no way to say "this shift is
-- wrong" outside a vacancy, so a disagreement could only travel by chat. An objection is a
-- separate append-only fact bound to one published confirmation and its draft version; a manager
-- response is another append-only fact. Neither changes the schedule: a revision still needs the
-- normal draft and approval path.
CREATE TABLE schedule_participant_objections (
  tenant_id uuid NOT NULL,
  objection_id uuid NOT NULL,
  store_id uuid NOT NULL,
  cycle_id uuid NOT NULL,
  confirmation_id uuid NOT NULL,
  draft_version integer NOT NULL CHECK (draft_version > 0),
  actor_id text NOT NULL CHECK (length(btrim(actor_id)) BETWEEN 1 AND 200),
  membership_id uuid NOT NULL,
  assignment_id text NULL CHECK (assignment_id IS NULL OR length(btrim(assignment_id)) BETWEEN 1 AND 200),
  reason text NOT NULL CHECK (length(btrim(reason)) BETWEEN 1 AND 1000),
  idempotency_key text NOT NULL CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (tenant_id, objection_id),
  UNIQUE (tenant_id, actor_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id, confirmation_id)
    REFERENCES schedule_confirmations(tenant_id, store_id, id),
  FOREIGN KEY (tenant_id, cycle_id) REFERENCES schedule_cycles(tenant_id, id)
);
ALTER TABLE schedule_participant_objections ENABLE ROW LEVEL SECURITY;
ALTER TABLE schedule_participant_objections FORCE ROW LEVEL SECURITY;

CREATE POLICY schedule_objection_self_read ON schedule_participant_objections
  FOR SELECT TO app USING (
    tenant_id=app.current_tenant_id()
    AND actor_id=app.current_actor_id() AND app.current_actor_role()='staff'
  );
CREATE POLICY schedule_objection_manager_read ON schedule_participant_objections
  FOR SELECT TO app USING (
    tenant_id=app.current_tenant_id()
    AND app.current_actor_role() IN ('owner','hq_admin','store_manager')
  );
CREATE POLICY schedule_objection_self_insert ON schedule_participant_objections
  FOR INSERT TO app WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND actor_id=app.current_actor_id() AND app.current_actor_role()='staff'
    AND EXISTS (
      SELECT 1 FROM tenant_memberships m JOIN staff s
        ON s.tenant_id=m.tenant_id AND s.staff_id=m.user_id
      WHERE m.id=schedule_participant_objections.membership_id
        AND m.tenant_id=schedule_participant_objections.tenant_id
        AND m.user_id=schedule_participant_objections.actor_id
        AND m.store_id=schedule_participant_objections.store_id
        AND m.role='staff' AND m.status='active' AND s.employment_status='employed'
    )
    AND EXISTS (
      SELECT 1 FROM schedule_confirmations c
      JOIN schedule_cycles cycle ON cycle.tenant_id=c.tenant_id AND cycle.id=c.cycle_id
      JOIN schedule_approval_preparations p ON p.tenant_id=c.tenant_id AND p.id=c.preparation_id
      WHERE c.tenant_id=schedule_participant_objections.tenant_id
        AND c.id=schedule_participant_objections.confirmation_id
        AND c.store_id=schedule_participant_objections.store_id
        AND c.cycle_id=schedule_participant_objections.cycle_id
        AND c.draft_version=schedule_participant_objections.draft_version
        AND cycle.confirmed_version=c.draft_version
        AND schedule_participant_objections.actor_id=ANY(p.recipient_ids)
    )
  );
REVOKE ALL ON schedule_participant_objections FROM PUBLIC, app, authenticated;
GRANT SELECT, INSERT ON schedule_participant_objections TO app;
CREATE TRIGGER schedule_participant_objections_immutable
  BEFORE UPDATE OR DELETE ON schedule_participant_objections
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();

CREATE TABLE schedule_objection_responses (
  tenant_id uuid NOT NULL,
  response_id uuid NOT NULL,
  store_id uuid NOT NULL,
  objection_id uuid NOT NULL,
  responder_id text NOT NULL CHECK (length(btrim(responder_id)) BETWEEN 1 AND 200),
  outcome text NOT NULL CHECK (outcome IN ('noted_no_change', 'revision_planned')),
  note text NOT NULL CHECK (length(btrim(note)) BETWEEN 1 AND 1000),
  idempotency_key text NOT NULL CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (tenant_id, response_id),
  -- One answer per objection. A later disagreement is a new objection, not a rewritten answer.
  UNIQUE (tenant_id, objection_id),
  UNIQUE (tenant_id, responder_id, idempotency_key),
  FOREIGN KEY (tenant_id, objection_id)
    REFERENCES schedule_participant_objections(tenant_id, objection_id)
);
ALTER TABLE schedule_objection_responses ENABLE ROW LEVEL SECURITY;
ALTER TABLE schedule_objection_responses FORCE ROW LEVEL SECURITY;
CREATE POLICY schedule_objection_response_read ON schedule_objection_responses
  FOR SELECT TO app USING (
    tenant_id=app.current_tenant_id()
    AND (
      app.current_actor_role() IN ('owner','hq_admin','store_manager')
      OR EXISTS (
        SELECT 1 FROM schedule_participant_objections o
        WHERE o.tenant_id=schedule_objection_responses.tenant_id
          AND o.objection_id=schedule_objection_responses.objection_id
          AND o.actor_id=app.current_actor_id()
      )
    )
  );
CREATE POLICY schedule_objection_response_insert ON schedule_objection_responses
  FOR INSERT TO app WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND responder_id=app.current_actor_id()
    AND app.current_actor_role() IN ('owner','hq_admin','store_manager')
  );
REVOKE ALL ON schedule_objection_responses FROM PUBLIC, app, authenticated;
GRANT SELECT, INSERT ON schedule_objection_responses TO app;
CREATE TRIGGER schedule_objection_responses_immutable
  BEFORE UPDATE OR DELETE ON schedule_objection_responses
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();

COMMENT ON TABLE schedule_participant_objections IS
  'Employee objection to one exact published schedule version; it does not change the schedule';
COMMENT ON TABLE schedule_objection_responses IS
  'Manager answer to an objection; a schedule change still needs a new draft and approval';
