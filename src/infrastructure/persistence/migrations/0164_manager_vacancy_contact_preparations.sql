-- PLAN68 K09: immutable public preparation and exact effect payloads.
-- No approver grant, logical principal, dispatch queue or sending permission.
CREATE TABLE manager_vacancy_contact_preparations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  vacancy_id uuid NOT NULL,
  cycle_id uuid NOT NULL,
  cycle_version integer NOT NULL CHECK (cycle_version >= 0),
  confirmed_version integer CHECK (confirmed_version > 0),
  candidate_input_watermark text NOT NULL CHECK (candidate_input_watermark ~ '^[0-9a-f]{64}$'),
  vacancy_payload_hash text NOT NULL CHECK (vacancy_payload_hash ~ '^[0-9a-f]{64}$'),
  manager_contact_preview jsonb NOT NULL CHECK (jsonb_typeof(manager_contact_preview)='object'),
  manager_contact_semantic_hash text NOT NULL CHECK (manager_contact_semantic_hash ~ '^[0-9a-f]{64}$'),
  step_payloads jsonb NOT NULL CHECK (jsonb_typeof(step_payloads)='array' AND jsonb_array_length(step_payloads) BETWEEN 1 AND 20),
  aggregate_steps jsonb NOT NULL CHECK (jsonb_typeof(aggregate_steps)='array' AND jsonb_array_length(aggregate_steps)=jsonb_array_length(step_payloads)),
  aggregate_payload_hash text NOT NULL CHECK (aggregate_payload_hash ~ '^[0-9a-f]{64}$'),
  execute_before timestamptz NOT NULL,
  prepared_by uuid NOT NULL,
  created_at timestamptz NOT NULL,
  idempotency_key text NOT NULL CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  UNIQUE (tenant_id,id),
  UNIQUE (tenant_id,idempotency_key),
  FOREIGN KEY (tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY (tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY (tenant_id,vacancy_id) REFERENCES schedule_vacancies(tenant_id,id),
  FOREIGN KEY (tenant_id,cycle_id) REFERENCES schedule_cycles(tenant_id,id),
  CHECK (execute_before > created_at),
  CHECK ((manager_contact_preview->'manager_binding'->>'tenant_id'=tenant_id::text
    AND manager_contact_preview->'manager_binding'->>'store_id'=store_id::text
    AND manager_contact_preview->'manager_binding'->>'subject_id'=case_id::text
    AND manager_contact_preview->'contact'->'sender'->>'principal_id'=prepared_by::text
    AND manager_contact_preview->'contact'->>'channel'='app'
    AND manager_contact_preview->'contact'->>'purpose'='transactional_information'
    AND manager_contact_preview ?& ARRAY[
      'schema_version','contact','manager_binding','prepared_at','review_expires_at','private_snapshot_hash']
    AND manager_contact_preview - ARRAY[
      'schema_version','contact','manager_binding','prepared_at','review_expires_at','private_snapshot_hash']='{}'::jsonb
    AND jsonb_typeof(manager_contact_preview->'contact')='object'
    AND (manager_contact_preview->'contact') ?& ARRAY[
      'purpose','recipient_ids','channel','message','window_start','window_end','initial_count','followup_count','sender']
    AND manager_contact_preview->'contact'->'initial_count'='1'::jsonb
    AND jsonb_typeof(manager_contact_preview->'contact'->'message')='string'
    AND length(btrim(manager_contact_preview->'contact'->>'message')) BETWEEN 1 AND 2000
    AND jsonb_typeof(manager_contact_preview->'contact'->'recipient_ids')='array'
    AND jsonb_array_length(manager_contact_preview->'contact'->'recipient_ids') BETWEEN 1 AND 10
    AND (manager_contact_preview->'contact'->'sender') ?& ARRAY['kind','principal_id']
    AND (manager_contact_preview->'contact'->'sender') - ARRAY['kind','principal_id']='{}'::jsonb
    AND manager_contact_preview->'contact'->'sender'->>'kind'='human'
    AND jsonb_typeof(manager_contact_preview->'manager_binding')='object'
    AND (manager_contact_preview->'manager_binding') ?& ARRAY[
      'tenant_id','store_id','decision_id','decision_version','head_version','subject_kind','subject_id',
      'subject_version','stop_epoch','policy_version','policy_hash','basis_hash','canonical_decision_hash']
    AND (manager_contact_preview->'manager_binding') - ARRAY[
      'tenant_id','store_id','decision_id','decision_version','head_version','subject_kind','subject_id',
      'subject_version','stop_epoch','policy_version','policy_hash','basis_hash','canonical_decision_hash']='{}'::jsonb
    AND manager_contact_preview->'manager_binding'->>'subject_kind'='case'
    AND manager_contact_preview->'manager_binding'->'stop_epoch'='0'::jsonb
    AND (manager_contact_preview->>'private_snapshot_hash') ~ '^[0-9a-f]{64}$'
    AND (manager_contact_preview->>'prepared_at')::timestamptz=created_at
    AND (manager_contact_preview->>'review_expires_at')::timestamptz=execute_before
    AND (manager_contact_preview->'contact'->>'window_end')::timestamptz=execute_before
    AND (
      (manager_contact_preview->'schema_version'='1'::jsonb
        AND manager_contact_preview->'contact'->'followup_count'='0'::jsonb
        AND (manager_contact_preview->'contact') - ARRAY[
          'purpose','recipient_ids','channel','message','window_start','window_end',
          'initial_count','followup_count','sender']='{}'::jsonb)
      OR (manager_contact_preview->'schema_version'='2'::jsonb
        AND (manager_contact_preview->'contact') ? 'followup_at'
        AND (manager_contact_preview->'contact') - ARRAY[
          'purpose','recipient_ids','channel','message','window_start','window_end',
          'initial_count','followup_count','sender','followup_at']='{}'::jsonb
        AND app.valid_reviewed_contact_window(manager_contact_preview->'contact'))
    )) IS TRUE)
);
CREATE TRIGGER manager_vacancy_contact_preparations_append_only
  BEFORE UPDATE OR DELETE ON manager_vacancy_contact_preparations
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();
ALTER TABLE manager_vacancy_contact_preparations ENABLE ROW LEVEL SECURITY;
ALTER TABLE manager_vacancy_contact_preparations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_app_access ON manager_vacancy_contact_preparations FOR ALL TO app
  USING (tenant_id=app.current_tenant_id()) WITH CHECK (tenant_id=app.current_tenant_id());
GRANT SELECT,INSERT ON manager_vacancy_contact_preparations TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON manager_vacancy_contact_preparations FROM app,authenticated;
