-- PLAN_40A/WP3: immediate tenant-wide stop for approved-but-undispatched effects.
--
-- The current revocation epoch remains single-sourced by the append-only
-- delegation_policy_revocations stream introduced in 0064.  This boolean is an
-- additional emergency deny only; false does not register or enable a connector.

ALTER TABLE tenant_policies
  ADD COLUMN effect_kill_switch boolean NOT NULL DEFAULT false;

COMMENT ON COLUMN tenant_policies.effect_kill_switch IS
  'Immediate deny for aggregate effects; false grants no tool or connector authority';
