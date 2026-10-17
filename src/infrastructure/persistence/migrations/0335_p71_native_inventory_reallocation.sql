-- A pending move has its own standing grant and remains bound to the original need.
ALTER TABLE inventory_pending_reallocations
  ADD COLUMN created_by_run_id uuid,
  ADD COLUMN authority_basis text NOT NULL DEFAULT 'human_command',
  ADD COLUMN case_id uuid,
  ADD COLUMN producer_run_version integer,
  ADD COLUMN producer_lease_owner text,
  ADD COLUMN tool_call_ref text,
  ADD COLUMN delegation_policy_refs text[] NOT NULL DEFAULT '{}',
  ADD COLUMN authorization_digest text,
  ADD FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  ADD CONSTRAINT inventory_reallocation_authority_shape CHECK(
    (authority_basis='human_command' AND created_by_run_id IS NULL AND case_id IS NULL
      AND producer_run_version IS NULL AND producer_lease_owner IS NULL AND tool_call_ref IS NULL
      AND cardinality(delegation_policy_refs)=0 AND authorization_digest IS NULL)
    OR (authority_basis='standing_delegation' AND created_by_run_id IS NOT NULL AND case_id IS NOT NULL
      AND producer_run_version IS NOT NULL AND producer_run_version>=1
      AND producer_lease_owner IS NOT NULL AND length(btrim(producer_lease_owner))>0
      AND tool_call_ref IS NOT NULL AND length(btrim(tool_call_ref)) BETWEEN 1 AND 200
      AND cardinality(delegation_policy_refs)>0 AND authorization_digest IS NOT NULL
      AND authorization_digest ~ '^sha256:[a-f0-9]{64}$')
  );
CREATE UNIQUE INDEX inventory_reallocation_native_call
  ON inventory_pending_reallocations(tenant_id,created_by_run_id,tool_call_ref)
  WHERE created_by_run_id IS NOT NULL;

-- Preserve every installed lease, accepted/derived objective, policy and revocation guard.
DO $$
DECLARE installed text; anchor text; replacement text;
BEGIN
  SELECT pg_get_functiondef('app.require_inventory_apportionment_authority()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,'require_inventory_apportionment_authority()','')))
      /length('require_inventory_apportionment_authority()')<>1
    OR (length(installed)-length(replace(installed,'inventory_received_stock_apportion','')))
      /length('inventory_received_stock_apportion')<>1
    OR (length(installed)-length(replace(installed,'NEW.demand_id','')))/length('NEW.demand_id')<>2 THEN
    RAISE EXCEPTION 'native inventory authority differs from its installed objective guards';
  END IF;
  installed:=replace(installed,'require_inventory_apportionment_authority()','require_inventory_reallocation_authority()');
  installed:=replace(installed,'inventory_received_stock_apportion','inventory_pending_stock_reallocate');
  EXECUTE replace(installed,'NEW.demand_id','NEW.source_demand_id');

  SELECT pg_get_functiondef('app.guard_inventory_pending_reallocation()'::regprocedure) INTO installed;
  anchor:='OR target.created_by_run_id IS NOT NULL';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending reallocation writer guard differs';
  END IF;
  EXECUTE replace(installed,anchor,'OR target.created_by_run_id IS DISTINCT FROM NEW.created_by_run_id');

  SELECT pg_get_functiondef('app.require_manager_agent_case_tool_receipt()'::regprocedure) INTO installed;
  anchor:='FROM inventory_supply_apportionments inventory';
  replacement:='FROM (SELECT tenant_id,case_id,created_by_run_id,authority_basis FROM inventory_supply_apportionments
    UNION ALL SELECT tenant_id,case_id,created_by_run_id,authority_basis FROM inventory_pending_reallocations) inventory';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'inventory result receipt guard differs';
  END IF;
  EXECUTE replace(installed,anchor,replacement);
END $$;
CREATE TRIGGER inventory_pending_reallocation_authority BEFORE INSERT ON inventory_pending_reallocations
  FOR EACH ROW EXECUTE FUNCTION app.require_inventory_reallocation_authority();
REVOKE ALL ON FUNCTION app.require_inventory_reallocation_authority() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_inventory_reallocation_authority() TO app;

UPDATE tenant_policies p SET allowed_tools=(
  SELECT jsonb_agg(tool ORDER BY tool) FROM (
    SELECT DISTINCT value AS tool FROM jsonb_array_elements_text(p.allowed_tools)
    UNION SELECT 'manager_reallocate_pending_stock'
  ) tools
) WHERE p.allowed_tools ? 'manager_inventory_context'
  AND NOT p.allowed_tools ? 'manager_reallocate_pending_stock';

-- Waiting after an internal effect requires the actual effect and recorded result.
CREATE OR REPLACE FUNCTION app.require_inventory_supply_wait() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.action='schedule_check' AND EXISTS(SELECT 1 FROM manager_cases c
    WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.case_id AND c.feature_id='F07'
      AND c.effect_capability='INTERNAL_WRITE' AND c.lifecycle<>'monitoring') THEN
    IF NOT EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts r
      WHERE r.tenant_id=NEW.tenant_id AND r.case_id=NEW.case_id AND r.run_id=NEW.run_id
        AND r.action='record_result')
      OR NOT EXISTS(SELECT 1 FROM (
        SELECT tenant_id,case_id,created_by_run_id,authority_basis FROM inventory_supply_apportionments
        UNION ALL SELECT tenant_id,case_id,created_by_run_id,authority_basis FROM inventory_pending_reallocations
      ) effect WHERE effect.tenant_id=NEW.tenant_id AND effect.case_id=NEW.case_id
        AND effect.created_by_run_id=NEW.run_id AND effect.authority_basis='standing_delegation') THEN
      RAISE EXCEPTION 'inventory wait requires its current recorded effect result' USING ERRCODE='42501';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_supply_wait BEFORE INSERT ON agent_manager_case_tool_receipts
  FOR EACH ROW EXECUTE FUNCTION app.require_inventory_supply_wait();
REVOKE ALL ON FUNCTION app.require_inventory_supply_wait() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_inventory_supply_wait() TO app;
