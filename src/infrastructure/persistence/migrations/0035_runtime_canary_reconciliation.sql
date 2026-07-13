-- PLAN_39 M2 -- exactly-once consumption of fixed-window runtime canary evidence.

ALTER TABLE promotion_proposals
  ADD CONSTRAINT promotion_proposals_tenant_id_id_key UNIQUE (tenant_id, id);

CREATE TABLE runtime_canary_evidence_consumptions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  evidence_ref text NOT NULL,
  proposal_id uuid NOT NULL,
  actor_id text NOT NULL CHECK (btrim(actor_id) <> ''),
  action text NOT NULL CHECK (action IN ('hold','promote','rollback')),
  rollout_before integer NOT NULL CHECK (rollout_before BETWEEN 0 AND 100),
  rollout_after integer NOT NULL CHECK (rollout_after BETWEEN 0 AND 100),
  consumed_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, evidence_ref)
    REFERENCES runtime_canary_evidence(tenant_id, evidence_ref),
  FOREIGN KEY (tenant_id, proposal_id)
    REFERENCES promotion_proposals(tenant_id, id),
  UNIQUE (tenant_id, evidence_ref)
);

CREATE INDEX runtime_canary_consumption_stage_idx
  ON runtime_canary_evidence_consumptions (tenant_id, proposal_id, consumed_at DESC);

CREATE TRIGGER runtime_canary_evidence_consumption_append_only
  BEFORE UPDATE OR DELETE ON runtime_canary_evidence_consumptions
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

ALTER TABLE runtime_canary_evidence_consumptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE runtime_canary_evidence_consumptions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON runtime_canary_evidence_consumptions FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
GRANT SELECT, INSERT ON runtime_canary_evidence_consumptions TO app;
REVOKE UPDATE, DELETE, TRUNCATE ON runtime_canary_evidence_consumptions FROM app;
