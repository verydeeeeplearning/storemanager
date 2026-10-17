-- Actual values remain bound to the original append-only answer and Case purpose.
CREATE TABLE grant_dossier_fact_values (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  field_name text NOT NULL CHECK(field_name IN ('biz_type','region','annual_revenue_krw','employee_count')),
  safe_fact_ref text NOT NULL CHECK(char_length(safe_fact_ref) BETWEEN 1 AND 500),
  fact_text text NOT NULL CHECK(octet_length(fact_text) BETWEEN 1 AND 1024
    AND fact_text::jsonb ? field_name
    AND fact_text::jsonb=jsonb_build_object(field_name,fact_text::jsonb->field_name)),
  idempotency_key text NOT NULL CHECK(char_length(idempotency_key) BETWEEN 1 AND 200),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  answered_by text NOT NULL,
  answered_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,case_id,field_name),
  FOREIGN KEY(tenant_id,case_id,field_name)
    REFERENCES grant_dossier_answers(tenant_id,case_id,field_name) ON DELETE CASCADE,
  FOREIGN KEY(tenant_id,store_id,case_id)
    REFERENCES grant_dossier_cases(tenant_id,store_id,case_id) ON DELETE CASCADE
);
ALTER TABLE grant_dossier_fact_values ENABLE ROW LEVEL SECURITY;
ALTER TABLE grant_dossier_fact_values FORCE ROW LEVEL SECURITY;
CREATE POLICY current_dossier_values ON grant_dossier_fact_values FOR ALL TO app
  USING(tenant_id=app.current_tenant_id() AND EXISTS(
    SELECT 1 FROM grant_dossier_cases c JOIN current_consent_records consent
      ON consent.tenant_id=c.tenant_id AND consent.id=c.consent_record_id
    WHERE c.tenant_id=grant_dossier_fact_values.tenant_id
      AND c.case_id=grant_dossier_fact_values.case_id AND c.retention_until>now()
      AND consent.purpose=c.purpose AND consent.channel='product' AND consent.status='granted'
  )) WITH CHECK(tenant_id=app.current_tenant_id());
GRANT SELECT,INSERT ON grant_dossier_fact_values TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON grant_dossier_fact_values FROM app;

CREATE OR REPLACE FUNCTION app.validate_dossier_fact_value() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE c grant_dossier_cases%ROWTYPE; a grant_dossier_answers%ROWTYPE; h text; v jsonb;
BEGIN
  SELECT * INTO c FROM grant_dossier_cases WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id FOR SHARE;
  SELECT * INTO a FROM grant_dossier_answers WHERE tenant_id=NEW.tenant_id
    AND case_id=NEW.case_id AND field_name=NEW.field_name;
  IF c.case_id IS NULL OR a.case_id IS NULL OR NEW.store_id IS DISTINCT FROM c.store_id
    OR app.current_actor_role() NOT IN ('owner','hq_admin','store_manager')
    OR NOT EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=c.tenant_id
      AND m.user_id=app.current_actor_id() AND m.role=app.current_actor_role() AND m.status='active'
      AND (m.store_id=c.store_id OR (m.store_id IS NULL AND m.role IN ('owner','hq_admin'))))
    OR c.state<>'facts_needed' OR NEW.safe_fact_ref IS DISTINCT FROM a.safe_fact_ref
    OR NEW.answered_by IS DISTINCT FROM a.answered_by OR NEW.answered_at IS DISTINCT FROM a.answered_at
    OR NEW.answered_by IS DISTINCT FROM app.current_actor_id() OR c.retention_until<=now()
    OR NOT EXISTS(SELECT 1 FROM current_consent_records consent WHERE consent.tenant_id=c.tenant_id
      AND consent.id=c.consent_record_id AND consent.purpose=c.purpose
      AND consent.channel='product' AND consent.status='granted') THEN
    RAISE EXCEPTION 'fact value differs from its current answer authority' USING ERRCODE='42501';
  END IF;
  v:=NEW.fact_text::jsonb->NEW.field_name;
  IF (NEW.field_name IN ('biz_type','region') AND (jsonb_typeof(v)<>'string'
      OR btrim(v#>>'{}')='' OR octet_length(v#>>'{}')>512))
    OR (NEW.field_name IN ('annual_revenue_krw','employee_count') AND
      (jsonb_typeof(v)<>'number' OR (v#>>'{}') !~ '^[0-9]+$'
       OR (v#>>'{}')::numeric>CASE WHEN NEW.field_name='employee_count' THEN 2147483647 ELSE 9223372036854775807 END)) THEN
    RAISE EXCEPTION 'fact value has an invalid field shape' USING ERRCODE='42501';
  END IF;
  h:=encode(sha256(convert_to(concat_ws(E'\n',c.tenant_id::text,c.store_id::text,c.case_id::text,
    c.consent_record_id::text,c.purpose,NEW.field_name,NEW.fact_text),'UTF8')),'hex');
  IF a.source_sha256<>h OR NEW.safe_fact_ref<>'safe-fact:dossier-answer:'||c.case_id::text||':'||NEW.field_name||':sha256:'||h THEN
    RAISE EXCEPTION 'fact value digest differs from its provenance' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER dossier_fact_value_gate BEFORE INSERT ON grant_dossier_fact_values
  FOR EACH ROW EXECUTE FUNCTION app.validate_dossier_fact_value();
