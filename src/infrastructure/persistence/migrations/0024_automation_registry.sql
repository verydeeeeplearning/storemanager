-- PLAN_07 WS-7 / PLAN_33 P3: local durable automation registry.
-- This is intentionally a registry + review-inbox boundary only.  It does not
-- host cron jobs, consume an external event bus, or dispatch any side effect.

CREATE TABLE automation_registry (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NULL,
  capability text NOT NULL,
  trigger_kind text NOT NULL CHECK (trigger_kind IN ('schedule','event')),
  cron_expr text NULL,
  event_name text NULL,
  max_action_risk_tier text NOT NULL CHECK (max_action_risk_tier IN ('R0','R1','R2','R3','R4')),
  identity_snapshot jsonb NOT NULL CHECK (jsonb_typeof(identity_snapshot) = 'object'),
  policy_snapshot jsonb NOT NULL CHECK (jsonb_typeof(policy_snapshot) = 'object'),
  enabled boolean NOT NULL DEFAULT true,
  created_by text NOT NULL,
  updated_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  CHECK (
    (trigger_kind = 'schedule' AND cron_expr IS NOT NULL AND event_name IS NULL)
    OR (trigger_kind = 'event' AND event_name IS NOT NULL AND cron_expr IS NULL)
  )
);
ALTER TABLE automation_registry
  ADD CONSTRAINT automation_registry_tenant_id_id_key UNIQUE (tenant_id, id);

CREATE INDEX automation_registry_tenant_scope_idx
  ON automation_registry (tenant_id, store_id, enabled, created_at DESC);
CREATE INDEX automation_registry_event_lookup_idx
  ON automation_registry (tenant_id, event_name, id)
  WHERE trigger_kind = 'event' AND enabled;

ALTER TABLE automation_inbox
  ADD COLUMN trigger_event_id text NULL,
  ADD COLUMN triage_route text NOT NULL DEFAULT 'human_review'
    CHECK (triage_route IN ('await_approval','human_review'));
CREATE UNIQUE INDEX automation_inbox_event_idempotency_unique
  ON automation_inbox (tenant_id, automation_id, trigger_event_id)
  WHERE trigger_event_id IS NOT NULL;

ALTER TABLE automation_registry ENABLE ROW LEVEL SECURITY;
ALTER TABLE automation_registry FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON automation_registry
  FOR ALL
  TO app
  USING      (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
GRANT SELECT, INSERT, UPDATE, DELETE ON automation_registry TO app;
