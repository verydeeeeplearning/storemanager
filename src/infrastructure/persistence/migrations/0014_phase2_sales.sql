-- PLAN_10 POS raw/normalized 경계. 원문 payload는 object storage에 두고 raw_ref만 저장한다.

ALTER TABLE sales ADD COLUMN source_row_id text NULL;
ALTER TABLE sales ADD COLUMN business_date date NULL;
CREATE UNIQUE INDEX sales_source_row_unique
  ON sales (tenant_id, source, source_row_id)
  WHERE source_row_id IS NOT NULL;

CREATE TABLE sales_snapshots (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NULL,
  source text NOT NULL,
  period_start text NOT NULL,
  period_end text NOT NULL,
  total_sales_krw numeric NOT NULL,
  currency text NOT NULL DEFAULT 'KRW',
  captured_at timestamptz NULL,
  raw_ref text NULL,
  source_url text NOT NULL DEFAULT '',
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

ALTER TABLE sales_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_snapshots FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON sales_snapshots
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON sales_snapshots TO app;
