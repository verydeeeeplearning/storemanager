-- PLAN68 K09: exact immutable preparation -> normal frozen run linkage.
-- Storage access only; this grants no approval, dispatch or human privilege.
CREATE TABLE manager_vacancy_contact_runtime_links (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  preparation_id uuid NOT NULL,
  run_id uuid NOT NULL,
  aggregate_payload_hash text NOT NULL CHECK (aggregate_payload_hash ~ '^[0-9a-f]{64}$'),
  manager_contact_semantic_hash text NOT NULL CHECK (manager_contact_semantic_hash ~ '^[0-9a-f]{64}$'),
  linked_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  PRIMARY KEY (tenant_id,preparation_id),
  UNIQUE (tenant_id,run_id),
  FOREIGN KEY (tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY (tenant_id,preparation_id) REFERENCES manager_vacancy_contact_preparations(tenant_id,id),
  FOREIGN KEY (tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id)
);
CREATE OR REPLACE FUNCTION app.validate_manager_contact_runtime_link()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM manager_vacancy_contact_preparations p JOIN graph_runs r
      ON r.tenant_id=p.tenant_id AND r.run_id=NEW.run_id
    WHERE p.tenant_id=NEW.tenant_id AND p.id=NEW.preparation_id
      AND p.store_id=NEW.store_id AND r.store_id=p.store_id AND r.capability='peo01'
      AND r.execution_mode='live' AND r.stop_requested_at IS NULL
      AND p.aggregate_payload_hash=NEW.aggregate_payload_hash
      AND p.manager_contact_semantic_hash=NEW.manager_contact_semantic_hash
      AND r.runtime_identity->>'actor_id'=p.prepared_by::text
      AND r.runtime_identity->'authority_context'=jsonb_build_object(
        'authority_kind','product_preparation','preparation_kind','f03_vacancy_contact',
        'preparation_id',p.id::text,'aggregate_payload_hash',p.aggregate_payload_hash,
        'manager_contact_semantic_hash',p.manager_contact_semantic_hash,'case_id',p.case_id::text)
  ) THEN
    RAISE EXCEPTION 'contact runtime linkage differs from the exact frozen authority'
      USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_vacancy_contact_runtime_links_exact_binding BEFORE INSERT
  ON manager_vacancy_contact_runtime_links FOR EACH ROW
  EXECUTE FUNCTION app.validate_manager_contact_runtime_link();
CREATE TRIGGER manager_vacancy_contact_runtime_links_append_only BEFORE UPDATE OR DELETE
  ON manager_vacancy_contact_runtime_links FOR EACH ROW
  EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
ALTER TABLE manager_vacancy_contact_runtime_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_vacancy_contact_runtime_links FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_app_access ON manager_vacancy_contact_runtime_links FOR ALL TO app
  USING (tenant_id=app.current_tenant_id()) WITH CHECK (tenant_id=app.current_tenant_id());
GRANT SELECT,INSERT ON manager_vacancy_contact_runtime_links TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON manager_vacancy_contact_runtime_links FROM app,authenticated;
