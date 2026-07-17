-- PLAN_27 T11-F2: tenant-overridable HITL timeout frozen into each new run snapshot.
ALTER TABLE tenant_policies
  ADD COLUMN hitl_approval_timeout_ms bigint NOT NULL DEFAULT 259200000
  CHECK (hitl_approval_timeout_ms BETWEEN 60000 AND 31536000000);

COMMENT ON COLUMN tenant_policies.hitl_approval_timeout_ms IS
  'Human approval deadline copied into PolicySnapshot.approval_thresholds at run creation';
