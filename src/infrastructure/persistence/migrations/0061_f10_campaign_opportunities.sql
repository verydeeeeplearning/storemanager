-- PLAN_40 WP7-B / F10 P1-P3: deterministic opportunity projections,
-- immutable preview versions, and manually attested observations.
-- This schema contains only local projection, preview, and manual evidence state.

ALTER TABLE campaigns
  ADD CONSTRAINT campaigns_tenant_id_id_store_id_key
  UNIQUE (tenant_id, id, store_id);

CREATE TABLE campaign_opportunities (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  business_date date NOT NULL,
  candidate_window text NOT NULL DEFAULT '14:00-17:00 Asia/Seoul'
    CHECK (candidate_window = '14:00-17:00 Asia/Seoul'),
  outcome text NOT NULL CHECK (outcome IN (
    'recommend_campaign','observe_only','do_not_campaign','insufficient_data'
  )),
  reasons text[] NOT NULL,
  demand_gap_units integer NULL CHECK (demand_gap_units IS NULL OR demand_gap_units >= 0),
  confidence numeric NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  facts jsonb NOT NULL CHECK (jsonb_typeof(facts) = 'object'),
  excluded_counts_by_reason jsonb NOT NULL
    CHECK (jsonb_typeof(excluded_counts_by_reason) = 'object'),
  source_watermarks jsonb NOT NULL CHECK (jsonb_typeof(source_watermarks) = 'object'),
  source_freshness jsonb NOT NULL CHECK (jsonb_typeof(source_freshness) = 'object'),
  projection_hash text NOT NULL CHECK (projection_hash ~ '^[0-9a-f]{64}$'),
  causal_claim_allowed boolean NOT NULL DEFAULT false CHECK (NOT causal_claim_allowed),
  external_effect_count integer NOT NULL DEFAULT 0 CHECK (external_effect_count = 0),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id, store_id),
  UNIQUE (tenant_id, store_id, business_date, projection_hash),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (cardinality(reasons) > 0),
  CHECK (array_position(reasons, NULL) IS NULL)
);
CREATE INDEX campaign_opportunities_store_date_idx
  ON campaign_opportunities (tenant_id, store_id, business_date DESC, created_at DESC);

CREATE TABLE campaign_plan_versions (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  campaign_id uuid NOT NULL,
  opportunity_id uuid NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  audience_snapshot jsonb NOT NULL CHECK (jsonb_typeof(audience_snapshot) = 'object'),
  template_version text NOT NULL CHECK (
    char_length(template_version) BETWEEN 1 AND 300
    AND template_version !~ '[[:cntrl:]]'
  ),
  template_approved boolean NOT NULL,
  message_body text NOT NULL CHECK (
    char_length(message_body) BETWEEN 1 AND 4000
  ),
  offer_facts jsonb NOT NULL CHECK (jsonb_typeof(offer_facts) = 'object'),
  scheduled_at timestamptz NOT NULL,
  expected_cost_krw bigint NOT NULL CHECK (expected_cost_krw >= 0),
  preview_hash text NOT NULL CHECK (preview_hash ~ '^[0-9a-f]{64}$'),
  request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  status text NOT NULL CHECK (status IN ('preview','adopted','held')),
  delivery_evidence_level text NOT NULL DEFAULT 'LOCAL_INTEGRATED'
    CHECK (delivery_evidence_level = 'LOCAL_INTEGRATED'),
  effect_capability text NOT NULL DEFAULT 'PROPOSAL_ONLY'
    CHECK (effect_capability = 'PROPOSAL_ONLY'),
  external_effect_count integer NOT NULL DEFAULT 0 CHECK (external_effect_count = 0),
  idempotency_key text NOT NULL CHECK (
    char_length(idempotency_key) BETWEEN 8 AND 200
    AND idempotency_key !~ '[[:cntrl:]]'
  ),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id, store_id, campaign_id),
  UNIQUE (tenant_id, store_id, campaign_id, version),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, opportunity_id, store_id)
    REFERENCES campaign_opportunities(tenant_id, id, store_id),
  FOREIGN KEY (tenant_id, campaign_id, store_id)
    REFERENCES campaigns(tenant_id, id, store_id)
);
CREATE INDEX campaign_plan_versions_latest_idx
  ON campaign_plan_versions (tenant_id, store_id, campaign_id, version DESC);

CREATE TABLE manual_campaign_result_attestations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  campaign_id uuid NOT NULL,
  plan_version_id uuid NOT NULL,
  performed_at timestamptz NOT NULL,
  observation_start date NOT NULL,
  observation_end date NOT NULL,
  sends integer NOT NULL CHECK (sends >= 0),
  deliveries integer NOT NULL CHECK (deliveries >= 0 AND deliveries <= sends),
  opt_outs integer NOT NULL CHECK (opt_outs >= 0 AND opt_outs <= sends),
  complaints integer NOT NULL CHECK (complaints >= 0 AND complaints <= sends),
  redemptions integer NULL CHECK (redemptions IS NULL OR redemptions >= 0),
  observed_sales_krw bigint NOT NULL CHECK (observed_sales_krw >= 0),
  measurement_design text NOT NULL CHECK (measurement_design IN (
    'manual_observation','comparable_baseline','holdout'
  )),
  evidence_refs text[] NOT NULL,
  limitations text[] NOT NULL,
  source_mode text NOT NULL DEFAULT 'MANUAL_ATTESTATION'
    CHECK (source_mode = 'MANUAL_ATTESTATION'),
  provider_receipt boolean NOT NULL DEFAULT false CHECK (NOT provider_receipt),
  causal_claim_allowed boolean NOT NULL DEFAULT false CHECK (NOT causal_claim_allowed),
  result_hash text NOT NULL CHECK (result_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (
    char_length(idempotency_key) BETWEEN 8 AND 200
    AND idempotency_key !~ '[[:cntrl:]]'
  ),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id, store_id, campaign_id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, plan_version_id, store_id, campaign_id)
    REFERENCES campaign_plan_versions(tenant_id, id, store_id, campaign_id),
  CHECK (observation_end >= observation_start),
  CHECK (observation_end - observation_start <= 7),
  CHECK (cardinality(evidence_refs) > 0),
  CHECK (array_position(evidence_refs, NULL) IS NULL),
  CHECK (cardinality(limitations) > 0),
  CHECK (array_position(limitations, NULL) IS NULL)
);
CREATE INDEX manual_campaign_results_campaign_idx
  ON manual_campaign_result_attestations
    (tenant_id, store_id, campaign_id, observation_end DESC, created_at DESC);

CREATE TABLE campaign_observations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  campaign_id uuid NOT NULL,
  attestation_id uuid NOT NULL,
  plan_version_id uuid NOT NULL,
  observation_start date NOT NULL,
  observation_end date NOT NULL,
  sends integer NOT NULL CHECK (sends >= 0),
  deliveries integer NOT NULL CHECK (deliveries >= 0 AND deliveries <= sends),
  opt_outs integer NOT NULL CHECK (opt_outs >= 0 AND opt_outs <= sends),
  complaints integer NOT NULL CHECK (complaints >= 0 AND complaints <= sends),
  redemptions integer NULL CHECK (redemptions IS NULL OR redemptions >= 0),
  observed_sales_krw bigint NOT NULL CHECK (observed_sales_krw >= 0),
  measurement_design text NOT NULL CHECK (measurement_design IN (
    'manual_observation','comparable_baseline','holdout'
  )),
  evidence_refs text[] NOT NULL,
  limitations text[] NOT NULL,
  source_mode text NOT NULL DEFAULT 'MANUAL_ATTESTATION'
    CHECK (source_mode = 'MANUAL_ATTESTATION'),
  causal_claim_allowed boolean NOT NULL DEFAULT false CHECK (NOT causal_claim_allowed),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id, store_id, campaign_id),
  UNIQUE (tenant_id, attestation_id),
  FOREIGN KEY (tenant_id, attestation_id, store_id, campaign_id)
    REFERENCES manual_campaign_result_attestations(tenant_id, id, store_id, campaign_id),
  FOREIGN KEY (tenant_id, plan_version_id, store_id, campaign_id)
    REFERENCES campaign_plan_versions(tenant_id, id, store_id, campaign_id),
  CHECK (observation_end >= observation_start),
  CHECK (observation_end - observation_start <= 7),
  CHECK (cardinality(evidence_refs) > 0),
  CHECK (array_position(evidence_refs, NULL) IS NULL),
  CHECK (cardinality(limitations) > 0),
  CHECK (array_position(limitations, NULL) IS NULL)
);
CREATE INDEX campaign_observations_campaign_week_idx
  ON campaign_observations
    (tenant_id, store_id, campaign_id, observation_end DESC, created_at DESC);

CREATE OR REPLACE FUNCTION app.reject_f10_evidence_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'F10 opportunities, plans, attestations, and observations are append-only'
    USING ERRCODE='42501';
END
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'campaign_opportunities','campaign_plan_versions',
    'manual_campaign_result_attestations','campaign_observations'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
    EXECUTE format(
      'CREATE TRIGGER f10_append_only BEFORE UPDATE OR DELETE ON %I '
      'FOR EACH ROW EXECUTE FUNCTION app.reject_f10_evidence_mutation()', t
    );
  END LOOP;
END
$$;

GRANT SELECT,INSERT ON campaign_opportunities,campaign_plan_versions,
  manual_campaign_result_attestations,campaign_observations TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON campaign_opportunities,campaign_plan_versions,
  manual_campaign_result_attestations,campaign_observations FROM app;
REVOKE ALL ON FUNCTION app.reject_f10_evidence_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.reject_f10_evidence_mutation() TO app;
