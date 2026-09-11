-- Reserve a lease, then separately admit the external effect. A later hold
-- cannot retroactively cancel an admitted HTTP call or erase its receipt.
CREATE TABLE okf_purge_admissions (
  admission_id uuid PRIMARY KEY,
  track_id uuid NOT NULL,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid,
  doc_id text NOT NULL,
  workspace text NOT NULL,
  worker_id text NOT NULL,
  admitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  lease_expires_at timestamptz NOT NULL,
  source_kind text NOT NULL CHECK(source_kind IN ('document_purge_request','governance_manifest')),
  governance_request_id uuid REFERENCES governance_purge_requests,
  manifest_digest text,
  CHECK ((source_kind='governance_manifest') = (governance_request_id IS NOT NULL))
);
CREATE INDEX okf_purge_admissions_scope ON okf_purge_admissions(tenant_id,store_id,admitted_at);
CREATE TABLE okf_purge_admission_receipts (
  admission_id uuid PRIMARY KEY REFERENCES okf_purge_admissions,
  tenant_id uuid NOT NULL REFERENCES tenants,
  completed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE okf_ingest_jobs
  ADD COLUMN purge_admission_id uuid REFERENCES okf_purge_admissions,
  ADD COLUMN governance_purge_request_id uuid REFERENCES governance_purge_requests;
ALTER TABLE okf_purge_admissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE okf_purge_admissions FORCE ROW LEVEL SECURITY;
ALTER TABLE okf_purge_admission_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE okf_purge_admission_receipts FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON okf_purge_admissions FOR SELECT TO app
  USING(tenant_id=app.current_tenant_id());
CREATE POLICY tenant_isolation ON okf_purge_admission_receipts FOR SELECT TO app
  USING(tenant_id=app.current_tenant_id());
GRANT SELECT ON okf_purge_admissions,okf_purge_admission_receipts TO app;
CREATE TRIGGER okf_purge_admissions_append_only BEFORE UPDATE OR DELETE ON okf_purge_admissions
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();
CREATE TRIGGER okf_purge_admission_receipts_append_only
  BEFORE UPDATE OR DELETE ON okf_purge_admission_receipts
  FOR EACH ROW EXECUTE FUNCTION app.reject_governance_mutation();
