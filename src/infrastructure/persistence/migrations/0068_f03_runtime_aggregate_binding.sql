-- PLAN_40 F03-P3: immutable product-preparation -> shared LangGraph run linkage
-- and durable receipts for the exact confirm/share aggregate saga.

CREATE TABLE schedule_approval_runtime_links (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  preparation_id uuid NOT NULL,
  run_id uuid NOT NULL,
  aggregate_payload_hash text NOT NULL
    CHECK (aggregate_payload_hash ~ '^[0-9a-f]{64}$'),
  linked_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, preparation_id),
  UNIQUE (tenant_id, run_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, preparation_id)
    REFERENCES schedule_approval_preparations(tenant_id, id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id)
);

CREATE TABLE schedule_confirmations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  preparation_id uuid NOT NULL,
  run_id uuid NOT NULL,
  approval_request_id uuid NOT NULL,
  cycle_id uuid NOT NULL,
  draft_id uuid NOT NULL,
  draft_version integer NOT NULL CHECK (draft_version > 0),
  aggregate_payload_hash text NOT NULL
    CHECK (aggregate_payload_hash ~ '^[0-9a-f]{64}$'),
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, preparation_id),
  UNIQUE (tenant_id, approval_request_id),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, preparation_id)
    REFERENCES schedule_approval_preparations(tenant_id, id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id),
  FOREIGN KEY (tenant_id, approval_request_id)
    REFERENCES approval_requests(tenant_id, id),
  FOREIGN KEY (tenant_id, cycle_id) REFERENCES schedule_cycles(tenant_id, id),
  FOREIGN KEY (tenant_id, draft_id) REFERENCES schedule_draft_versions(tenant_id, id)
);

-- A confirmed draft may be retried, but it may never materialize duplicate shifts.
CREATE UNIQUE INDEX shifts_schedule_assignment_once_idx
  ON shifts (tenant_id, store_id, shift_id)
  WHERE shift_id IS NOT NULL;

CREATE OR REPLACE FUNCTION app.validate_schedule_cycle_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'planning'
       OR NEW.current_draft_version <> 0
       OR NEW.confirmed_version IS NOT NULL THEN
      RAISE EXCEPTION 'schedule cycle must begin as an unconfirmed planning row'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;

  IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.store_id IS DISTINCT FROM OLD.store_id
     OR NEW.week_start IS DISTINCT FROM OLD.week_start
     OR NEW.timezone IS DISTINCT FROM OLD.timezone
     OR NEW.input_deadline IS DISTINCT FROM OLD.input_deadline
     OR NEW.planning_deadline IS DISTINCT FROM OLD.planning_deadline
     OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
     OR NEW.created_by IS DISTINCT FROM OLD.created_by
     OR NEW.created_at IS DISTINCT FROM OLD.created_at
     OR NEW.updated_at < OLD.updated_at THEN
    RAISE EXCEPTION 'schedule cycle immutable fields cannot change'
      USING ERRCODE='42501';
  END IF;

  IF NEW.status = 'draft_ready'
     AND NEW.current_draft_version = OLD.current_draft_version + 1
     AND NEW.confirmed_version IS NOT DISTINCT FROM OLD.confirmed_version THEN
    RETURN NEW;
  END IF;

  IF OLD.status IN ('draft_ready','approval_required')
     AND OLD.confirmed_version IS NULL
     AND NEW.status = 'confirmed'
     AND NEW.current_draft_version = OLD.current_draft_version
     AND NEW.confirmed_version = OLD.current_draft_version THEN
    RETURN NEW;
  END IF;

  RAISE EXCEPTION 'schedule cycle update is not an allowed draft or confirmation CAS'
    USING ERRCODE='42501';
END
$$;

CREATE TRIGGER schedule_approval_runtime_links_append_only
  BEFORE UPDATE OR DELETE ON schedule_approval_runtime_links
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
CREATE TRIGGER schedule_confirmations_append_only
  BEFORE UPDATE OR DELETE ON schedule_confirmations
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();

ALTER TABLE schedule_approval_runtime_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE schedule_approval_runtime_links FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_app_access ON schedule_approval_runtime_links
  FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

ALTER TABLE schedule_confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE schedule_confirmations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_app_access ON schedule_confirmations
  FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT,INSERT ON schedule_approval_runtime_links,schedule_confirmations TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON schedule_approval_runtime_links,
  schedule_confirmations FROM app,authenticated;

COMMENT ON TABLE schedule_approval_runtime_links IS
  'Immutable F03 preparation ownership by one frozen shared LangGraph run';
COMMENT ON TABLE schedule_confirmations IS
  'Durable exact-draft receipt written by the authorized aggregate commit handler';
