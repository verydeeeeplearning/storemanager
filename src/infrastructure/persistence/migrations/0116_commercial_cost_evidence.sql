-- PLAN_66 BUD-03: separate estimate, provider invoice, customer charge, and
-- onboarding/support labor evidence.  Every source is immutable and versioned.
-- Amounts and allocation rules are supplied by FIN/operations; this migration
-- does not invent a price, tax, or labor rate.

CREATE TABLE commercial_cost_evidence (
  evidence_id       uuid PRIMARY KEY,
  tenant_id         uuid NOT NULL REFERENCES tenants(id),
  period            text NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
  evidence_ref      text NOT NULL CHECK (btrim(evidence_ref) <> ''),
  evidence_version  bigint NOT NULL CHECK (evidence_version > 0),
  evidence_kind     text NOT NULL CHECK (evidence_kind IN (
    'model_budget_estimate', 'provider_invoice', 'subscription_charge',
    'onboarding_labor', 'support_labor', 'contribution_margin'
  )),
  evidence_basis    text NOT NULL CHECK (evidence_basis IN (
    'estimate', 'measured', 'invoiced', 'charged', 'declared'
  )),
  source_ref        text NOT NULL CHECK (btrim(source_ref) <> ''),
  source_version    text NOT NULL CHECK (btrim(source_version) <> ''),
  contract_ref      text NULL CHECK (contract_ref IS NULL OR btrim(contract_ref) <> ''),
  amount_minor      bigint NULL CHECK (amount_minor IS NULL OR amount_minor >= 0),
  currency          text NULL CHECK (currency ~ '^[A-Z]{3}$'),
  quantity          numeric NULL CHECK (quantity IS NULL OR quantity >= 0),
  quantity_unit     text NULL CHECK (quantity_unit IS NULL OR btrim(quantity_unit) <> ''),
  captured_at       timestamptz NULL,
  evidence_hash     text NOT NULL CHECK (evidence_hash ~ '^[0-9a-f]{64}$'),
  created_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, evidence_ref, evidence_version),
  CHECK ((amount_minor IS NULL) = (currency IS NULL)),
  CHECK ((quantity IS NULL) = (quantity_unit IS NULL))
);

COMMENT ON TABLE commercial_cost_evidence IS
  'PLAN_66 BUD-03: immutable tenant-scoped cost evidence; estimates are not provider invoices.';
COMMENT ON COLUMN commercial_cost_evidence.source_ref IS
  'Opaque source identity only. Raw invoice, token, customer, or staff payload is not stored here.';
COMMENT ON COLUMN commercial_cost_evidence.contract_ref IS
  'NULL means shared tenant/platform evidence that requires an explicit allocation.';

CREATE INDEX commercial_cost_evidence_period_idx
  ON commercial_cost_evidence (tenant_id, period, evidence_kind, contract_ref);

ALTER TABLE commercial_cost_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE commercial_cost_evidence FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON commercial_cost_evidence
  FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
REVOKE ALL ON commercial_cost_evidence FROM PUBLIC;
GRANT SELECT ON commercial_cost_evidence TO app;

CREATE TABLE commercial_cost_allocations (
  allocation_id            uuid PRIMARY KEY,
  tenant_id                uuid NOT NULL REFERENCES tenants(id),
  period                   text NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
  allocation_ref           text NOT NULL CHECK (btrim(allocation_ref) <> ''),
  allocation_version       bigint NOT NULL CHECK (allocation_version > 0),
  source_evidence_ref      text NOT NULL,
  source_evidence_version  bigint NOT NULL CHECK (source_evidence_version > 0),
  target_contract_ref      text NOT NULL CHECK (btrim(target_contract_ref) <> ''),
  allocation_basis         text NOT NULL CHECK (allocation_basis IN (
    'explicit', 'store_count', 'model_usage', 'support_minutes'
  )),
  allocation_key_ref       text NOT NULL CHECK (btrim(allocation_key_ref) <> ''),
  allocated_amount_minor   bigint NULL CHECK (
    allocated_amount_minor IS NULL OR allocated_amount_minor >= 0
  ),
  currency                 text NULL CHECK (currency ~ '^[A-Z]{3}$'),
  allocated_at             timestamptz NULL,
  allocation_hash          text NOT NULL CHECK (allocation_hash ~ '^[0-9a-f]{64}$'),
  created_at               timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, allocation_ref, allocation_version),
  CHECK ((allocated_amount_minor IS NULL) = (currency IS NULL)),
  FOREIGN KEY (tenant_id, source_evidence_ref, source_evidence_version)
    REFERENCES commercial_cost_evidence (tenant_id, evidence_ref, evidence_version)
);

COMMENT ON TABLE commercial_cost_allocations IS
  'PLAN_66 BUD-03: immutable explicit allocation of shared evidence to a customer contract.';

CREATE INDEX commercial_cost_allocations_source_idx
  ON commercial_cost_allocations (
    tenant_id, period, source_evidence_ref, source_evidence_version
  );
CREATE INDEX commercial_cost_allocations_target_idx
  ON commercial_cost_allocations (tenant_id, period, target_contract_ref);

ALTER TABLE commercial_cost_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE commercial_cost_allocations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON commercial_cost_allocations
  FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
REVOKE ALL ON commercial_cost_allocations FROM PUBLIC;
GRANT SELECT ON commercial_cost_allocations TO app;

CREATE TABLE commercial_cost_reports (
  report_id                         uuid PRIMARY KEY,
  tenant_id                         uuid NOT NULL REFERENCES tenants(id),
  period                            text NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
  contract_ref                      text NOT NULL CHECK (btrim(contract_ref) <> ''),
  report_ref                        text NOT NULL CHECK (btrim(report_ref) <> ''),
  report_version                    bigint NOT NULL CHECK (report_version > 0),
  currency                          text NULL CHECK (currency ~ '^[A-Z]{3}$'),
  model_budget_estimate_minor       bigint NULL CHECK (
    model_budget_estimate_minor IS NULL OR model_budget_estimate_minor >= 0
  ),
  provider_invoice_minor            bigint NULL CHECK (
    provider_invoice_minor IS NULL OR provider_invoice_minor >= 0
  ),
  subscription_charge_minor         bigint NULL CHECK (
    subscription_charge_minor IS NULL OR subscription_charge_minor >= 0
  ),
  onboarding_labor_minor            bigint NULL CHECK (
    onboarding_labor_minor IS NULL OR onboarding_labor_minor >= 0
  ),
  support_labor_minor               bigint NULL CHECK (
    support_labor_minor IS NULL OR support_labor_minor >= 0
  ),
  contribution_margin_minor         bigint NULL,
  allocated_cost_minor              bigint NULL CHECK (
    allocated_cost_minor IS NULL OR allocated_cost_minor >= 0
  ),
  unallocated_provider_cost_minor   bigint NULL CHECK (
    unallocated_provider_cost_minor IS NULL OR unallocated_provider_cost_minor >= 0
  ),
  provider_variance_minor            bigint NULL,
  variance_status                   text NOT NULL CHECK (variance_status IN (
    'unavailable', 'matched', 'over_estimate', 'under_estimate'
  )),
  evidence_refs                     jsonb NOT NULL DEFAULT '[]'::jsonb,
  allocation_refs                   jsonb NOT NULL DEFAULT '[]'::jsonb,
  source_trace_complete             boolean NOT NULL,
  report_hash                       text NOT NULL CHECK (report_hash ~ '^[0-9a-f]{64}$'),
  created_at                        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, contract_ref, period, report_ref, report_version)
);

COMMENT ON TABLE commercial_cost_reports IS
  'PLAN_66 BUD-03: immutable contract-period cost table and provider variance evidence.';
COMMENT ON COLUMN commercial_cost_reports.subscription_charge_minor IS
  'Customer charge evidence (revenue), kept separate from actual delivery cost.';
COMMENT ON COLUMN commercial_cost_reports.unallocated_provider_cost_minor IS
  'Shared provider invoice remainder after all explicit allocations; NULL means unknown.';

CREATE INDEX commercial_cost_reports_lookup_idx
  ON commercial_cost_reports (tenant_id, contract_ref, period, report_version DESC);

ALTER TABLE commercial_cost_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE commercial_cost_reports FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON commercial_cost_reports
  FOR SELECT TO app
  USING (tenant_id = app.current_tenant_id());
REVOKE ALL ON commercial_cost_reports FROM PUBLIC;
GRANT SELECT ON commercial_cost_reports TO app;

-- Cost evidence, allocations, and reports are append-only. Corrections are a
-- new version and never rewrite the source used by an earlier report.
CREATE OR REPLACE FUNCTION app.reject_commercial_cost_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'commercial cost evidence is append-only' USING ERRCODE = '42501';
END
$$;

CREATE TRIGGER commercial_cost_evidence_append_only
  BEFORE UPDATE OR DELETE ON commercial_cost_evidence
  FOR EACH ROW EXECUTE FUNCTION app.reject_commercial_cost_mutation();
CREATE TRIGGER commercial_cost_allocations_append_only
  BEFORE UPDATE OR DELETE ON commercial_cost_allocations
  FOR EACH ROW EXECUTE FUNCTION app.reject_commercial_cost_mutation();
CREATE TRIGGER commercial_cost_reports_append_only
  BEFORE UPDATE OR DELETE ON commercial_cost_reports
  FOR EACH ROW EXECUTE FUNCTION app.reject_commercial_cost_mutation();

REVOKE ALL ON FUNCTION app.reject_commercial_cost_mutation() FROM PUBLIC;
