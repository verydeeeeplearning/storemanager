-- F018: the store's required headcount is server state, not a field the draft author supplies.
--
-- A draft stored whatever uncovered slots the request body listed, so a draft with one person for a
-- two-person lunch became approval-ready when the client sent an empty list. The owner now enters
-- required headcount per weekday and time range. Each save is a new immutable version; the draft
-- records which version it was judged against and keeps the server-computed shortfall in its own
-- column so the client-reported list is never overwritten.
CREATE TABLE store_staffing_demand_versions (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  slots jsonb NOT NULL CHECK (
    jsonb_typeof(slots) = 'array' AND jsonb_array_length(slots) BETWEEN 1 AND 100
  ),
  created_by text NOT NULL CHECK (length(btrim(created_by)) BETWEEN 1 AND 200),
  idempotency_key text NOT NULL CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (tenant_id, store_id, version),
  UNIQUE (tenant_id, store_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);
ALTER TABLE store_staffing_demand_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_staffing_demand_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON store_staffing_demand_versions FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
REVOKE ALL ON store_staffing_demand_versions FROM PUBLIC, app, authenticated;
GRANT SELECT, INSERT ON store_staffing_demand_versions TO app;
CREATE TRIGGER store_staffing_demand_versions_immutable
  BEFORE UPDATE OR DELETE ON store_staffing_demand_versions
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();

ALTER TABLE schedule_draft_versions
  ADD COLUMN server_uncovered_slots jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK (jsonb_typeof(server_uncovered_slots) = 'array'),
  ADD COLUMN staffing_demand_version integer NULL CHECK (staffing_demand_version > 0);

COMMENT ON TABLE store_staffing_demand_versions IS
  'Owner-entered required headcount per weekday/time range; immutable versions';
COMMENT ON COLUMN schedule_draft_versions.server_uncovered_slots IS
  'Shortfall computed by the server from the demand version this draft was judged against';
