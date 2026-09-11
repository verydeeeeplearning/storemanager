-- PLAN_66 BUD-02 — durable UNKNOWN records for provider-result loss or
-- settlement failure.  The queue points at the original KST reservation
-- month so recovery never re-buckets a late result into the current month.

ALTER TABLE tenant_monthly_model_budget_reservations
  ADD COLUMN purpose text NOT NULL DEFAULT 'unknown'
    CHECK (length(btrim(purpose)) BETWEEN 1 AND 100);

-- 0111 used a column-level INSERT grant.  The new purpose field must be
-- explicitly added to that grant for the app role to reserve after cutover.
GRANT INSERT (purpose) ON tenant_monthly_model_budget_reservations TO app;

-- Runless source rows already have the exact purpose in their append-only
-- spend event.  Run reservations predate this column and intentionally keep a
-- neutral purpose because their source row is the settlement authority.
UPDATE tenant_monthly_model_budget_reservations AS m
SET purpose = e.purpose
FROM model_spend_events AS e
WHERE m.source = 'runless'
  AND m.tenant_id = e.tenant_id
  AND m.request_id = e.request_id
  AND m.month_start = date_trunc('month', timezone('Asia/Seoul', e.occurred_at))::date;

CREATE TABLE model_budget_reconciliation_queue (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  month_start date NOT NULL,
  source text NOT NULL CHECK (source IN ('run', 'runless')),
  reservation_key text NOT NULL CHECK (length(btrim(reservation_key)) BETWEEN 1 AND 500),
  request_id text NOT NULL CHECK (length(btrim(request_id)) BETWEEN 1 AND 200),
  reason_code text NOT NULL CHECK (length(btrim(reason_code)) BETWEEN 1 AND 200),
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL DEFAULT 'unknown' CHECK (status IN ('unknown', 'reconciled')),
  attempt_count int NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
  next_attempt_at timestamptz NOT NULL DEFAULT now(),
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  reconciled_at timestamptz,
  PRIMARY KEY (tenant_id, month_start, source, reservation_key),
  FOREIGN KEY (tenant_id, month_start, source, reservation_key)
    REFERENCES tenant_monthly_model_budget_reservations(
      tenant_id, month_start, source, reservation_key
    ),
  CHECK (
    (status = 'unknown' AND reconciled_at IS NULL)
    OR (status = 'reconciled' AND reconciled_at IS NOT NULL)
  )
);

CREATE INDEX model_budget_reconciliation_pending_idx
  ON model_budget_reconciliation_queue (tenant_id, status, next_attempt_at);

ALTER TABLE model_budget_reconciliation_queue ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_budget_reconciliation_queue FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON model_budget_reconciliation_queue
  FOR ALL
  TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT ON model_budget_reconciliation_queue TO app;
GRANT INSERT (
  tenant_id, month_start, source, reservation_key, request_id, reason_code, payload,
  status, attempt_count, next_attempt_at, last_error, created_at, updated_at, reconciled_at
) ON model_budget_reconciliation_queue TO app;
GRANT UPDATE (
  reason_code, payload, status, attempt_count, next_attempt_at, last_error,
  updated_at, reconciled_at
) ON model_budget_reconciliation_queue TO app;
