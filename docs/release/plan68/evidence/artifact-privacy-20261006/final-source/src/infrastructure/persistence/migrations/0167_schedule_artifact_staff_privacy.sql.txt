-- PLAN68 K15: private F03 evidence stays with managers; staff receive own projections.
-- Existing data/append-only contracts are preserved. No new role or human authority.
CREATE OR REPLACE FUNCTION app.schedule_current_employee(p_tenant uuid, p_store uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT p_tenant=app.current_tenant_id() AND app.current_actor_role()='staff'
    AND EXISTS (SELECT 1 FROM public.tenant_memberships member JOIN public.staff employee
      ON employee.tenant_id=member.tenant_id AND employee.staff_id=member.user_id
      WHERE member.tenant_id=p_tenant AND member.store_id=p_store
        AND member.user_id=app.current_actor_id() AND member.role='staff'
        AND member.status='active' AND employee.employment_status='employed');
$$;
CREATE OR REPLACE FUNCTION app.schedule_current_manager(p_tenant uuid, p_store uuid, p_write boolean)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT p_tenant=app.current_tenant_id() AND EXISTS (
    SELECT 1 FROM public.tenant_memberships member WHERE member.tenant_id=p_tenant
      AND member.user_id=app.current_actor_id() AND member.role=app.current_actor_role()
      AND member.status='active' AND (
        (member.role IN ('owner','hq_admin') AND (member.store_id IS NULL OR member.store_id=p_store))
        OR (member.role='store_manager' AND member.store_id=p_store)
        OR (NOT p_write AND member.role='auditor' AND member.store_id=p_store)));
$$;
REVOKE ALL ON FUNCTION app.schedule_current_employee(uuid,uuid),
  app.schedule_current_manager(uuid,uuid,boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.schedule_current_employee(uuid,uuid),
  app.schedule_current_manager(uuid,uuid,boolean) TO app,authenticated;

-- RESTRICTIVE is ANDed with the original tenant/self policies: permissive policy
-- additions cannot reopen private snapshots, contact previews, or reviewer reasons.
CREATE POLICY schedule_artifact_private_read ON schedule_vacancy_artifacts
AS RESTRICTIVE FOR SELECT TO app,authenticated USING (
  tenant_id=app.current_tenant_id() AND (
    (current_user='app' AND app.current_actor_id() IS NULL AND app.current_actor_role() IS NULL)
    OR app.schedule_current_manager(tenant_id,store_id,false)
    OR (app.schedule_current_employee(tenant_id,store_id)
      AND subject_staff_id=app.current_actor_id()
      AND artifact_kind IN ('candidate_response','withdrawal','employee_objection'))));
CREATE POLICY schedule_artifact_private_insert ON schedule_vacancy_artifacts
AS RESTRICTIVE FOR INSERT TO app,authenticated WITH CHECK (
  tenant_id=app.current_tenant_id() AND (
    (current_user='app' AND app.current_actor_id() IS NULL AND app.current_actor_role() IS NULL)
    OR app.schedule_current_manager(tenant_id,store_id,true)
    OR (app.schedule_current_employee(tenant_id,store_id)
      AND subject_staff_id=app.current_actor_id() AND actor_id=app.current_actor_id()
      AND actor_role='staff' AND approval_contract='NONE'
      AND artifact_kind IN ('candidate_response','withdrawal','employee_objection'))));

CREATE OR REPLACE FUNCTION app.schedule_vacancy_own_candidate(p_tenant uuid, p_vacancy uuid)
RETURNS TABLE(snapshot_id uuid,candidate_eligible boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
  WITH latest AS (
    SELECT artifact.id,artifact.payload FROM public.schedule_vacancy_artifacts artifact
    JOIN public.schedule_vacancies vacancy ON vacancy.tenant_id=artifact.tenant_id
      AND vacancy.id=artifact.vacancy_id AND vacancy.store_id=artifact.store_id
    WHERE artifact.tenant_id=p_tenant AND artifact.vacancy_id=p_vacancy
      AND artifact.artifact_kind='candidate_snapshot'
      AND app.schedule_current_employee(vacancy.tenant_id,vacancy.store_id)
    ORDER BY artifact.created_at DESC,artifact.id DESC LIMIT 1)
  SELECT latest.id,COALESCE(candidate.item->'eligible'='true'::jsonb,false)
  FROM latest CROSS JOIN LATERAL jsonb_array_elements(
    CASE WHEN jsonb_typeof(latest.payload->'candidates')='array'
      THEN latest.payload->'candidates' ELSE '[]'::jsonb END) AS candidate(item)
  WHERE candidate.item->>'staff_id'=app.current_actor_id() LIMIT 1;
$$;
CREATE OR REPLACE FUNCTION app.schedule_vacancy_own_reviews(p_tenant uuid, p_vacancy uuid)
RETURNS TABLE(id uuid,payload jsonb,created_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT review.id,jsonb_build_object('objection_id',review.payload->>'objection_id',
      'outcome',review.payload->>'outcome'),review.created_at
  FROM public.schedule_vacancy_artifacts review JOIN public.schedule_vacancies vacancy
    ON vacancy.tenant_id=review.tenant_id AND vacancy.id=review.vacancy_id
      AND vacancy.store_id=review.store_id
  JOIN public.schedule_vacancy_artifacts objection
    ON objection.tenant_id=review.tenant_id AND objection.store_id=review.store_id
      AND objection.vacancy_id=review.vacancy_id
      AND objection.id::text=review.payload->>'objection_id'
      AND objection.artifact_kind='employee_objection'
      AND objection.subject_staff_id=app.current_actor_id()
  WHERE review.tenant_id=p_tenant AND review.vacancy_id=p_vacancy
    AND review.artifact_kind='fairness_review' AND review.subject_staff_id=app.current_actor_id()
    AND review.payload->>'outcome' IN ('confirmed_fair','adjustment_required')
    AND app.schedule_current_employee(vacancy.tenant_id,vacancy.store_id)
  ORDER BY review.created_at,review.id;
$$;
REVOKE ALL ON FUNCTION app.schedule_vacancy_own_candidate(uuid,uuid),
  app.schedule_vacancy_own_reviews(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.schedule_vacancy_own_candidate(uuid,uuid),
  app.schedule_vacancy_own_reviews(uuid,uuid) TO app,authenticated;
COMMENT ON FUNCTION app.schedule_vacancy_own_candidate(uuid,uuid) IS
  'Current employee own candidate existence and eligibility only; no ranking, hash, watermark, private payload';
COMMENT ON FUNCTION app.schedule_vacancy_own_reviews(uuid,uuid) IS
  'Current employee own objection review outcome only; no reviewer identity or reasoning';
