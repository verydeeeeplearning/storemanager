-- Completed investigations remain immutable; rejected connections have their own audit.
CREATE TABLE grant_dossier_result_rejections (
  rejection_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  case_version integer NOT NULL CHECK(case_version>0),
  job_id uuid NOT NULL,
  expected_digest text NOT NULL CHECK(expected_digest ~ '^[0-9a-f]{64}$'),
  observed_digest text NOT NULL CHECK(observed_digest ~ '^[0-9a-f]{64}$'),
  reason text NOT NULL CHECK(reason IN ('case_binding_mismatch','schema_mismatch',
    'storage_binding_mismatch','content_digest_mismatch','draft_schema_invalid','evidence_binding_mismatch')),
  observed_at timestamptz NOT NULL,
  UNIQUE(tenant_id,case_id,job_id,expected_digest,reason,observed_digest),
  FOREIGN KEY(tenant_id,store_id,case_id) REFERENCES grant_dossier_cases(tenant_id,store_id,case_id) ON DELETE CASCADE,
  FOREIGN KEY(tenant_id,job_id) REFERENCES deep_agent_results(tenant_id,job_id) ON DELETE CASCADE
);
ALTER TABLE grant_dossier_result_rejections ENABLE ROW LEVEL SECURITY;
ALTER TABLE grant_dossier_result_rejections FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON grant_dossier_result_rejections FOR ALL TO app
  USING(tenant_id=app.current_tenant_id()) WITH CHECK(tenant_id=app.current_tenant_id());
GRANT SELECT,INSERT ON grant_dossier_result_rejections TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON grant_dossier_result_rejections FROM app;
CREATE OR REPLACE FUNCTION app.validate_dossier_result_rejection() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM grant_dossier_cases c JOIN deep_agent_jobs j
    ON j.tenant_id=c.tenant_id AND j.job_id=c.deep_agent_job_id
    JOIN deep_agent_results r ON r.tenant_id=j.tenant_id AND r.job_id=j.job_id
    WHERE c.tenant_id=NEW.tenant_id AND c.store_id=NEW.store_id AND c.case_id=NEW.case_id
      AND c.version=NEW.case_version AND c.state='dossier_researching'
      AND j.job_id=NEW.job_id AND j.status='completed' AND r.output_digest=NEW.expected_digest
      AND NEW.observed_at>=c.updated_at AND c.retention_until>now()
      AND EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=c.tenant_id
        AND m.user_id=c.created_by AND m.status='active' AND m.role IN ('owner','hq_admin','store_manager')
        AND (m.store_id=c.store_id OR (m.store_id IS NULL AND m.role IN ('owner','hq_admin'))))
      AND EXISTS(SELECT 1 FROM grants_catalog catalog WHERE catalog.id=c.opportunity_id
        AND (catalog.tenant_id IS NULL OR catalog.tenant_id=c.tenant_id)
        AND (catalog.revised_at IS NULL OR catalog.revised_at<=c.created_at))
      AND NOT EXISTS(SELECT 1 FROM grant_dossier_preparations p
        WHERE p.tenant_id=c.tenant_id AND p.parent_case_id=c.case_id)
      AND EXISTS(SELECT 1 FROM current_consent_records consent WHERE consent.tenant_id=c.tenant_id
        AND consent.id=c.consent_record_id AND consent.purpose=c.purpose
        AND consent.channel='product' AND consent.status='granted')) THEN
    RAISE EXCEPTION 'rejected result differs from its current Case and immutable result' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER dossier_result_rejection_gate BEFORE INSERT ON grant_dossier_result_rejections
  FOR EACH ROW EXECUTE FUNCTION app.validate_dossier_result_rejection();
CREATE TRIGGER dossier_result_rejection_append_only BEFORE UPDATE OR DELETE ON grant_dossier_result_rejections
  FOR EACH ROW EXECUTE FUNCTION app.reject_grant_dossier_evidence_mutation();
ALTER TABLE grant_dossier_preparations DROP CONSTRAINT grant_dossier_preparations_reason_check;
ALTER TABLE grant_dossier_preparations ADD CONSTRAINT grant_dossier_preparations_reason_check
  CHECK(reason IN ('failed','supplement','legacy_input','rejected_result'));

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
        AND j.job_id=p.deep_agent_job_id
        AND (NEW.reason='rejected_result' OR NEW.reason_ref='deep-agent-job:'||j.job_id::text)
        AND ((NEW.reason='failed' AND j.status IN ('failed','timed_out','budget_exhausted','cancelled'))
          OR (NEW.reason='rejected_result' AND j.status='completed' AND EXISTS(
            SELECT 1 FROM grant_dossier_result_rejections rejected JOIN deep_agent_results result
              ON result.tenant_id=rejected.tenant_id AND result.job_id=rejected.job_id
            WHERE rejected.tenant_id=NEW.tenant_id AND rejected.case_id=p.case_id
              AND rejected.job_id=j.job_id AND rejected.expected_digest=result.output_digest
              AND NEW.reason_ref='dossier-result-rejection:'||rejected.rejection_id::text))
          OR (NEW.reason='legacy_input' AND j.status IN ('completed','cancelled')
            AND (jsonb_array_length(j.context_projection->'selected_refs')=0
              OR jsonb_array_length(j.context_projection->'facts')=0)))) THEN
      RAISE EXCEPTION 'preparation requires a terminal unusable investigation' USING ERRCODE='42501';
    END IF;
  END IF;
  RETURN NEW;
END $$;
