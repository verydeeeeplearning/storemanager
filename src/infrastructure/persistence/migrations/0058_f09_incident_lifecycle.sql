-- PLAN_43 / PLAN_40 F09: bounded, manual Store Incident lifecycle.
-- No table or function in this migration can contact emergency services, insurers,
-- vendors, or physical devices.  External coordination remains a future approved pilot.

CREATE TABLE incident_runbook_versions (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  runbook_id uuid NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  incident_type text NOT NULL CHECK (incident_type IN (
    'payment_system_outage','critical_staff_absence','agent_connector_failure',
    'facility_issue_reported','safety_or_medical','privacy_or_security'
  )),
  severity_min integer NOT NULL CHECK (severity_min BETWEEN 0 AND 3),
  severity_max integer NOT NULL CHECK (severity_max BETWEEN severity_min AND 3),
  step_codes text[] NOT NULL CHECK (cardinality(step_codes) > 0),
  forbidden_actions text[] NOT NULL CHECK (cardinality(forbidden_actions) > 0),
  review_signature_ref text NOT NULL CHECK (
    char_length(review_signature_ref) BETWEEN 4 AND 513
    AND review_signature_ref ~ '^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$'
  ),
  reviewed_by text NOT NULL CHECK (btrim(reviewed_by) <> ''),
  effective_from timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK (expires_at > effective_from),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, runbook_id, version),
  CHECK (array_position(step_codes, NULL) IS NULL),
  CHECK (array_position(forbidden_actions, NULL) IS NULL)
);
CREATE INDEX incident_runbook_lookup_idx ON incident_runbook_versions
  (tenant_id, incident_type, effective_from, expires_at, version DESC);

CREATE TABLE incidents (
  incident_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  incident_type text NOT NULL CHECK (incident_type IN (
    'payment_system_outage','critical_staff_absence','agent_connector_failure',
    'facility_issue_reported','safety_or_medical','privacy_or_security'
  )),
  severity text NOT NULL CHECK (severity IN ('S0','S1','S2','S3')),
  confidence double precision NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  state text NOT NULL CHECK (state IN (
    'reported','acknowledged','active','needs_takeover','resolved','reopened'
  )),
  declared_by text NOT NULL CHECK (btrim(declared_by) <> ''),
  owner_ref text NULL CHECK (owner_ref IS NULL OR btrim(owner_ref) <> ''),
  commander_role text NULL CHECK (
    commander_role IS NULL OR commander_role IN ('owner','hq_admin','store_manager')
  ),
  source_ref text NOT NULL CHECK (
    char_length(source_ref) BETWEEN 4 AND 513
    AND source_ref ~ '^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$'
  ),
  redacted_summary_ref text NOT NULL CHECK (
    char_length(redacted_summary_ref) BETWEEN 10 AND 489
    AND redacted_summary_ref ~ '^redacted:[A-Za-z0-9._:/-]+$'
  ),
  started_at timestamptz NOT NULL,
  next_check_at timestamptz NOT NULL CHECK (next_check_at >= started_at),
  resolved_at timestamptz NULL CHECK (resolved_at IS NULL OR resolved_at >= started_at),
  runbook_id uuid NULL,
  runbook_version integer NULL CHECK (runbook_version IS NULL OR runbook_version > 0),
  feature_id text NOT NULL DEFAULT 'F09' CHECK (feature_id = 'F09'),
  capability_id text NOT NULL DEFAULT 'inc01' CHECK (capability_id = 'inc01'),
  version integer NOT NULL CHECK (version > 0),
  updated_at timestamptz NOT NULL CHECK (updated_at >= started_at),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, store_id, incident_id),
  UNIQUE (tenant_id, store_id, source_ref),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, runbook_id, runbook_version)
    REFERENCES incident_runbook_versions(tenant_id, runbook_id, version),
  CHECK ((owner_ref IS NULL) = (commander_role IS NULL)),
  CHECK ((runbook_id IS NULL) = (runbook_version IS NULL))
);
CREATE INDEX incidents_store_state_check_idx
  ON incidents (tenant_id, store_id, state, next_check_at, incident_id);

CREATE TABLE incident_facts (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  incident_id uuid NOT NULL,
  fact_ref text NOT NULL CHECK (
    char_length(fact_ref) BETWEEN 4 AND 513
    AND fact_ref ~ '^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$'
  ),
  fact_code text NOT NULL CHECK (btrim(fact_code) <> '' AND length(fact_code) <= 100),
  value_ref text NOT NULL CHECK (
    char_length(value_ref) BETWEEN 4 AND 513
    AND value_ref ~ '^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$'
  ),
  source_ref text NOT NULL CHECK (
    char_length(source_ref) BETWEEN 4 AND 513
    AND source_ref ~ '^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$'
  ),
  observed_at timestamptz NOT NULL,
  status text NOT NULL CHECK (status IN ('known','reported','unknown','disputed')),
  confidence double precision NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  verified_by text NULL CHECK (verified_by IS NULL OR btrim(verified_by) <> ''),
  PRIMARY KEY (tenant_id, incident_id, fact_ref),
  FOREIGN KEY (tenant_id, store_id, incident_id)
    REFERENCES incidents(tenant_id, store_id, incident_id),
  CHECK ((status = 'known' AND verified_by IS NOT NULL) OR
         (status <> 'known' AND verified_by IS NULL))
);

CREATE TABLE incident_step_attestations (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  incident_id uuid NOT NULL,
  execution_ref text NOT NULL CHECK (
    char_length(execution_ref) BETWEEN 4 AND 513
    AND execution_ref ~ '^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$'
  ),
  incident_version integer NOT NULL CHECK (incident_version > 1),
  step_code text NOT NULL CHECK (btrim(step_code) <> '' AND length(step_code) <= 100),
  actor_ref text NOT NULL CHECK (btrim(actor_ref) <> ''),
  occurred_at timestamptz NOT NULL,
  evidence_refs text[] NOT NULL CHECK (cardinality(evidence_refs) > 0),
  manual boolean NOT NULL DEFAULT true CHECK (manual),
  external_effect_performed boolean NOT NULL DEFAULT false CHECK (NOT external_effect_performed),
  PRIMARY KEY (tenant_id, incident_id, execution_ref),
  UNIQUE (tenant_id, incident_id, step_code),
  FOREIGN KEY (tenant_id, store_id, incident_id)
    REFERENCES incidents(tenant_id, store_id, incident_id),
  CHECK (array_position(evidence_refs, NULL) IS NULL)
);

CREATE TABLE incident_closure_attestations (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  incident_id uuid NOT NULL,
  attestation_ref text NOT NULL CHECK (
    char_length(attestation_ref) BETWEEN 4 AND 513
    AND attestation_ref ~ '^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$'
  ),
  incident_version integer NOT NULL CHECK (incident_version > 1),
  resolution_code text NOT NULL CHECK (
    resolution_code IN ('restored','contained','false_alarm','human_handoff')
  ),
  actor_ref text NOT NULL CHECK (btrim(actor_ref) <> ''),
  occurred_at timestamptz NOT NULL,
  evidence_refs text[] NOT NULL CHECK (cardinality(evidence_refs) > 0),
  residual_risk_ref text NOT NULL CHECK (
    char_length(residual_risk_ref) BETWEEN 4 AND 513
    AND residual_risk_ref ~ '^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$'
  ),
  external_effect_performed boolean NOT NULL DEFAULT false CHECK (NOT external_effect_performed),
  PRIMARY KEY (tenant_id, incident_id, attestation_ref),
  FOREIGN KEY (tenant_id, store_id, incident_id)
    REFERENCES incidents(tenant_id, store_id, incident_id),
  CHECK (array_position(evidence_refs, NULL) IS NULL)
);

CREATE TABLE incident_events (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  incident_id uuid NOT NULL,
  event_ref text NOT NULL CHECK (
    char_length(event_ref) BETWEEN 4 AND 513
    AND event_ref ~ '^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$'
  ),
  incident_version integer NOT NULL CHECK (incident_version > 0),
  event_type text NOT NULL CHECK (event_type IN (
    'reported','fact_added','acknowledged','runbook_step_attested',
    'takeover','resolved','reopened'
  )),
  actor_ref text NOT NULL CHECK (btrim(actor_ref) <> ''),
  occurred_at timestamptz NOT NULL,
  evidence_refs text[] NOT NULL DEFAULT '{}',
  external_effect_performed boolean NOT NULL DEFAULT false CHECK (NOT external_effect_performed),
  PRIMARY KEY (tenant_id, incident_id, event_ref),
  UNIQUE (tenant_id, incident_id, incident_version),
  FOREIGN KEY (tenant_id, store_id, incident_id)
    REFERENCES incidents(tenant_id, store_id, incident_id),
  CHECK (array_position(evidence_refs, NULL) IS NULL)
);
CREATE INDEX incident_events_timeline_idx
  ON incident_events (tenant_id, store_id, incident_id, occurred_at, event_ref);

CREATE OR REPLACE FUNCTION app.restrict_incident_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.incident_id IS DISTINCT FROM OLD.incident_id
     OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.store_id IS DISTINCT FROM OLD.store_id
     OR NEW.incident_type IS DISTINCT FROM OLD.incident_type
     OR NEW.severity IS DISTINCT FROM OLD.severity
     OR NEW.confidence IS DISTINCT FROM OLD.confidence
     OR NEW.declared_by IS DISTINCT FROM OLD.declared_by
     OR NEW.source_ref IS DISTINCT FROM OLD.source_ref
     OR NEW.redacted_summary_ref IS DISTINCT FROM OLD.redacted_summary_ref
     OR NEW.started_at IS DISTINCT FROM OLD.started_at
     OR NEW.runbook_id IS DISTINCT FROM OLD.runbook_id
     OR NEW.runbook_version IS DISTINCT FROM OLD.runbook_version
     OR NEW.feature_id IS DISTINCT FROM OLD.feature_id
     OR NEW.capability_id IS DISTINCT FROM OLD.capability_id
  THEN
    RAISE EXCEPTION 'incident identity, classification, and frozen runbook are immutable'
      USING ERRCODE='42501';
  END IF;
  IF NEW.version <> OLD.version + 1 THEN
    RAISE EXCEPTION 'incident update requires version CAS' USING ERRCODE='40001';
  END IF;
  IF NEW.updated_at < OLD.updated_at THEN
    RAISE EXCEPTION 'incident audit clock cannot move backwards' USING ERRCODE='23514';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM incident_events e
    WHERE e.tenant_id=NEW.tenant_id AND e.incident_id=NEW.incident_id
      AND e.incident_version=NEW.version
  ) THEN
    RAISE EXCEPTION 'incident update requires an append-only version event'
      USING ERRCODE='23514';
  END IF;
  IF NOT (CASE OLD.state
    WHEN 'reported' THEN NEW.state IN ('reported','acknowledged','needs_takeover')
    WHEN 'acknowledged' THEN NEW.state IN (
      'acknowledged','active','needs_takeover','resolved'
    )
    WHEN 'active' THEN NEW.state IN ('active','needs_takeover','resolved')
    WHEN 'needs_takeover' THEN NEW.state IN ('needs_takeover','resolved')
    WHEN 'resolved' THEN NEW.state = 'reopened'
    WHEN 'reopened' THEN NEW.state IN ('reopened','acknowledged','needs_takeover','resolved')
    ELSE false
  END) THEN
    RAISE EXCEPTION 'invalid incident lifecycle transition' USING ERRCODE='23514';
  END IF;
  IF NEW.state = 'active' AND OLD.state <> 'active' AND NOT EXISTS (
    SELECT 1 FROM incident_step_attestations s
    WHERE s.tenant_id=NEW.tenant_id AND s.incident_id=NEW.incident_id
      AND s.incident_version=NEW.version
  ) THEN
    RAISE EXCEPTION 'active incident requires a reviewed runbook step attestation'
      USING ERRCODE='23514';
  END IF;
  IF NEW.state = 'resolved' AND NOT EXISTS (
    SELECT 1 FROM incident_closure_attestations c
    WHERE c.tenant_id=NEW.tenant_id AND c.incident_id=NEW.incident_id
      AND c.incident_version=NEW.version
  ) THEN
    RAISE EXCEPTION 'resolved incident requires human closure attestation'
      USING ERRCODE='23514';
  END IF;
  IF (NEW.state = 'resolved') <> (NEW.resolved_at IS NOT NULL) THEN
    RAISE EXCEPTION 'resolved_at must match resolved incident state' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER restrict_incident_update
  BEFORE UPDATE ON incidents
  FOR EACH ROW EXECUTE FUNCTION app.restrict_incident_update();

CREATE OR REPLACE FUNCTION app.reject_incident_history_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'incident facts, attestations, and events are append-only'
    USING ERRCODE='42501';
END
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'incident_runbook_versions','incident_facts','incident_step_attestations',
    'incident_closure_attestations','incident_events'
  ] LOOP
    EXECUTE format(
      'CREATE TRIGGER incident_history_append_only BEFORE UPDATE OR DELETE ON %I '
      'FOR EACH ROW EXECUTE FUNCTION app.reject_incident_history_mutation()', t
    );
  END LOOP;
END
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'incident_runbook_versions','incidents','incident_facts',
    'incident_step_attestations','incident_closure_attestations','incident_events'
  ] LOOP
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

GRANT SELECT ON incident_runbook_versions TO app;
GRANT SELECT,INSERT,UPDATE ON incidents TO app;
GRANT SELECT,INSERT ON incident_facts,incident_step_attestations,
  incident_closure_attestations,incident_events TO app;
REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON incident_runbook_versions FROM app;
REVOKE DELETE,TRUNCATE ON incidents,incident_facts,incident_step_attestations,
  incident_closure_attestations,incident_events FROM app;
REVOKE UPDATE ON incident_facts,incident_step_attestations,
  incident_closure_attestations,incident_events FROM app;
REVOKE ALL ON FUNCTION app.restrict_incident_update() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.reject_incident_history_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.restrict_incident_update() TO app;
GRANT EXECUTE ON FUNCTION app.reject_incident_history_mutation() TO app;
