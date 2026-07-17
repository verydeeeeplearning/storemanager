-- PLAN_40 F06 P2-P5: tenant-scoped, ref-only grant preparation room.
-- No raw document, prompt, application body, portal credential, or submit command
-- is persisted here. Deep Agent jobs remain governed by migration 0033.

CREATE TABLE grant_dossier_cases (
  case_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  opportunity_id uuid NOT NULL REFERENCES grants_catalog(id),
  opportunity_version text NOT NULL CHECK (opportunity_version ~ '^[0-9a-f]{64}$'),
  source_ref text NOT NULL CHECK (
    char_length(source_ref) BETWEEN 9 AND 500
    AND source_ref ~ '^https?://[^[:space:]]+$'
  ),
  goal_ref text NOT NULL CHECK (
    char_length(goal_ref) BETWEEN 6 AND 300
    AND goal_ref ~ '^goal:[A-Za-z0-9._:/-]+$'
  ),
  purpose text NOT NULL DEFAULT 'grant_application_preparation'
    CHECK (purpose = 'grant_application_preparation'),
  consent_ref text NOT NULL CHECK (
    char_length(consent_ref) BETWEEN 9 AND 300
    AND consent_ref ~ '^consent:[0-9a-f-]+$'
  ),
  consent_record_id uuid NOT NULL,
  retention_until timestamptz NOT NULL,
  deadline timestamptz NOT NULL,
  state text NOT NULL CHECK (state IN (
    'matched_candidate','facts_needed','dossier_researching','draft_ready',
    'ready_for_user_submission','submitted_manually','supplement_requested',
    'result_recorded','cancelled'
  )),
  deep_agent_job_id uuid NULL,
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  idempotency_key text NOT NULL CHECK (
    char_length(idempotency_key) BETWEEN 1 AND 200
    AND idempotency_key !~ '[[:cntrl:]]'
  ),
  request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  version integer NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  UNIQUE (tenant_id, store_id, case_id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, consent_record_id)
    REFERENCES consent_records(tenant_id, id),
  FOREIGN KEY (tenant_id, deep_agent_job_id)
    REFERENCES deep_agent_jobs(tenant_id, job_id),
  CHECK (updated_at >= created_at),
  CHECK (retention_until > created_at),
  CHECK (deadline > created_at)
);
CREATE INDEX grant_dossier_cases_store_state_idx
  ON grant_dossier_cases (tenant_id, store_id, state, deadline, case_id);

CREATE TABLE grant_dossier_questions (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  field_name text NOT NULL CHECK (field_name IN (
    'biz_type','region','annual_revenue_krw','employee_count'
  )),
  reason_ref text NOT NULL CHECK (
    char_length(reason_ref) BETWEEN 8 AND 300
    AND reason_ref ~ '^reason:[A-Za-z0-9._:/-]+$'
  ),
  expected_schema_ref text NOT NULL CHECK (
    char_length(expected_schema_ref) BETWEEN 18 AND 300
    AND expected_schema_ref ~ '^safe-fact-schema:[A-Za-z0-9._:/-]+$'
  ),
  created_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, case_id, field_name),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES grant_dossier_cases(tenant_id, store_id, case_id)
);

CREATE TABLE grant_dossier_answers (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  field_name text NOT NULL,
  safe_fact_ref text NOT NULL CHECK (
    char_length(safe_fact_ref) BETWEEN 11 AND 500
    AND safe_fact_ref ~ '^safe-fact:[A-Za-z0-9._:/-]+$'
  ),
  source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
  purpose text NOT NULL CHECK (purpose = 'grant_application_preparation'),
  consent_ref text NOT NULL,
  retention_until timestamptz NOT NULL,
  answered_by text NOT NULL CHECK (btrim(answered_by) <> ''),
  answered_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, case_id, field_name),
  FOREIGN KEY (tenant_id, case_id, field_name)
    REFERENCES grant_dossier_questions(tenant_id, case_id, field_name),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES grant_dossier_cases(tenant_id, store_id, case_id)
);

CREATE TABLE grant_dossier_document_candidates (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  document_ref text NOT NULL CHECK (
    char_length(document_ref) BETWEEN 19 AND 500
    AND document_ref ~ '^document:approved:[A-Za-z0-9._:/-]+$'
  ),
  source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
  purpose text NOT NULL CHECK (purpose = 'grant_application_preparation'),
  consent_ref text NOT NULL,
  retention_until timestamptz NOT NULL,
  observed_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, case_id, document_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES grant_dossier_cases(tenant_id, store_id, case_id)
);

CREATE TABLE grant_dossier_document_selections (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  document_ref text NOT NULL,
  selected_by text NOT NULL CHECK (btrim(selected_by) <> ''),
  selected_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, case_id, document_ref),
  FOREIGN KEY (tenant_id, case_id, document_ref)
    REFERENCES grant_dossier_document_candidates(tenant_id, case_id, document_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES grant_dossier_cases(tenant_id, store_id, case_id)
);

CREATE TABLE grant_dossier_artifacts (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  artifact_version integer NOT NULL CHECK (artifact_version > 0),
  content_ref text NOT NULL CHECK (
    char_length(content_ref) BETWEEN 18 AND 500
    AND content_ref ~ '^artifact:dossier:[A-Za-z0-9._:/-]+$'
  ),
  schema_version text NOT NULL CHECK (char_length(schema_version) BETWEEN 1 AND 200),
  field_evidence_map jsonb NOT NULL CHECK (
    jsonb_typeof(field_evidence_map) = 'object'
    AND field_evidence_map <> '{}'::jsonb
  ),
  citations text[] NOT NULL CHECK (
    cardinality(citations) > 0 AND array_position(citations, NULL) IS NULL
  ),
  conflict_refs text[] NOT NULL DEFAULT '{}' CHECK (array_position(conflict_refs, NULL) IS NULL),
  policy_snapshot_ref text NOT NULL CHECK (
    char_length(policy_snapshot_ref) BETWEEN 17 AND 500
    AND policy_snapshot_ref ~ '^policy-snapshot:[A-Za-z0-9._:/-]+$'
  ),
  deep_agent_job_id uuid NOT NULL,
  deep_agent_result_ref text NOT NULL CHECK (
    char_length(deep_agent_result_ref) BETWEEN 9 AND 500
    AND deep_agent_result_ref ~ '^storage:[A-Za-z0-9._:/-]+$'
  ),
  generated_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, case_id, artifact_version),
  UNIQUE (tenant_id, content_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES grant_dossier_cases(tenant_id, store_id, case_id),
  FOREIGN KEY (tenant_id, deep_agent_job_id)
    REFERENCES deep_agent_results(tenant_id, job_id)
);

CREATE TABLE grant_dossier_reviews (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  artifact_version integer NOT NULL,
  decision text NOT NULL CHECK (decision = 'approved_for_manual_submission'),
  review_ref text NOT NULL CHECK (
    char_length(review_ref) BETWEEN 8 AND 500
    AND review_ref ~ '^review:[A-Za-z0-9._:/-]+$'
  ),
  reviewed_by text NOT NULL CHECK (btrim(reviewed_by) <> ''),
  reviewed_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, case_id, review_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES grant_dossier_cases(tenant_id, store_id, case_id),
  FOREIGN KEY (tenant_id, case_id, artifact_version)
    REFERENCES grant_dossier_artifacts(tenant_id, case_id, artifact_version)
);

CREATE TABLE grant_dossier_manual_attestations (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  submitted_by text NOT NULL CHECK (btrim(submitted_by) <> ''),
  submitted_at timestamptz NOT NULL,
  portal text NOT NULL CHECK (char_length(portal) BETWEEN 1 AND 200),
  receipt_or_reference text NOT NULL CHECK (char_length(receipt_or_reference) BETWEEN 1 AND 500),
  attachment_refs text[] NOT NULL DEFAULT '{}' CHECK (array_position(attachment_refs, NULL) IS NULL),
  manual boolean NOT NULL DEFAULT true CHECK (manual),
  PRIMARY KEY (tenant_id, case_id),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES grant_dossier_cases(tenant_id, store_id, case_id)
);

CREATE TABLE grant_dossier_supplements (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  request_ref text NOT NULL CHECK (
    char_length(request_ref) BETWEEN 19 AND 500
    AND request_ref ~ '^manual-supplement:[A-Za-z0-9._:/-]+$'
  ),
  requested_fields text[] NOT NULL DEFAULT '{}' CHECK (array_position(requested_fields, NULL) IS NULL),
  recorded_by text NOT NULL CHECK (btrim(recorded_by) <> ''),
  recorded_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, case_id, request_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES grant_dossier_cases(tenant_id, store_id, case_id),
  CHECK (requested_fields <@ ARRAY[
    'biz_type','region','annual_revenue_krw','employee_count'
  ]::text[])
);

CREATE TABLE grant_dossier_results (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  case_id uuid NOT NULL,
  result_ref text NOT NULL CHECK (
    char_length(result_ref) BETWEEN 14 AND 500
    AND result_ref ~ '^grant-result:[A-Za-z0-9._:/-]+$'
  ),
  outcome text NOT NULL CHECK (outcome IN ('awarded','rejected','withdrawn','unknown')),
  source_basis text NOT NULL CHECK (source_basis IN ('manual_attestation','provider_receipt')),
  provider_receipt_ref text NULL CHECK (
    provider_receipt_ref IS NULL OR (
      char_length(provider_receipt_ref) BETWEEN 9 AND 500
      AND provider_receipt_ref ~ '^receipt:[A-Za-z0-9._:/-]+$'
    )
  ),
  recorded_by text NOT NULL CHECK (btrim(recorded_by) <> ''),
  recorded_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, case_id),
  UNIQUE (tenant_id, result_ref),
  FOREIGN KEY (tenant_id, store_id, case_id)
    REFERENCES grant_dossier_cases(tenant_id, store_id, case_id),
  CHECK ((source_basis = 'provider_receipt') = (provider_receipt_ref IS NOT NULL))
);

CREATE OR REPLACE FUNCTION app.validate_grant_dossier_case_insert()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
     OR NEW.created_by IS DISTINCT FROM app.current_actor_id()
     OR app.current_actor_role() NOT IN ('owner','hq_admin','store_manager')
     OR NOT EXISTS (
       SELECT 1 FROM tenant_memberships m
       WHERE m.tenant_id=NEW.tenant_id AND m.user_id=app.current_actor_id()
         AND m.role=app.current_actor_role() AND m.status='active'
         AND (m.store_id=NEW.store_id OR (m.store_id IS NULL AND m.role='hq_admin'))
     )
     OR NOT EXISTS (
       SELECT 1 FROM grants_catalog g
       WHERE g.id=NEW.opportunity_id
         AND (g.tenant_id IS NULL OR g.tenant_id=NEW.tenant_id)
     )
     OR NOT EXISTS (
       SELECT 1 FROM consent_records c
       WHERE c.tenant_id=NEW.tenant_id AND c.id=NEW.consent_record_id
         AND 'consent:' || c.id::text=NEW.consent_ref
         AND c.subject_id=app.current_actor_id()
         AND c.purpose=NEW.purpose AND c.channel='product' AND c.status='granted'
     )
  THEN
    RAISE EXCEPTION 'grant dossier requires scoped membership, official source, and active purpose consent'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER validate_grant_dossier_case_insert
  BEFORE INSERT ON grant_dossier_cases
  FOR EACH ROW EXECUTE FUNCTION app.validate_grant_dossier_case_insert();

CREATE OR REPLACE FUNCTION app.restrict_grant_dossier_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF ROW(
    NEW.case_id,NEW.tenant_id,NEW.store_id,NEW.opportunity_id,
    NEW.opportunity_version,NEW.source_ref,NEW.goal_ref,NEW.purpose,
    NEW.consent_ref,NEW.consent_record_id,NEW.retention_until,NEW.deadline,
    NEW.created_by,NEW.idempotency_key,NEW.request_hash,NEW.created_at
  ) IS DISTINCT FROM ROW(
    OLD.case_id,OLD.tenant_id,OLD.store_id,OLD.opportunity_id,
    OLD.opportunity_version,OLD.source_ref,OLD.goal_ref,OLD.purpose,
    OLD.consent_ref,OLD.consent_record_id,OLD.retention_until,OLD.deadline,
    OLD.created_by,OLD.idempotency_key,OLD.request_hash,OLD.created_at
  ) OR NEW.version <> OLD.version + 1 OR NEW.updated_at < OLD.updated_at THEN
    RAISE EXCEPTION 'grant dossier identity is immutable and updates require version CAS'
      USING ERRCODE='40001';
  END IF;
  IF OLD.state IN ('result_recorded','cancelled') THEN
    RAISE EXCEPTION 'terminal grant dossier is immutable' USING ERRCODE='42501';
  END IF;
  IF NOT (
    NEW.state=OLD.state
    OR (OLD.state='facts_needed' AND NEW.state IN ('matched_candidate','cancelled'))
    OR (OLD.state='matched_candidate' AND NEW.state IN ('dossier_researching','cancelled'))
    OR (OLD.state='dossier_researching' AND NEW.state IN ('draft_ready','cancelled'))
    OR (OLD.state='draft_ready' AND NEW.state IN ('ready_for_user_submission','cancelled'))
    OR (OLD.state='ready_for_user_submission' AND NEW.state IN ('submitted_manually','cancelled'))
    OR (OLD.state='submitted_manually' AND NEW.state IN ('supplement_requested','result_recorded'))
    OR (OLD.state='supplement_requested' AND NEW.state IN ('matched_candidate','result_recorded','cancelled'))
  ) THEN
    RAISE EXCEPTION 'invalid grant dossier transition' USING ERRCODE='23514';
  END IF;
  IF NEW.state='dossier_researching' AND (
    NEW.deep_agent_job_id IS NULL OR NOT EXISTS (
      SELECT 1 FROM deep_agent_jobs j
      WHERE j.tenant_id=NEW.tenant_id AND j.job_id=NEW.deep_agent_job_id
        AND j.capability='mon03' AND j.job_kind='mon03_grant_dossier'
    )
  ) THEN
    RAISE EXCEPTION 'dossier research requires a linked MON-03 job' USING ERRCODE='23514';
  END IF;
  IF NEW.deep_agent_job_id IS DISTINCT FROM OLD.deep_agent_job_id
     AND NEW.state <> 'dossier_researching' THEN
    RAISE EXCEPTION 'Deep Agent job may only be linked at research transition'
      USING ERRCODE='42501';
  END IF;
  IF NEW.deep_agent_job_id IS DISTINCT FROM OLD.deep_agent_job_id
     AND OLD.deep_agent_job_id IS NOT NULL THEN
    RAISE EXCEPTION 'linked Deep Agent job is immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.state='matched_candidate' AND OLD.state IN ('facts_needed','supplement_requested')
     AND EXISTS (
       SELECT 1 FROM grant_dossier_questions q
       WHERE q.tenant_id=NEW.tenant_id AND q.case_id=NEW.case_id
         AND NOT EXISTS (
           SELECT 1 FROM grant_dossier_answers a
           WHERE a.tenant_id=q.tenant_id AND a.case_id=q.case_id
             AND a.field_name=q.field_name
         )
     ) THEN
    RAISE EXCEPTION 'unanswered dossier questions block research readiness'
      USING ERRCODE='23514';
  END IF;
  IF NEW.state='draft_ready' AND NOT EXISTS (
    SELECT 1 FROM grant_dossier_artifacts a
    WHERE a.tenant_id=NEW.tenant_id AND a.case_id=NEW.case_id
  ) THEN
    RAISE EXCEPTION 'draft state requires a durable artifact' USING ERRCODE='23514';
  END IF;
  IF NEW.state='ready_for_user_submission' AND NOT EXISTS (
    SELECT 1 FROM grant_dossier_reviews r
    WHERE r.tenant_id=NEW.tenant_id AND r.case_id=NEW.case_id
      AND r.decision='approved_for_manual_submission'
  ) THEN
    RAISE EXCEPTION 'manual-submission readiness requires human review' USING ERRCODE='23514';
  END IF;
  IF NEW.state='submitted_manually' AND NOT EXISTS (
    SELECT 1 FROM grant_dossier_manual_attestations a
    WHERE a.tenant_id=NEW.tenant_id AND a.case_id=NEW.case_id AND a.manual
  ) THEN
    RAISE EXCEPTION 'submitted state requires manual attestation' USING ERRCODE='23514';
  END IF;
  IF NEW.state='supplement_requested' AND NOT EXISTS (
    SELECT 1 FROM grant_dossier_supplements s
    WHERE s.tenant_id=NEW.tenant_id AND s.case_id=NEW.case_id
  ) THEN
    RAISE EXCEPTION 'supplement state requires append-only evidence' USING ERRCODE='23514';
  END IF;
  IF NEW.state='result_recorded' AND NOT EXISTS (
    SELECT 1 FROM grant_dossier_results r
    WHERE r.tenant_id=NEW.tenant_id AND r.case_id=NEW.case_id
  ) THEN
    RAISE EXCEPTION 'result state requires append-only evidence' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;
CREATE TRIGGER restrict_grant_dossier_update
  BEFORE UPDATE ON grant_dossier_cases
  FOR EACH ROW EXECUTE FUNCTION app.restrict_grant_dossier_update();

CREATE OR REPLACE FUNCTION app.validate_grant_dossier_evidence_insert()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  c grant_dossier_cases%ROWTYPE;
  evidence jsonb;
BEGIN
  evidence := to_jsonb(NEW);
  SELECT * INTO c FROM grant_dossier_cases
    WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id FOR SHARE;
  IF c.case_id IS NULL OR NEW.store_id IS DISTINCT FROM c.store_id THEN
    RAISE EXCEPTION 'dossier evidence is outside its case scope' USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME IN ('grant_dossier_answers','grant_dossier_document_selections')
     AND (
       c.retention_until <= now() OR c.purpose <> 'grant_application_preparation'
       OR NOT EXISTS (
         SELECT 1 FROM consent_records consent
         WHERE consent.tenant_id=c.tenant_id AND consent.id=c.consent_record_id
           AND consent.purpose=c.purpose AND consent.channel='product'
           AND consent.status='granted'
       )
     ) THEN
    RAISE EXCEPTION 'dossier purpose or retention gate denied evidence use' USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='grant_dossier_answers' AND (
    (evidence ->> 'purpose') IS DISTINCT FROM c.purpose
    OR (evidence ->> 'consent_ref') IS DISTINCT FROM c.consent_ref
    OR (evidence ->> 'retention_until')::timestamptz IS DISTINCT FROM c.retention_until
    OR (evidence ->> 'answered_by') IS DISTINCT FROM app.current_actor_id()
  ) THEN
    RAISE EXCEPTION 'safe fact changed its purpose, consent, retention, or actor'
      USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='grant_dossier_document_selections' AND (
    (evidence ->> 'selected_by') IS DISTINCT FROM app.current_actor_id()
    OR NOT EXISTS (
      SELECT 1 FROM grant_dossier_document_candidates d
      WHERE d.tenant_id=NEW.tenant_id AND d.case_id=NEW.case_id
        AND d.document_ref=(evidence ->> 'document_ref') AND d.purpose=c.purpose
        AND d.consent_ref=c.consent_ref AND d.retention_until > now()
    )
  ) THEN
    RAISE EXCEPTION 'document selection failed purpose, consent, or retention gate'
      USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='grant_dossier_document_candidates' AND (
    (evidence ->> 'purpose') IS DISTINCT FROM c.purpose
    OR (evidence ->> 'consent_ref') IS DISTINCT FROM c.consent_ref
    OR (evidence ->> 'retention_until')::timestamptz IS DISTINCT FROM c.retention_until
  ) THEN
    RAISE EXCEPTION 'document candidate changed its purpose, consent, or retention'
      USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='grant_dossier_artifacts' AND (
    c.state NOT IN ('dossier_researching','draft_ready')
    OR (evidence ->> 'deep_agent_job_id')::uuid IS DISTINCT FROM c.deep_agent_job_id
    OR NOT EXISTS (
      SELECT 1 FROM deep_agent_results r
      WHERE r.tenant_id=NEW.tenant_id
        AND r.job_id=(evidence ->> 'deep_agent_job_id')::uuid
        AND r.result_ref=(evidence ->> 'deep_agent_result_ref')
    )
    OR EXISTS (
      SELECT 1 FROM jsonb_each_text(evidence -> 'field_evidence_map') field_evidence
      WHERE field_evidence.value !~ '^(safe-fact|document:approved):[A-Za-z0-9._:/-]+$'
    )
    OR EXISTS (
      SELECT 1 FROM jsonb_array_elements_text(evidence -> 'citations') citation
      WHERE citation !~ '^https?://[^[:space:]]+$'
    )
    OR EXISTS (
      SELECT 1 FROM jsonb_array_elements_text(evidence -> 'conflict_refs') conflict_ref
      WHERE conflict_ref !~ '^conflict:[A-Za-z0-9._:/-]+$'
    )
  ) THEN
    RAISE EXCEPTION 'artifact is not bound to the case Deep Agent result'
      USING ERRCODE='23514';
  END IF;
  IF TG_TABLE_NAME='grant_dossier_reviews' AND (
    c.state <> 'draft_ready'
    OR (evidence ->> 'reviewed_by') IS DISTINCT FROM app.current_actor_id()
  ) THEN
    RAISE EXCEPTION 'dossier review requires its verified human actor'
      USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='grant_dossier_manual_attestations' AND (
    c.state <> 'ready_for_user_submission'
    OR (evidence ->> 'submitted_by') IS DISTINCT FROM app.current_actor_id()
    OR (evidence ->> 'submitted_at')::timestamptz > c.deadline
    OR EXISTS (
      SELECT 1 FROM jsonb_array_elements_text(evidence -> 'attachment_refs') attachment_ref
      WHERE attachment_ref !~ '^document:approved:[A-Za-z0-9._:/-]+$'
         OR NOT EXISTS (
           SELECT 1 FROM grant_dossier_document_selections selected
           WHERE selected.tenant_id=NEW.tenant_id AND selected.case_id=NEW.case_id
             AND selected.document_ref=attachment_ref
         )
    )
  ) THEN
    RAISE EXCEPTION 'manual submission attestation is outside its reviewed boundary'
      USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='grant_dossier_supplements' AND (
    c.state <> 'submitted_manually'
    OR (evidence ->> 'recorded_by') IS DISTINCT FROM app.current_actor_id()
  ) THEN
    RAISE EXCEPTION 'supplement record requires a manual submission and verified actor'
      USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='grant_dossier_results' AND (
    c.state NOT IN ('submitted_manually','supplement_requested')
    OR (evidence ->> 'recorded_by') IS DISTINCT FROM app.current_actor_id()
  ) THEN
    RAISE EXCEPTION 'grant result requires a manual submission and verified actor'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'grant_dossier_answers','grant_dossier_document_candidates',
    'grant_dossier_document_selections',
    'grant_dossier_artifacts','grant_dossier_reviews',
    'grant_dossier_manual_attestations','grant_dossier_supplements',
    'grant_dossier_results'
  ] LOOP
    EXECUTE format(
      'CREATE TRIGGER validate_grant_dossier_evidence_insert '
      'BEFORE INSERT ON %I FOR EACH ROW '
      'EXECUTE FUNCTION app.validate_grant_dossier_evidence_insert()', t
    );
  END LOOP;
END
$$;

CREATE OR REPLACE FUNCTION app.reject_grant_dossier_evidence_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'grant dossier evidence is append-only' USING ERRCODE='42501';
END
$$;

CREATE TRIGGER grant_dossier_case_no_delete
  BEFORE DELETE ON grant_dossier_cases
  FOR EACH ROW EXECUTE FUNCTION app.reject_grant_dossier_evidence_mutation();

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'grant_dossier_questions','grant_dossier_answers',
    'grant_dossier_document_candidates','grant_dossier_document_selections',
    'grant_dossier_artifacts','grant_dossier_reviews',
    'grant_dossier_manual_attestations','grant_dossier_supplements',
    'grant_dossier_results'
  ] LOOP
    EXECUTE format(
      'CREATE TRIGGER grant_dossier_evidence_append_only '
      'BEFORE UPDATE OR DELETE ON %I FOR EACH ROW '
      'EXECUTE FUNCTION app.reject_grant_dossier_evidence_mutation()', t
    );
  END LOOP;
END
$$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'grant_dossier_cases','grant_dossier_questions','grant_dossier_answers',
    'grant_dossier_document_candidates','grant_dossier_document_selections',
    'grant_dossier_artifacts','grant_dossier_reviews',
    'grant_dossier_manual_attestations','grant_dossier_supplements',
    'grant_dossier_results'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id=app.current_tenant_id()) '
      'WITH CHECK (tenant_id=app.current_tenant_id())', t
    );
  END LOOP;
END
$$;

GRANT SELECT,INSERT,UPDATE ON grant_dossier_cases TO app;
GRANT SELECT,INSERT ON grant_dossier_questions,grant_dossier_answers,
  grant_dossier_document_candidates,grant_dossier_document_selections,
  grant_dossier_artifacts,grant_dossier_reviews,
  grant_dossier_manual_attestations,grant_dossier_supplements,
  grant_dossier_results TO app;
REVOKE DELETE,TRUNCATE ON grant_dossier_cases,grant_dossier_questions,
  grant_dossier_answers,grant_dossier_document_candidates,
  grant_dossier_document_selections,grant_dossier_artifacts,
  grant_dossier_reviews,grant_dossier_manual_attestations,
  grant_dossier_supplements,grant_dossier_results FROM app;
REVOKE UPDATE ON grant_dossier_questions,grant_dossier_answers,
  grant_dossier_document_candidates,grant_dossier_document_selections,
  grant_dossier_artifacts,grant_dossier_reviews,
  grant_dossier_manual_attestations,grant_dossier_supplements,
  grant_dossier_results FROM app;
REVOKE ALL ON FUNCTION app.validate_grant_dossier_case_insert() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.restrict_grant_dossier_update() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.validate_grant_dossier_evidence_insert() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.reject_grant_dossier_evidence_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_grant_dossier_case_insert(),
  app.restrict_grant_dossier_update(),
  app.validate_grant_dossier_evidence_insert(),
  app.reject_grant_dossier_evidence_mutation() TO app;
