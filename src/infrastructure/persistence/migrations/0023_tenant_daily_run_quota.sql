-- PLAN_08: durable, tenant-local daily /tick run admission ledger.
-- `0` max_runs_per_day remains the existing unlimited/default policy value.

CREATE TABLE tenant_daily_run_usage (
  tenant_id uuid NOT NULL REFERENCES tenants,
  usage_date date NOT NULL,
  runs_started int NOT NULL DEFAULT 0 CHECK (runs_started >= 0),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, usage_date)
);

CREATE TABLE tenant_run_quota_charges (
  tenant_id uuid NOT NULL,
  run_id uuid NOT NULL,
  usage_date date NOT NULL,
  charged_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, run_id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id)
);

CREATE INDEX tenant_run_quota_charges_daily_idx
  ON tenant_run_quota_charges (tenant_id, usage_date);

DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['tenant_daily_run_usage', 'tenant_run_quota_charges']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($policy$
      CREATE POLICY tenant_isolation ON %I
        FOR ALL
        TO app
        USING      (tenant_id = app.current_tenant_id())
        WITH CHECK (tenant_id = app.current_tenant_id())
    $policy$, t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO app', t);
  END LOOP;
END
$$;
