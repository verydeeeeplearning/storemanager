-- A Case keeps one immutable job/submission lifecycle; a new round is a new Case.
CREATE TABLE grant_dossier_preparations (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  parent_case_id uuid NOT NULL,
  child_case_id uuid NOT NULL,
  reason text NOT NULL CHECK(reason IN ('failed','supplement','legacy_input')),
  reason_ref text NOT NULL CHECK(char_length(reason_ref) BETWEEN 1 AND 500),
  requested_fields text[] NOT NULL DEFAULT '{}' CHECK(requested_fields <@ ARRAY[
    'biz_type','region','annual_revenue_krw','employee_count']::text[]
    AND array_position(requested_fields,NULL) IS NULL),
  idempotency_key text NOT NULL CHECK(char_length(idempotency_key) BETWEEN 1 AND 200),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,parent_case_id,reason_ref),
  UNIQUE(tenant_id,child_case_id),
  UNIQUE(tenant_id,idempotency_key),
  CHECK(parent_case_id<>child_case_id),
  FOREIGN KEY(tenant_id,store_id,parent_case_id)
    REFERENCES grant_dossier_cases(tenant_id,store_id,case_id) ON DELETE CASCADE,
  FOREIGN KEY(tenant_id,store_id,child_case_id)
    REFERENCES grant_dossier_cases(tenant_id,store_id,case_id) ON DELETE CASCADE
);
ALTER TABLE grant_dossier_preparations ENABLE ROW LEVEL SECURITY;
ALTER TABLE grant_dossier_preparations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON grant_dossier_preparations FOR ALL TO app
  USING(tenant_id=app.current_tenant_id()) WITH CHECK(tenant_id=app.current_tenant_id());
GRANT SELECT,INSERT ON grant_dossier_preparations TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON grant_dossier_preparations FROM app;

CREATE OR REPLACE FUNCTION app.validate_dossier_preparation_round() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE p grant_dossier_cases%ROWTYPE; c grant_dossier_cases%ROWTYPE;
BEGIN
  SELECT * INTO p FROM grant_dossier_cases WHERE tenant_id=NEW.tenant_id
    AND store_id=NEW.store_id AND case_id=NEW.parent_case_id FOR SHARE;
  SELECT * INTO c FROM grant_dossier_cases WHERE tenant_id=NEW.tenant_id
    AND store_id=NEW.store_id AND case_id=NEW.child_case_id FOR SHARE;
  IF p.case_id IS NULL OR c.case_id IS NULL OR p.opportunity_id<>c.opportunity_id
    OR c.version<>1 OR c.deep_agent_job_id IS NOT NULL
    OR c.state NOT IN ('matched_candidate','facts_needed')
    OR c.created_at<p.updated_at OR NEW.created_at<>c.created_at
    OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
    OR NEW.created_by IS DISTINCT FROM c.created_by THEN
    RAISE EXCEPTION 'preparation round is outside its fresh Case boundary' USING ERRCODE='42501';
  END IF;
  IF NEW.reason='supplement' THEN
    IF p.state<>'supplement_requested' OR NOT EXISTS(
      SELECT 1 FROM grant_dossier_supplements s WHERE s.tenant_id=NEW.tenant_id
        AND s.case_id=p.case_id AND s.request_ref=NEW.reason_ref
        AND s.requested_fields=NEW.requested_fields) THEN
      RAISE EXCEPTION 'preparation requires its recorded supplement' USING ERRCODE='42501';
    END IF;
  ELSE
    IF p.state<>'dossier_researching' OR NEW.requested_fields<>'{}' OR NOT EXISTS(
      SELECT 1 FROM deep_agent_jobs j WHERE j.tenant_id=NEW.tenant_id
        AND j.job_id=p.deep_agent_job_id AND NEW.reason_ref='deep-agent-job:'||j.job_id::text
        AND ((NEW.reason='failed' AND j.status IN ('failed','timed_out','budget_exhausted','cancelled'))
          OR (NEW.reason='legacy_input' AND j.status IN ('completed','cancelled')
            AND (jsonb_array_length(j.context_projection->'selected_refs')=0
              OR jsonb_array_length(j.context_projection->'facts')=0)))) THEN
      RAISE EXCEPTION 'preparation requires a terminal unusable investigation' USING ERRCODE='42501';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER dossier_preparation_insert_guard BEFORE INSERT ON grant_dossier_preparations
  FOR EACH ROW EXECUTE FUNCTION app.validate_dossier_preparation_round();
CREATE TRIGGER dossier_preparation_append_only BEFORE UPDATE OR DELETE ON grant_dossier_preparations
  FOR EACH ROW EXECUTE FUNCTION app.reject_grant_dossier_evidence_mutation();
REVOKE ALL ON FUNCTION app.validate_dossier_preparation_round() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_dossier_preparation_round() TO app;
