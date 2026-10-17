-- P71-F040b: a campaign plan records the acknowledgement that opened it.
--
-- A plan created for a store with mixed inventory units carries the acknowledgement it relied on,
-- so the plan can show that its stock comparison is for reference only. The column is NULL for
-- every plan whose stock units were a single verified unit and for plans created before this
-- migration; NULL makes no claim about how those older plans compared stock.
ALTER TABLE campaign_plan_versions
  ADD COLUMN inventory_unit_acknowledgement_id uuid NULL;

ALTER TABLE campaign_plan_versions
  ADD CONSTRAINT campaign_plan_versions_inventory_unit_ack_fk
  FOREIGN KEY (tenant_id, inventory_unit_acknowledgement_id, store_id)
  REFERENCES campaign_inventory_unit_acknowledgements(tenant_id, id, store_id);
