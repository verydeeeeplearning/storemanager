-- F031: manual-submission readiness needs a human review of the NEWEST artifact.
--
-- 0060 allowed ready_for_user_submission once any approved review row existed for the case. After
-- a supplement request produced a newer artifact, a review of the older artifact still passed, so
-- a writer other than the application path could mark a never-reviewed dossier ready. The guard
-- now compares the review with the latest artifact version. Only that one condition changes.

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
      AND r.artifact_version=(
        SELECT max(a.artifact_version) FROM grant_dossier_artifacts a
        WHERE a.tenant_id=NEW.tenant_id AND a.case_id=NEW.case_id
      )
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
