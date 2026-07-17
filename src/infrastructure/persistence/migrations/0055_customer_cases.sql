-- PLAN_42 / PLAN_40 F08: bounded customer inquiry and review recovery cases.
-- Raw payloads stay in the restricted quarantine store; this schema persists
-- only opaque refs and redacted projections used by the product/runtime.

CREATE TABLE customer_cases (
  case_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  case_type text NOT NULL CHECK (case_type IN ('inquiry','review_issue')),
  customer_subject_ref text NULL CHECK (
    customer_subject_ref IS NULL OR btrim(customer_subject_ref) <> ''
  ),
  order_or_reservation_refs text[] NOT NULL DEFAULT '{}',
  source_refs text[] NOT NULL,
  channel_refs text[] NOT NULL,
  severity text NOT NULL CHECK (severity IN ('normal','info','attention','urgent','critical')),
  sensitivity text NOT NULL CHECK (sensitivity IN ('normal','sensitive','high')),
  sla_due_at timestamptz NOT NULL,
  state text NOT NULL CHECK (state IN (
    'received','triaged','facts_requested','draft_ready','awaiting_response_approval',
    'published_manually_attested','publish_provider_accepted',
    'publish_provider_delivered','waiting_customer','resolved','reopened',
    'needs_scoped_specialist_or_owner'
  )),
  owner_kind text NOT NULL CHECK (owner_kind IN (
    'agent','staff','store_manager','hq_admin','owner','scoped_specialist','external'
  )),
  owner_ref text NOT NULL CHECK (btrim(owner_ref) <> ''),
  reopen_signal_refs text[] NOT NULL DEFAULT '{}',
  connector_ref text NULL CHECK (connector_ref IS NULL OR btrim(connector_ref) <> ''),
  feature_id text NOT NULL DEFAULT 'F08' CHECK (feature_id = 'F08'),
  capability_id text NOT NULL DEFAULT 'gro01' CHECK (capability_id = 'gro01'),
  version integer NOT NULL CHECK (version > 0),
  opened_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL CHECK (updated_at >= opened_at),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, store_id, case_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (sla_due_at > opened_at),
  CHECK (cardinality(source_refs) > 0),
  CHECK (cardinality(channel_refs) > 0),
  CHECK (array_position(order_or_reservation_refs, NULL) IS NULL),
  CHECK (array_position(source_refs, NULL) IS NULL),
  CHECK (array_position(channel_refs, NULL) IS NULL),
  CHECK (array_position(reopen_signal_refs, NULL) IS NULL)
);
CREATE INDEX customer_cases_store_state_sla_idx
  ON customer_cases (tenant_id, store_id, state, sla_due_at, case_id);

CREATE TABLE customer_case_interactions (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  interaction_ref text NOT NULL CHECK (btrim(interaction_ref) <> ''),
  direction text NOT NULL CHECK (direction IN ('inbound','outbound')),
  channel text NOT NULL CHECK (btrim(channel) <> ''),
  occurred_at timestamptz NOT NULL,
  redacted_body_ref text NOT NULL CHECK (btrim(redacted_body_ref) <> ''),
  source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
  external_message_id text NULL CHECK (
    external_message_id IS NULL OR btrim(external_message_id) <> ''
  ),
  manual_attestation_ref text NULL CHECK (
    manual_attestation_ref IS NULL OR btrim(manual_attestation_ref) <> ''
  ),
  PRIMARY KEY (tenant_id, interaction_ref),
  UNIQUE (tenant_id, store_id, case_id, interaction_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES customer_cases(tenant_id, store_id, case_id)
);
CREATE UNIQUE INDEX customer_case_external_message_exact_unique
  ON customer_case_interactions (tenant_id, channel, external_message_id)
  WHERE external_message_id IS NOT NULL;
CREATE INDEX customer_case_interactions_timeline_idx
  ON customer_case_interactions (tenant_id, store_id, case_id, occurred_at, interaction_ref);

CREATE TABLE customer_case_drafts (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  draft_ref text NOT NULL CHECK (btrim(draft_ref) <> ''),
  version integer NOT NULL CHECK (version > 0),
  channel text NOT NULL CHECK (btrim(channel) <> ''),
  brand_voice_version text NOT NULL CHECK (btrim(brand_voice_version) <> ''),
  body_ref text NOT NULL CHECK (btrim(body_ref) <> ''),
  factual_claim_refs text[] NOT NULL DEFAULT '{}',
  policy_warnings text[] NOT NULL DEFAULT '{}',
  model_or_rule_version text NOT NULL CHECK (btrim(model_or_rule_version) <> ''),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL,
  preview_hash text NOT NULL CHECK (preview_hash ~ '^[0-9a-f]{64}$'),
  PRIMARY KEY (tenant_id, case_id, version),
  UNIQUE (tenant_id, draft_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES customer_cases(tenant_id, store_id, case_id),
  CHECK (array_position(factual_claim_refs, NULL) IS NULL),
  CHECK (array_position(policy_warnings, NULL) IS NULL)
);

CREATE TABLE customer_case_manual_attestations (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  channel text NOT NULL CHECK (btrim(channel) <> ''),
  published_by text NOT NULL CHECK (btrim(published_by) <> ''),
  published_at timestamptz NOT NULL,
  external_reference text NOT NULL CHECK (btrim(external_reference) <> ''),
  draft_version integer NOT NULL CHECK (draft_version > 0),
  action text NOT NULL CHECK (action IN ('publish','response')),
  manual boolean NOT NULL DEFAULT true CHECK (manual),
  PRIMARY KEY (tenant_id, case_id, external_reference),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES customer_cases(tenant_id, store_id, case_id),
  FOREIGN KEY (tenant_id, case_id, draft_version)
    REFERENCES customer_case_drafts(tenant_id, case_id, version)
);

CREATE TABLE customer_case_provider_receipts (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  receipt_ref text NOT NULL CHECK (btrim(receipt_ref) <> ''),
  provider text NOT NULL CHECK (btrim(provider) <> ''),
  state text NOT NULL CHECK (state IN ('accepted','delivered')),
  occurred_at timestamptz NOT NULL,
  draft_version integer NOT NULL CHECK (draft_version > 0),
  PRIMARY KEY (tenant_id, receipt_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES customer_cases(tenant_id, store_id, case_id),
  FOREIGN KEY (tenant_id, case_id, draft_version)
    REFERENCES customer_case_drafts(tenant_id, case_id, version)
);

CREATE TABLE customer_case_resolutions (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  code text NOT NULL CHECK (code IN (
    'answered','corrected','replaced_manually','refunded_manually','no_response','invalid'
  )),
  human_attestation_ref text NOT NULL CHECK (btrim(human_attestation_ref) <> ''),
  resolved_by text NOT NULL CHECK (btrim(resolved_by) <> ''),
  resolved_at timestamptz NOT NULL,
  follow_up_at timestamptz NULL CHECK (
    follow_up_at IS NULL OR follow_up_at >= resolved_at
  ),
  PRIMARY KEY (tenant_id, case_id, human_attestation_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES customer_cases(tenant_id, store_id, case_id)
);

-- This table contains only an opaque pointer to the restricted raw-object store.
-- The app role can write the pointer but cannot read it back, so model/product
-- projections cannot accidentally join raw intake into a prompt or response.
CREATE TABLE customer_case_quarantine_refs (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  interaction_ref text NOT NULL,
  quarantine_ref text NOT NULL CHECK (
    char_length(quarantine_ref) BETWEEN 12 AND 491
    AND quarantine_ref ~ '^quarantine:[A-Za-z0-9._:/-]+$'
  ),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, case_id, interaction_ref),
  FOREIGN KEY (tenant_id, store_id, case_id, interaction_ref)
    REFERENCES customer_case_interactions(tenant_id, store_id, case_id, interaction_ref)
);

CREATE OR REPLACE FUNCTION app.restrict_customer_case_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.case_id IS DISTINCT FROM OLD.case_id
     OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.store_id IS DISTINCT FROM OLD.store_id
     OR NEW.case_type IS DISTINCT FROM OLD.case_type
     OR NEW.connector_ref IS DISTINCT FROM OLD.connector_ref
     OR NEW.feature_id IS DISTINCT FROM OLD.feature_id
     OR NEW.capability_id IS DISTINCT FROM OLD.capability_id
     OR NEW.opened_at IS DISTINCT FROM OLD.opened_at
  THEN
    RAISE EXCEPTION 'customer case identity and authority are immutable'
      USING ERRCODE='42501';
  END IF;
  IF NEW.version <> OLD.version + 1 THEN
    RAISE EXCEPTION 'customer case update requires version CAS' USING ERRCODE='40001';
  END IF;
  IF NEW.updated_at < OLD.updated_at
     OR NOT OLD.order_or_reservation_refs <@ NEW.order_or_reservation_refs
     OR NOT OLD.source_refs <@ NEW.source_refs
     OR NOT OLD.channel_refs <@ NEW.channel_refs
     OR NOT OLD.reopen_signal_refs <@ NEW.reopen_signal_refs
  THEN
    RAISE EXCEPTION 'customer case evidence links are append-only' USING ERRCODE='42501';
  END IF;
  IF NOT (CASE OLD.state
    WHEN 'received' THEN NEW.state IN ('triaged','needs_scoped_specialist_or_owner')
    WHEN 'triaged' THEN NEW.state IN (
      'facts_requested','draft_ready','resolved','needs_scoped_specialist_or_owner'
    )
    WHEN 'facts_requested' THEN NEW.state IN (
      'triaged','draft_ready','needs_scoped_specialist_or_owner'
    )
    WHEN 'draft_ready' THEN NEW.state IN (
      'awaiting_response_approval','published_manually_attested',
      'needs_scoped_specialist_or_owner'
    )
    WHEN 'awaiting_response_approval' THEN NEW.state IN (
      'published_manually_attested','publish_provider_accepted',
      'needs_scoped_specialist_or_owner'
    )
    WHEN 'published_manually_attested' THEN NEW.state IN (
      'waiting_customer','resolved','reopened'
    )
    WHEN 'publish_provider_accepted' THEN NEW.state IN (
      'publish_provider_delivered','needs_scoped_specialist_or_owner'
    )
    WHEN 'publish_provider_delivered' THEN NEW.state IN (
      'waiting_customer','resolved','reopened'
    )
    WHEN 'waiting_customer' THEN NEW.state IN ('resolved','reopened')
    WHEN 'resolved' THEN NEW.state = 'reopened'
    WHEN 'reopened' THEN NEW.state IN (
      'triaged','facts_requested','draft_ready','needs_scoped_specialist_or_owner'
    )
    WHEN 'needs_scoped_specialist_or_owner' THEN NEW.state = 'triaged'
    ELSE false
  END) THEN
    RAISE EXCEPTION 'invalid customer case lifecycle transition' USING ERRCODE='23514';
  END IF;
  IF NEW.state IN (
    'draft_ready','awaiting_response_approval','published_manually_attested',
    'publish_provider_accepted','publish_provider_delivered'
  ) AND NOT EXISTS (
    SELECT 1 FROM customer_case_drafts d
    WHERE d.tenant_id=NEW.tenant_id AND d.case_id=NEW.case_id
  ) THEN
    RAISE EXCEPTION 'customer response state requires stored draft evidence'
      USING ERRCODE='23514';
  END IF;
  IF NEW.state = 'published_manually_attested' AND NOT EXISTS (
    SELECT 1 FROM customer_case_manual_attestations a
    WHERE a.tenant_id=NEW.tenant_id AND a.case_id=NEW.case_id
  ) THEN
    RAISE EXCEPTION 'manual publish state requires attestation evidence'
      USING ERRCODE='23514';
  END IF;
  IF NEW.state = 'publish_provider_accepted' AND NOT EXISTS (
    SELECT 1 FROM customer_case_provider_receipts r
    WHERE r.tenant_id=NEW.tenant_id AND r.case_id=NEW.case_id AND r.state='accepted'
  ) THEN
    RAISE EXCEPTION 'provider accepted state requires receipt evidence'
      USING ERRCODE='23514';
  END IF;
  IF NEW.state = 'publish_provider_delivered' AND NOT EXISTS (
    SELECT 1 FROM customer_case_provider_receipts r
    WHERE r.tenant_id=NEW.tenant_id AND r.case_id=NEW.case_id AND r.state='delivered'
  ) THEN
    RAISE EXCEPTION 'provider delivered state requires receipt evidence'
      USING ERRCODE='23514';
  END IF;
  IF NEW.state = 'resolved' AND NOT EXISTS (
    SELECT 1 FROM customer_case_resolutions r
    WHERE r.tenant_id=NEW.tenant_id AND r.case_id=NEW.case_id
  ) THEN
    RAISE EXCEPTION 'resolved customer case requires resolution evidence'
      USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER restrict_customer_case_update
  BEFORE UPDATE ON customer_cases
  FOR EACH ROW EXECUTE FUNCTION app.restrict_customer_case_update();

CREATE OR REPLACE FUNCTION app.reject_customer_case_evidence_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'customer case evidence is append-only' USING ERRCODE='42501';
END
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'customer_case_interactions','customer_case_drafts',
    'customer_case_manual_attestations','customer_case_provider_receipts',
    'customer_case_resolutions','customer_case_quarantine_refs'
  ] LOOP
    EXECUTE format(
      'CREATE TRIGGER customer_case_evidence_append_only '
      'BEFORE UPDATE OR DELETE ON %I FOR EACH ROW '
      'EXECUTE FUNCTION app.reject_customer_case_evidence_mutation()', t
    );
  END LOOP;
END
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'customer_cases','customer_case_interactions','customer_case_drafts',
    'customer_case_manual_attestations','customer_case_provider_receipts',
    'customer_case_resolutions','customer_case_quarantine_refs'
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

GRANT SELECT,INSERT,UPDATE ON customer_cases TO app;
GRANT SELECT,INSERT ON customer_case_interactions,customer_case_drafts,
  customer_case_manual_attestations,customer_case_provider_receipts,
  customer_case_resolutions TO app;
GRANT INSERT ON customer_case_quarantine_refs TO app;
REVOKE SELECT ON customer_case_quarantine_refs FROM app;
REVOKE DELETE,TRUNCATE ON customer_cases,customer_case_interactions,
  customer_case_drafts,customer_case_manual_attestations,
  customer_case_provider_receipts,customer_case_resolutions,
  customer_case_quarantine_refs FROM app;
REVOKE UPDATE ON customer_case_interactions,customer_case_drafts,
  customer_case_manual_attestations,customer_case_provider_receipts,
  customer_case_resolutions,customer_case_quarantine_refs FROM app;
REVOKE ALL ON FUNCTION app.restrict_customer_case_update() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.reject_customer_case_evidence_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.restrict_customer_case_update() TO app;
GRANT EXECUTE ON FUNCTION app.reject_customer_case_evidence_mutation() TO app;
