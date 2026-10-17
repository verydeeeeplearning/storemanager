-- P71-F040b: an owner's acknowledgement that a store's inventory units are mixed.
--
-- When the verified inventory lines of a store use more than one unit (for example kg and ea),
-- the server has no conversion rule, so comparing a coupon cap with the stock quantity is only a
-- reference. A campaign plan for such a store is allowed only when an owner or hq_admin has
-- acknowledged exactly that. The acknowledgement is bound to the store and to the unit
-- composition (the fingerprint of sku/unit/verification per inventory line, without quantities),
-- not to a single opportunity: when the composition changes the fingerprint changes and an older
-- acknowledgement no longer matches. The opportunity it was made on is kept for audit.
--
-- Rows are append-only like the other F10 evidence tables and are never updated or deleted.
CREATE TABLE campaign_inventory_unit_acknowledgements (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  opportunity_id uuid NOT NULL,
  unit_fingerprint text NOT NULL CHECK (unit_fingerprint ~ '^[0-9a-f]{64}$'),
  unit_composition jsonb NOT NULL CHECK (
    jsonb_typeof(unit_composition) = 'array' AND jsonb_array_length(unit_composition) > 1
  ),
  statement_code text NOT NULL CHECK (statement_code = 'mixed_unit_inventory_reference_only'),
  acknowledged_by text NOT NULL CHECK (btrim(acknowledged_by) <> ''),
  acknowledged_role text NOT NULL CHECK (acknowledged_role IN ('owner','hq_admin')),
  acknowledged_at timestamptz NOT NULL,
  UNIQUE (tenant_id, id, store_id),
  UNIQUE (tenant_id, store_id, unit_fingerprint),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, opportunity_id, store_id)
    REFERENCES campaign_opportunities(tenant_id, id, store_id)
);
CREATE INDEX campaign_inventory_unit_acks_opportunity_idx
  ON campaign_inventory_unit_acknowledgements (tenant_id, store_id, opportunity_id);

ALTER TABLE campaign_inventory_unit_acknowledgements ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaign_inventory_unit_acknowledgements FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON campaign_inventory_unit_acknowledgements FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
CREATE TRIGGER f10_append_only BEFORE UPDATE OR DELETE
  ON campaign_inventory_unit_acknowledgements
  FOR EACH ROW EXECUTE FUNCTION app.reject_f10_evidence_mutation();

GRANT SELECT,INSERT ON campaign_inventory_unit_acknowledgements TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON campaign_inventory_unit_acknowledgements FROM app;
