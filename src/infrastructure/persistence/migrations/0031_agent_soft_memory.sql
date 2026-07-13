-- PLAN_39 M4 -- governed, propose-only soft preferences.
-- Canonical state, policy, OKF facts and raw conversation content have no column here.

ALTER TABLE consent_records
  ADD CONSTRAINT consent_records_tenant_id_id_unique UNIQUE (tenant_id,id);

CREATE TABLE agent_soft_memories (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  user_id uuid NOT NULL,
  agent_name text NOT NULL CHECK (agent_name ~ '^[a-z][a-z0-9-]{0,63}$'),
  memory_kind text NOT NULL CHECK (memory_kind IN ('communication','format','style')),
  memory_key text NOT NULL,
  value text NULL CHECK (value IS NULL OR (length(value) BETWEEN 1 AND 200)),
  value_digest text NOT NULL CHECK (value_digest ~ '^[0-9a-f]{64}$'),
  provenance_ref text NOT NULL CHECK (provenance_ref LIKE '%:%' AND provenance_ref !~ '[[:space:]]'),
  source_digest text NOT NULL CHECK (source_digest ~ '^[0-9a-f]{64}$'),
  consent_ref text NOT NULL CHECK (consent_ref LIKE '%:%' AND consent_ref !~ '[[:space:]]'),
  consent_record_id uuid NOT NULL,
  legal_basis text NOT NULL CHECK (legal_basis = 'consent'),
  confidence numeric(4,3) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  status text NOT NULL CHECK (status IN (
    'proposed','quarantined','active','superseded','expired','tombstoned'
  )),
  quarantine_reasons text[] NOT NULL DEFAULT '{}',
  requires_approval boolean NOT NULL DEFAULT true CHECK (requires_approval = true),
  conflicts_with uuid NULL,
  conflicts_with_version integer NULL CHECK (conflicts_with_version IS NULL OR conflicts_with_version > 0),
  proposed_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK (expires_at > proposed_at),
  approved_at timestamptz NULL,
  approved_by uuid NULL,
  approval_ref text NULL CHECK (approval_ref IS NULL OR (approval_ref LIKE '%:%' AND approval_ref !~ '[[:space:]]')),
  approval_request_id uuid NULL,
  consent_withdrawn_at timestamptz NULL,
  tombstoned_at timestamptz NULL,
  tombstone_reason text NULL,
  version integer NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, user_id) REFERENCES users(tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id,consent_record_id) REFERENCES consent_records(tenant_id,id),
  FOREIGN KEY (tenant_id,approved_by) REFERENCES users(tenant_id,id),
  FOREIGN KEY (tenant_id,approval_request_id) REFERENCES approval_requests(tenant_id,id),
  FOREIGN KEY (tenant_id, conflicts_with) REFERENCES agent_soft_memories(tenant_id, id),
  CHECK ((conflicts_with IS NULL) = (conflicts_with_version IS NULL)),
  CHECK (value IS NOT NULL OR cardinality(quarantine_reasons) > 0),
  CHECK (status <> 'quarantined' OR (value IS NULL AND cardinality(quarantine_reasons) > 0)),
  CHECK (status <> 'active' OR (
    approved_at IS NOT NULL AND approved_by IS NOT NULL AND approval_ref IS NOT NULL
    AND approval_request_id IS NOT NULL
  ))
);

CREATE UNIQUE INDEX agent_soft_memory_one_active_key
  ON agent_soft_memories (tenant_id,user_id,agent_name,memory_kind,memory_key)
  WHERE status = 'active';
CREATE INDEX agent_soft_memory_retrieval
  ON agent_soft_memories (tenant_id,user_id,agent_name,expires_at)
  WHERE status = 'active' AND consent_withdrawn_at IS NULL;
CREATE INDEX agent_soft_memory_retention
  ON agent_soft_memories (tenant_id,expires_at)
  WHERE status IN ('proposed','active');

CREATE TABLE agent_soft_memory_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  user_id uuid NOT NULL,
  memory_id uuid NOT NULL,
  event_name text NOT NULL CHECK (event_name IN (
    'proposed','quarantined','approved','deleted','consent_withdrawn','expired'
  )),
  actor_id text NOT NULL,
  event_ref text NOT NULL CHECK (event_ref LIKE '%:%' AND event_ref !~ '[[:space:]]'),
  details jsonb NOT NULL DEFAULT '{}',
  occurred_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id,user_id) REFERENCES users(tenant_id,id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id,memory_id) REFERENCES agent_soft_memories(tenant_id,id)
);

CREATE OR REPLACE FUNCTION app.restrict_soft_memory_update()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.user_id IS DISTINCT FROM OLD.user_id
     OR NEW.agent_name IS DISTINCT FROM OLD.agent_name
     OR NEW.memory_kind IS DISTINCT FROM OLD.memory_kind
     OR NEW.memory_key IS DISTINCT FROM OLD.memory_key
     OR NEW.value IS DISTINCT FROM OLD.value
     OR NEW.value_digest IS DISTINCT FROM OLD.value_digest
     OR NEW.provenance_ref IS DISTINCT FROM OLD.provenance_ref
     OR NEW.source_digest IS DISTINCT FROM OLD.source_digest
     OR NEW.consent_ref IS DISTINCT FROM OLD.consent_ref
     OR NEW.consent_record_id IS DISTINCT FROM OLD.consent_record_id
     OR NEW.legal_basis IS DISTINCT FROM OLD.legal_basis
     OR NEW.confidence IS DISTINCT FROM OLD.confidence
     OR NEW.quarantine_reasons IS DISTINCT FROM OLD.quarantine_reasons
     OR NEW.requires_approval IS DISTINCT FROM OLD.requires_approval
     OR NEW.conflicts_with IS DISTINCT FROM OLD.conflicts_with
     OR NEW.conflicts_with_version IS DISTINCT FROM OLD.conflicts_with_version
     OR NEW.proposed_at IS DISTINCT FROM OLD.proposed_at
     OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
  THEN
    RAISE EXCEPTION 'soft memory value and provenance are immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.version <> OLD.version + 1 THEN
    RAISE EXCEPTION 'soft memory update requires version CAS' USING ERRCODE='40001';
  END IF;
  IF OLD.status <> 'proposed' AND (
    NEW.approved_at IS DISTINCT FROM OLD.approved_at OR
    NEW.approved_by IS DISTINCT FROM OLD.approved_by OR
    NEW.approval_ref IS DISTINCT FROM OLD.approval_ref OR
    NEW.approval_request_id IS DISTINCT FROM OLD.approval_request_id
  ) THEN
    RAISE EXCEPTION 'soft memory approval evidence is immutable' USING ERRCODE='42501';
  END IF;
  IF OLD.status IN ('superseded','expired','tombstoned') THEN
    RAISE EXCEPTION 'terminal soft memory is immutable' USING ERRCODE='42501';
  END IF;
  IF NOT (
    (OLD.status='proposed' AND NEW.status IN ('active','expired','tombstoned')) OR
    (OLD.status='quarantined' AND NEW.status='tombstoned') OR
    (OLD.status='active' AND NEW.status IN ('superseded','expired','tombstoned'))
  ) THEN
    RAISE EXCEPTION 'invalid soft memory lifecycle transition' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS restrict_soft_memory_update ON agent_soft_memories;
CREATE TRIGGER restrict_soft_memory_update
  BEFORE UPDATE ON agent_soft_memories
  FOR EACH ROW EXECUTE FUNCTION app.restrict_soft_memory_update();

CREATE OR REPLACE FUNCTION app.reject_soft_memory_event_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'soft memory audit is append-only' USING ERRCODE='42501';
END
$$;
DROP TRIGGER IF EXISTS soft_memory_event_append_only ON agent_soft_memory_events;
CREATE TRIGGER soft_memory_event_append_only
  BEFORE UPDATE OR DELETE ON agent_soft_memory_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_soft_memory_event_mutation();

ALTER TABLE agent_soft_memories ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_soft_memories FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_soft_memories FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

ALTER TABLE agent_soft_memory_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_soft_memory_events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_soft_memory_events FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT,INSERT,UPDATE ON agent_soft_memories TO app;
GRANT SELECT,INSERT ON agent_soft_memory_events TO app;
REVOKE DELETE,TRUNCATE ON agent_soft_memories,agent_soft_memory_events FROM app;
REVOKE UPDATE ON agent_soft_memory_events FROM app;
GRANT EXECUTE ON FUNCTION app.restrict_soft_memory_update() TO app;
GRANT EXECUTE ON FUNCTION app.reject_soft_memory_event_mutation() TO app;
