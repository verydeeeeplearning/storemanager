-- A delegated inventory task owns a concrete objective before its first write.
ALTER TABLE agent_manager_derived_tasks
  ADD COLUMN inventory_demand_id uuid,
  ADD COLUMN inventory_target_quantity numeric(48,21),
  ADD COLUMN inventory_received_at_open numeric(48,21),
  ADD FOREIGN KEY(tenant_id,inventory_demand_id) REFERENCES manager_demands(tenant_id,demand_id),
  ADD CONSTRAINT derived_inventory_objective_shape CHECK(
    (inventory_demand_id IS NULL AND inventory_target_quantity IS NULL AND inventory_received_at_open IS NULL)
    OR (inventory_demand_id IS NOT NULL AND feature_id='F07' AND completion_conditions='[]'::jsonb
      AND inventory_target_quantity IS NOT NULL AND inventory_received_at_open IS NOT NULL
      AND inventory_received_at_open>=0 AND inventory_target_quantity>inventory_received_at_open));

CREATE OR REPLACE FUNCTION app.require_derived_inventory_objective() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.inventory_demand_id IS NULL THEN
    IF EXISTS(SELECT 1 FROM manager_cases WHERE tenant_id=NEW.tenant_id AND case_id=NEW.child_case_id
      AND effect_capability='INTERNAL_WRITE') THEN
      RAISE EXCEPTION 'inventory write task requires a concrete demand objective' USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text||':demand:'||NEW.inventory_demand_id::text,0));
  IF NOT EXISTS(SELECT 1 FROM manager_demands d JOIN inventory_demand_specs s
      ON s.tenant_id=d.tenant_id AND s.demand_id=d.demand_id AND s.store_id=d.store_id
      WHERE d.tenant_id=NEW.tenant_id AND d.store_id=NEW.store_id AND d.demand_id=NEW.inventory_demand_id
        AND d.quantity=NEW.inventory_target_quantity
        AND coalesce((SELECT sum(received) FROM manager_demand_allocations a
          WHERE a.tenant_id=d.tenant_id AND a.demand_id=d.demand_id),0)=NEW.inventory_received_at_open) THEN
    RAISE EXCEPTION 'inventory objective differs from the current store ledger' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER derived_inventory_objective BEFORE INSERT ON agent_manager_derived_tasks
  FOR EACH ROW EXECUTE FUNCTION app.require_derived_inventory_objective();
REVOKE ALL ON FUNCTION app.require_derived_inventory_objective() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_derived_inventory_objective() TO app;

-- Keep every existing lease, owner, source and policy check in the installed guard.
DO $$
DECLARE installed text; anchor text:='AND task.child_case_id=NEW.case_id';
BEGIN
  SELECT pg_get_functiondef('app.require_inventory_apportionment_authority()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'inventory assignment objective guard anchor differs';
  END IF;
  EXECUTE replace(installed,anchor,anchor||' AND task.inventory_demand_id=NEW.demand_id');
END $$;

ALTER TABLE inventory_supply_apportionments ADD COLUMN received_quantity_before numeric(48,21)
  CHECK(received_quantity_before>=0);
CREATE OR REPLACE FUNCTION app.require_inventory_apportionment_prior_quantity() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text||':demand:'||NEW.demand_id::text,0));
  IF NEW.received_quantity_before IS NULL OR NEW.received_quantity_before IS DISTINCT FROM
    coalesce((SELECT sum(received) FROM manager_demand_allocations
      WHERE tenant_id=NEW.tenant_id AND demand_id=NEW.demand_id),0) THEN
    RAISE EXCEPTION 'inventory prior quantity differs from its locked ledger' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_apportionment_prior_quantity BEFORE INSERT ON inventory_supply_apportionments
  FOR EACH ROW EXECUTE FUNCTION app.require_inventory_apportionment_prior_quantity();
REVOKE ALL ON FUNCTION app.require_inventory_apportionment_prior_quantity() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_inventory_apportionment_prior_quantity() TO app;

CREATE OR REPLACE FUNCTION app.require_inventory_task_completion() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE target agent_manager_derived_tasks;
BEGIN
  IF NEW.action<>'complete_case' OR NOT EXISTS(SELECT 1 FROM manager_cases
    WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id AND source_type='manager_derived_task'
      AND feature_id='F07') THEN RETURN NEW; END IF;
  SELECT * INTO target FROM agent_manager_derived_tasks
    WHERE tenant_id=NEW.tenant_id AND child_case_id=NEW.case_id;
  IF NOT FOUND OR target.inventory_demand_id IS NULL THEN
    RAISE EXCEPTION 'inventory completion requires its frozen objective' USING ERRCODE='42501';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text||':demand:'||target.inventory_demand_id::text,0));
  IF NOT EXISTS(SELECT 1 FROM manager_demands d WHERE d.tenant_id=NEW.tenant_id
      AND d.store_id=NEW.store_id AND d.demand_id=target.inventory_demand_id
      AND d.quantity=target.inventory_target_quantity
      AND coalesce((SELECT sum(received) FROM manager_demand_allocations a
        WHERE a.tenant_id=d.tenant_id AND a.demand_id=d.demand_id),0)>=target.inventory_target_quantity)
    OR NOT EXISTS(SELECT 1 FROM inventory_supply_apportionments a WHERE a.tenant_id=NEW.tenant_id
      AND a.store_id=NEW.store_id AND a.case_id=NEW.case_id AND a.demand_id=target.inventory_demand_id
      AND a.authority_basis='standing_delegation') THEN
    RAISE EXCEPTION 'inventory objective has not been fulfilled by the recorded task' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER inventory_task_completion BEFORE INSERT ON agent_manager_case_tool_receipts
  FOR EACH ROW EXECUTE FUNCTION app.require_inventory_task_completion();
REVOKE ALL ON FUNCTION app.require_inventory_task_completion() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_inventory_task_completion() TO app;
