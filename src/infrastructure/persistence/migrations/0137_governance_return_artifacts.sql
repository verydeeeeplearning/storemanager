-- Store only seals and counts. Customer return payloads are re-read under RLS
-- and must match the seal; no ungoverned duplicate of personal/source data remains.
CREATE TABLE store_return_artifacts (
  tenant_id uuid NOT NULL,
  request_id uuid NOT NULL,
  artifact_id uuid NOT NULL,
  version integer NOT NULL CHECK(version>0),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  artifact_ref text NOT NULL,
  content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
  byte_count integer NOT NULL CHECK(byte_count>0),
  row_counts jsonb NOT NULL CHECK(jsonb_typeof(row_counts)='object'),
  generated_by text NOT NULL,
  generated_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,artifact_id),
  UNIQUE(tenant_id,request_id,version),
  UNIQUE(tenant_id,request_id,idempotency_key),
  UNIQUE(tenant_id,artifact_ref),
  FOREIGN KEY(tenant_id,request_id) REFERENCES store_offboarding_requests(tenant_id,request_id)
);
ALTER TABLE store_return_artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_return_artifacts FORCE ROW LEVEL SECURITY;
CREATE POLICY store_return_artifact_scope ON store_return_artifacts
  FOR ALL TO app,authenticated
  USING(tenant_id=app.current_tenant_id() AND EXISTS(
    SELECT 1 FROM store_offboarding_requests r
    WHERE r.tenant_id=store_return_artifacts.tenant_id
      AND r.request_id=store_return_artifacts.request_id
      AND app.f02_has_store_role(r.store_id,ARRAY['owner','hq_admin'])
  ))
  WITH CHECK(tenant_id=app.current_tenant_id() AND EXISTS(
    SELECT 1 FROM store_offboarding_requests r
    WHERE r.tenant_id=store_return_artifacts.tenant_id
      AND r.request_id=store_return_artifacts.request_id
      AND app.f02_has_store_role(r.store_id,ARRAY['owner','hq_admin'])
  ));
GRANT SELECT ON store_return_artifacts TO app,authenticated;
GRANT INSERT ON store_return_artifacts TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON store_return_artifacts FROM app,authenticated;
