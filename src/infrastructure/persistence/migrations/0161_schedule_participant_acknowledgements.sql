-- U08: explicit participant confirmation of exact published content, never read-on-GET.
-- Existing server app only; no new human role, credential, membership or execution grant.
CREATE TABLE schedule_participant_acknowledgements (
  tenant_id uuid NOT NULL,
  receipt_id uuid NOT NULL,
  store_id uuid NOT NULL,
  cycle_id uuid NOT NULL,
  confirmation_id uuid NOT NULL,
  draft_version integer NOT NULL CHECK (draft_version > 0),
  actor_id text NOT NULL CHECK (length(btrim(actor_id)) BETWEEN 1 AND 200),
  membership_id uuid NOT NULL,
  content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  acknowledged_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (tenant_id,receipt_id),
  UNIQUE (tenant_id,confirmation_id,actor_id),
  UNIQUE (tenant_id,actor_id,idempotency_key),
  FOREIGN KEY (tenant_id,store_id,confirmation_id)
    REFERENCES schedule_confirmations(tenant_id,store_id,id),
  FOREIGN KEY (tenant_id,cycle_id) REFERENCES schedule_cycles(tenant_id,id)
);
ALTER TABLE schedule_participant_acknowledgements ENABLE ROW LEVEL SECURITY;
ALTER TABLE schedule_participant_acknowledgements FORCE ROW LEVEL SECURITY;
CREATE POLICY schedule_acknowledgement_self_read ON schedule_participant_acknowledgements
  FOR SELECT TO app USING (
    tenant_id=app.current_tenant_id()
    AND actor_id=app.current_actor_id() AND app.current_actor_role()='staff'
    AND EXISTS (
      SELECT 1 FROM tenant_memberships m JOIN staff s
        ON s.tenant_id=m.tenant_id AND s.staff_id=m.user_id
      WHERE m.tenant_id=schedule_participant_acknowledgements.tenant_id
        AND m.user_id=schedule_participant_acknowledgements.actor_id AND m.store_id=schedule_participant_acknowledgements.store_id
        AND m.role='staff' AND m.status='active' AND s.employment_status='employed'
    )
  );
CREATE POLICY schedule_acknowledgement_self_insert ON schedule_participant_acknowledgements
  FOR INSERT TO app WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND actor_id=app.current_actor_id() AND app.current_actor_role()='staff'
    AND EXISTS (
      SELECT 1 FROM tenant_memberships m JOIN staff s
        ON s.tenant_id=m.tenant_id AND s.staff_id=m.user_id
      WHERE m.id=schedule_participant_acknowledgements.membership_id AND m.tenant_id=schedule_participant_acknowledgements.tenant_id
        AND m.user_id=schedule_participant_acknowledgements.actor_id AND m.store_id=schedule_participant_acknowledgements.store_id
        AND m.role='staff' AND m.status='active' AND s.employment_status='employed'
    )
    AND EXISTS (
      SELECT 1 FROM schedule_confirmations c
      JOIN schedule_cycles cycle ON cycle.tenant_id=c.tenant_id AND cycle.id=c.cycle_id
      JOIN schedule_approval_preparations p ON p.tenant_id=c.tenant_id AND p.id=c.preparation_id
      WHERE c.tenant_id=schedule_participant_acknowledgements.tenant_id
        AND c.id=schedule_participant_acknowledgements.confirmation_id AND c.store_id=schedule_participant_acknowledgements.store_id
        AND c.cycle_id=schedule_participant_acknowledgements.cycle_id
        AND c.draft_version=schedule_participant_acknowledgements.draft_version
        AND cycle.confirmed_version=c.draft_version
        AND schedule_participant_acknowledgements.actor_id=ANY(p.recipient_ids)
    )
  );
REVOKE ALL ON schedule_participant_acknowledgements FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON schedule_participant_acknowledgements TO app;
CREATE TRIGGER schedule_participant_acknowledgements_immutable
  BEFORE UPDATE OR DELETE ON schedule_participant_acknowledgements
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
COMMENT ON TABLE schedule_participant_acknowledgements IS
  'Explicit employee receipt for the exact published participant content; no approval or delivery claim';
