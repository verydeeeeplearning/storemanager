-- PLAN_39 M0.3: audit_log-backed tool quota admission lookup indexes.
-- Quota reservation rows are immutable audit events; no second quota SSOT is introduced.

CREATE INDEX IF NOT EXISTS audit_log_tenant_action_ts_idx
  ON audit_log (tenant_id, action, ts);

CREATE INDEX IF NOT EXISTS audit_log_tool_quota_run_idx
  ON audit_log (tenant_id, ((diff_ref::jsonb) ->> 'run_id'))
  WHERE action = 'tool_policy.quota_reserve';

CREATE INDEX IF NOT EXISTS audit_log_tenant_target_idx
  ON audit_log (tenant_id, target);
