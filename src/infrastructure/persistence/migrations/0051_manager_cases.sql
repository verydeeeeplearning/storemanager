-- PLAN_40 WP3: durable ManagerCase coordination state.
-- Runtime, approval, outbox, domain and receipt rows remain canonical in their
-- existing tables; manager_case_links contains opaque links only.

CREATE TABLE manager_cases (
  case_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NULL,
  kind text NOT NULL CHECK (kind IN ('task','decision','approval','exception')),
  feature_id text NOT NULL CHECK (feature_id ~ '^F(0[1-9]|10)$'),
  primary_capability_id text NOT NULL CHECK (
    primary_capability_id ~ '^[a-z][a-z0-9]{2,31}$'
  ),
  contributing_capability_refs text[] NOT NULL DEFAULT '{}',
  source_type text NOT NULL CHECK (btrim(source_type) <> ''),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  source_fingerprint text NOT NULL CHECK (source_fingerprint ~ '^[0-9a-f]{64}$'),
  goal_ref text NOT NULL CHECK (btrim(goal_ref) <> ''),
  title text NOT NULL CHECK (btrim(title) <> ''),
  severity text NOT NULL CHECK (severity IN ('normal','info','attention','urgent','critical')),
  user_attention text NOT NULL CHECK (user_attention IN ('none','digest','decision','immediate')),
  next_user_action jsonb NULL CHECK (
    next_user_action IS NULL OR jsonb_typeof(next_user_action) = 'object'
  ),
  owner_kind text NOT NULL CHECK (owner_kind IN (
    'agent','staff','store_manager','hq_admin','owner','scoped_specialist','external'
  )),
  owner_ref text NOT NULL CHECK (btrim(owner_ref) <> ''),
  due_at timestamptz NULL,
  next_check_at timestamptz NULL,
  confidence numeric(6,5) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  confidence_basis text NOT NULL CHECK (btrim(confidence_basis) <> ''),
  freshness jsonb NOT NULL CHECK (jsonb_typeof(freshness) = 'object'),
  delivery_evidence_level text NOT NULL CHECK (delivery_evidence_level IN (
    'CONTRACT_ONLY','LOCAL_INTEGRATED','HOSTED_VERIFIED','PILOT_VERIFIED','PRODUCTION_ACTIVE'
  )),
  data_source_mode text NOT NULL CHECK (data_source_mode IN (
    'LIVE','USER_INPUT','CSV','MANUAL_ATTESTATION','FIXTURE','MIXED'
  )),
  effect_capability text NOT NULL CHECK (effect_capability IN (
    'READ_ONLY','PROPOSAL_ONLY','INTERNAL_WRITE','EXTERNAL_EFFECT','BLOCKED'
  )),
  canonical_refs text[] NOT NULL DEFAULT '{}',
  run_refs text[] NOT NULL DEFAULT '{}',
  approval_refs text[] NOT NULL DEFAULT '{}',
  outbox_refs text[] NOT NULL DEFAULT '{}',
  receipt_refs text[] NOT NULL DEFAULT '{}',
  evidence_refs text[] NOT NULL DEFAULT '{}',
  lifecycle text NOT NULL CHECK (lifecycle IN (
    'detected','assessing','planned','awaiting_approval','executing','monitoring',
    'resolved','cancelled','failed','needs_takeover'
  )),
  version integer NOT NULL CHECK (version > 0),
  opened_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL CHECK (updated_at >= opened_at),
  resolved_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, case_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (array_position(contributing_capability_refs, NULL) IS NULL),
  CHECK (array_position(canonical_refs, NULL) IS NULL),
  CHECK (array_position(run_refs, NULL) IS NULL),
  CHECK (array_position(approval_refs, NULL) IS NULL),
  CHECK (array_position(outbox_refs, NULL) IS NULL),
  CHECK (array_position(receipt_refs, NULL) IS NULL),
  CHECK (array_position(evidence_refs, NULL) IS NULL),
  CHECK (kind <> 'approval' OR cardinality(approval_refs) > 0),
  CHECK (lifecycle <> 'awaiting_approval' OR cardinality(approval_refs) > 0),
  CHECK ((lifecycle = 'resolved') = (resolved_at IS NOT NULL)),
  CHECK (
    lifecycle <> 'resolved'
    OR effect_capability <> 'EXTERNAL_EFFECT'
    OR cardinality(receipt_refs) > 0
  )
);

CREATE UNIQUE INDEX manager_cases_open_source_unique
  ON manager_cases (tenant_id, source_fingerprint)
  WHERE lifecycle NOT IN ('resolved','cancelled');
CREATE INDEX manager_cases_open_attention_due_idx
  ON manager_cases (tenant_id, store_id, user_attention, lifecycle, due_at)
  WHERE lifecycle NOT IN ('resolved','cancelled');

CREATE TABLE manager_case_events (
  event_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NULL,
  case_id uuid NOT NULL,
  event_type text NOT NULL CHECK (btrim(event_type) <> ''),
  actor_type text NOT NULL CHECK (btrim(actor_type) <> ''),
  actor_ref text NOT NULL CHECK (btrim(actor_ref) <> ''),
  source_type text NOT NULL CHECK (btrim(source_type) <> ''),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  occurred_at timestamptz NOT NULL,
  ingested_at timestamptz NOT NULL,
  idempotency_key text NOT NULL CHECK (btrim(idempotency_key) <> ''),
  payload_ref text NOT NULL CHECK (btrim(payload_ref) <> ''),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  evidence_refs text[] NOT NULL DEFAULT '{}',
  runtime_identity_ref text NULL,
  policy_snapshot_ref text NULL,
  redaction_profile text NOT NULL CHECK (btrim(redaction_profile) <> ''),
  UNIQUE (tenant_id, event_id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, case_id) REFERENCES manager_cases(tenant_id, case_id),
  CHECK (array_position(evidence_refs, NULL) IS NULL)
);
CREATE INDEX manager_case_events_timeline_idx
  ON manager_case_events (tenant_id, case_id, occurred_at, event_id);

CREATE TABLE manager_case_links (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NULL,
  case_id uuid NOT NULL,
  ref_kind text NOT NULL CHECK (ref_kind IN (
    'capability','domain','run','approval','outbox','receipt','evidence'
  )),
  ref_id text NOT NULL CHECK (btrim(ref_id) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, case_id, ref_kind, ref_id),
  FOREIGN KEY (tenant_id, case_id) REFERENCES manager_cases(tenant_id, case_id)
);
CREATE INDEX manager_case_links_reverse_idx
  ON manager_case_links (tenant_id, ref_kind, ref_id);

CREATE OR REPLACE FUNCTION app.validate_manager_case_child_scope()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM manager_cases c
    WHERE c.tenant_id = NEW.tenant_id
      AND c.case_id = NEW.case_id
      AND c.store_id IS NOT DISTINCT FROM NEW.store_id
  ) THEN
    RAISE EXCEPTION 'manager case child store scope mismatch' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER validate_manager_case_event_scope
  BEFORE INSERT ON manager_case_events
  FOR EACH ROW EXECUTE FUNCTION app.validate_manager_case_child_scope();
CREATE TRIGGER validate_manager_case_link_scope
  BEFORE INSERT ON manager_case_links
  FOR EACH ROW EXECUTE FUNCTION app.validate_manager_case_child_scope();

CREATE OR REPLACE FUNCTION app.restrict_manager_case_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.case_id IS DISTINCT FROM OLD.case_id
     OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.store_id IS DISTINCT FROM OLD.store_id
     OR NEW.kind IS DISTINCT FROM OLD.kind
     OR NEW.feature_id IS DISTINCT FROM OLD.feature_id
     OR NEW.primary_capability_id IS DISTINCT FROM OLD.primary_capability_id
     OR NEW.source_type IS DISTINCT FROM OLD.source_type
     OR NEW.source_ref IS DISTINCT FROM OLD.source_ref
     OR NEW.source_fingerprint IS DISTINCT FROM OLD.source_fingerprint
     OR NEW.goal_ref IS DISTINCT FROM OLD.goal_ref
     OR NEW.opened_at IS DISTINCT FROM OLD.opened_at
  THEN
    RAISE EXCEPTION 'manager case identity and source are immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.version <> OLD.version + 1 THEN
    RAISE EXCEPTION 'manager case update requires version CAS' USING ERRCODE='40001';
  END IF;
  -- canonical_refs is the *current* plan/fact set, not an audit link: revise-plan
  -- swaps a superseded plan ref out (and preserves it in evidence_refs), so it is
  -- deliberately excluded from the append-only guarantee below.
  IF NOT OLD.run_refs <@ NEW.run_refs
     OR NOT OLD.approval_refs <@ NEW.approval_refs
     OR NOT OLD.outbox_refs <@ NEW.outbox_refs
     OR NOT OLD.receipt_refs <@ NEW.receipt_refs
     OR NOT OLD.evidence_refs <@ NEW.evidence_refs
  THEN
    RAISE EXCEPTION 'manager case authority and evidence links are append-only'
      USING ERRCODE='42501';
  END IF;
  IF NOT (CASE OLD.lifecycle
    WHEN 'detected' THEN NEW.lifecycle IN ('assessing','cancelled')
    WHEN 'assessing' THEN NEW.lifecycle IN ('planned','cancelled','failed','needs_takeover')
    -- 'planned' self-transition is revise-plan superseding the current plan.
    WHEN 'planned' THEN NEW.lifecycle IN (
      'planned','awaiting_approval','executing','monitoring','cancelled','failed',
      'needs_takeover'
    )
    WHEN 'awaiting_approval' THEN NEW.lifecycle IN (
      'executing','cancelled','failed','needs_takeover'
    )
    WHEN 'executing' THEN NEW.lifecycle IN ('monitoring','resolved','failed','needs_takeover')
    WHEN 'monitoring' THEN NEW.lifecycle IN ('executing','resolved','failed','needs_takeover')
    -- After a takeover stopped automation the owner may either resume read-only
    -- monitoring ('monitoring', no external effect) or supersede the remaining
    -- plan via revise-plan ('planned'); both are exposed by _available_actions.
    WHEN 'needs_takeover' THEN NEW.lifecycle IN (
      'assessing','cancelled','monitoring','planned'
    )
    WHEN 'failed' THEN NEW.lifecycle = 'needs_takeover'
    WHEN 'resolved' THEN NEW.lifecycle = 'assessing'
    WHEN 'cancelled' THEN false
    ELSE false
  END) THEN
    RAISE EXCEPTION 'invalid manager case lifecycle transition' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER restrict_manager_case_update
  BEFORE UPDATE ON manager_cases
  FOR EACH ROW EXECUTE FUNCTION app.restrict_manager_case_update();

CREATE OR REPLACE FUNCTION app.reject_manager_case_audit_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'manager case audit is append-only' USING ERRCODE='42501';
END
$$;
CREATE TRIGGER manager_case_event_append_only
  BEFORE UPDATE OR DELETE ON manager_case_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_case_audit_mutation();
CREATE TRIGGER manager_case_link_append_only
  BEFORE UPDATE OR DELETE ON manager_case_links
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_case_audit_mutation();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['manager_cases','manager_case_events','manager_case_links'] LOOP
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

GRANT SELECT,INSERT,UPDATE ON manager_cases TO app;
GRANT SELECT,INSERT ON manager_case_events,manager_case_links TO app;
REVOKE DELETE,TRUNCATE ON manager_cases,manager_case_events,manager_case_links FROM app;
REVOKE UPDATE ON manager_case_events,manager_case_links FROM app;
REVOKE ALL ON FUNCTION app.validate_manager_case_child_scope() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.restrict_manager_case_update() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.reject_manager_case_audit_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_manager_case_child_scope() TO app;
GRANT EXECUTE ON FUNCTION app.restrict_manager_case_update() TO app;
GRANT EXECUTE ON FUNCTION app.reject_manager_case_audit_mutation() TO app;
