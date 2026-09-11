-- PLAN_66 BUD-01 — one tenant-wide, KST-month reservation boundary for
-- run and runless model calls.  Source ledgers remain authoritative for their
-- own measured usage; this table is the shared admission ledger.

CREATE TABLE tenant_monthly_model_budget_reservations (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  month_start date NOT NULL CHECK (month_start = date_trunc('month', month_start)::date),
  source text NOT NULL CHECK (source IN ('run', 'runless')),
  reservation_key text NOT NULL CHECK (length(btrim(reservation_key)) BETWEEN 1 AND 500),
  request_id text NOT NULL CHECK (length(btrim(request_id)) BETWEEN 1 AND 200),
  run_id uuid,
  store_id uuid,
  policy_snapshot_hash text NOT NULL CHECK (length(btrim(policy_snapshot_hash)) BETWEEN 1 AND 300),
  budget_policy_version text NOT NULL CHECK (length(btrim(budget_policy_version)) BETWEEN 1 AND 200),
  model_name text NOT NULL CHECK (length(btrim(model_name)) BETWEEN 1 AND 200),
  reserved_input_tokens bigint NOT NULL CHECK (reserved_input_tokens >= 0),
  reserved_output_tokens bigint NOT NULL CHECK (reserved_output_tokens >= 0),
  reserved_cost_krw bigint NOT NULL CHECK (reserved_cost_krw >= 0),
  actual_input_tokens bigint CHECK (actual_input_tokens >= 0),
  actual_output_tokens bigint CHECK (actual_output_tokens >= 0),
  actual_cost_krw bigint CHECK (actual_cost_krw >= 0),
  status text NOT NULL CHECK (status IN ('reserved', 'settled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  settled_at timestamptz,
  PRIMARY KEY (tenant_id, month_start, source, reservation_key),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (
    (status = 'reserved' AND actual_input_tokens IS NULL AND actual_output_tokens IS NULL
      AND actual_cost_krw IS NULL AND settled_at IS NULL)
    OR
    (status = 'settled' AND actual_input_tokens IS NOT NULL AND actual_output_tokens IS NOT NULL
      AND actual_cost_krw IS NOT NULL AND settled_at IS NOT NULL)
  ),
  CHECK ((source = 'run' AND run_id IS NOT NULL) OR (source = 'runless' AND run_id IS NULL))
);

CREATE INDEX tenant_monthly_model_budget_period_idx
  ON tenant_monthly_model_budget_reservations (tenant_id, month_start DESC, status);

ALTER TABLE tenant_monthly_model_budget_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenant_monthly_model_budget_reservations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON tenant_monthly_model_budget_reservations
  FOR ALL
  TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

-- The source reservation is append-only apart from the one reserved→settled
-- transition.  A provider timeout therefore cannot be turned into a silent
-- refund by an app-role caller.
CREATE FUNCTION enforce_tenant_monthly_model_budget_settlement() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'reserved' OR NEW.status <> 'settled' THEN
    RAISE EXCEPTION 'tenant monthly model budget settlement is immutable';
  END IF;
  IF ROW(NEW.tenant_id, NEW.month_start, NEW.source, NEW.reservation_key,
         NEW.request_id, NEW.run_id, NEW.store_id, NEW.policy_snapshot_hash,
         NEW.budget_policy_version, NEW.model_name, NEW.reserved_input_tokens,
         NEW.reserved_output_tokens, NEW.reserved_cost_krw, NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.tenant_id, OLD.month_start, OLD.source, OLD.reservation_key,
         OLD.request_id, OLD.run_id, OLD.store_id, OLD.policy_snapshot_hash,
         OLD.budget_policy_version, OLD.model_name, OLD.reserved_input_tokens,
         OLD.reserved_output_tokens, OLD.reserved_cost_krw, OLD.created_at)
  THEN
    RAISE EXCEPTION 'tenant monthly model budget reservation is immutable';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER tenant_monthly_model_budget_first_settlement
  BEFORE UPDATE ON tenant_monthly_model_budget_reservations
  FOR EACH ROW EXECUTE FUNCTION enforce_tenant_monthly_model_budget_settlement();

GRANT SELECT ON tenant_monthly_model_budget_reservations TO app;
GRANT INSERT (
  tenant_id, month_start, source, reservation_key, request_id, run_id, store_id,
  policy_snapshot_hash, budget_policy_version, model_name,
  reserved_input_tokens, reserved_output_tokens, reserved_cost_krw, status
) ON tenant_monthly_model_budget_reservations TO app;
GRANT UPDATE (
  status, actual_input_tokens, actual_output_tokens, actual_cost_krw, settled_at
) ON tenant_monthly_model_budget_reservations TO app;

-- Preserve current accounting when the shared admission ledger is introduced
-- into an existing database.  Reservation month is the KST month in which the
-- source row was created; a run that settles after midnight remains charged to
-- the month that admitted it.
INSERT INTO tenant_monthly_model_budget_reservations (
  tenant_id, month_start, source, reservation_key, request_id, run_id, store_id,
  policy_snapshot_hash, budget_policy_version, model_name,
  reserved_input_tokens, reserved_output_tokens, reserved_cost_krw,
  actual_input_tokens, actual_output_tokens, actual_cost_krw, status, settled_at
)
SELECT b.tenant_id,
       date_trunc('month', timezone('Asia/Seoul', b.created_at))::date,
       'run',
       b.run_id::text || ':' || b.request_id,
       b.request_id,
       b.run_id,
       g.store_id,
       b.policy_snapshot_hash,
       b.budget_policy_version,
       b.model_name,
       b.reserved_input_tokens,
       b.reserved_output_tokens,
       b.reserved_cost_krw,
       b.actual_input_tokens,
       b.actual_output_tokens,
       b.actual_cost_krw,
       b.status,
       b.settled_at
FROM model_budget_reservations AS b
JOIN graph_runs AS g ON g.tenant_id = b.tenant_id AND g.run_id = b.run_id
ON CONFLICT (tenant_id, month_start, source, reservation_key) DO NOTHING;

INSERT INTO tenant_monthly_model_budget_reservations (
  tenant_id, month_start, source, reservation_key, request_id, run_id, store_id,
  policy_snapshot_hash, budget_policy_version, model_name,
  reserved_input_tokens, reserved_output_tokens, reserved_cost_krw,
  actual_input_tokens, actual_output_tokens, actual_cost_krw, status, settled_at
)
SELECT e.tenant_id,
       date_trunc('month', timezone('Asia/Seoul', e.occurred_at))::date,
       'runless',
       e.request_id,
       e.request_id,
       NULL,
       NULL,
       'legacy-model-spend-event',
       'legacy-model-spend-event',
       e.model_name,
       e.input_tokens,
       e.output_tokens,
       e.cost_krw,
       e.input_tokens,
       e.output_tokens,
       e.cost_krw,
       'settled',
       e.occurred_at
FROM model_spend_events AS e
ON CONFLICT (tenant_id, month_start, source, reservation_key) DO NOTHING;
