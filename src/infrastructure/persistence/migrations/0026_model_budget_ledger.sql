-- PLAN_39 M0.3 — durable per-run model budget reservation and measured settlement.
-- The parent graph_runs row is the run-local mutex; provider I/O never occurs in this transaction.

CREATE TABLE model_budget_reservations (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  run_id uuid NOT NULL,
  request_id text NOT NULL,
  policy_snapshot_hash text NOT NULL,
  budget_policy_version text NOT NULL,
  model_name text NOT NULL,
  estimator_version text NOT NULL CHECK (NULLIF(BTRIM(estimator_version), '') IS NOT NULL),
  cap_input_tokens bigint NOT NULL CHECK (cap_input_tokens >= 0),
  cap_output_tokens bigint NOT NULL CHECK (cap_output_tokens >= 0),
  cap_cost_krw bigint NOT NULL CHECK (cap_cost_krw >= 0),
  reserved_input_tokens bigint NOT NULL CHECK (reserved_input_tokens >= 0),
  reserved_output_tokens bigint NOT NULL CHECK (reserved_output_tokens >= 0),
  reserved_cost_krw bigint NOT NULL CHECK (reserved_cost_krw >= 0),
  actual_input_tokens bigint CHECK (actual_input_tokens >= 0),
  actual_output_tokens bigint CHECK (actual_output_tokens >= 0),
  actual_cost_krw bigint CHECK (actual_cost_krw >= 0),
  actual_model_name text,
  actual_latency_ms bigint CHECK (actual_latency_ms >= 0),
  status text NOT NULL CHECK (status IN ('reserved', 'settled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  settled_at timestamptz,
  PRIMARY KEY (tenant_id, run_id, request_id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id),
  CHECK (
    (status = 'reserved' AND actual_input_tokens IS NULL AND actual_output_tokens IS NULL
      AND actual_cost_krw IS NULL AND actual_model_name IS NULL AND actual_latency_ms IS NULL
      AND settled_at IS NULL)
    OR
    (status = 'settled' AND actual_input_tokens IS NOT NULL AND actual_output_tokens IS NOT NULL
      AND actual_cost_krw IS NOT NULL AND NULLIF(actual_model_name, '') IS NOT NULL
      AND actual_latency_ms IS NOT NULL AND settled_at IS NOT NULL)
  )
);

ALTER TABLE model_budget_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_budget_reservations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON model_budget_reservations
  FOR ALL
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

CREATE FUNCTION enforce_model_budget_first_settlement() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'reserved' OR NEW.status <> 'settled' THEN
    RAISE EXCEPTION 'model budget settlement is immutable';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER model_budget_first_settlement
  BEFORE UPDATE ON model_budget_reservations
  FOR EACH ROW EXECUTE FUNCTION enforce_model_budget_first_settlement();

GRANT SELECT ON model_budget_reservations TO app;
GRANT INSERT (
  tenant_id, run_id, request_id, policy_snapshot_hash, budget_policy_version, model_name,
  estimator_version,
  cap_input_tokens, cap_output_tokens, cap_cost_krw,
  reserved_input_tokens, reserved_output_tokens, reserved_cost_krw, status
) ON model_budget_reservations TO app;
GRANT UPDATE (
  status, actual_input_tokens, actual_output_tokens, actual_cost_krw,
  actual_model_name, actual_latency_ms, settled_at
) ON model_budget_reservations TO app;
