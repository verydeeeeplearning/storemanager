-- PLAN68 K07: exact own vacancy reply -> already reviewed F03 contact source Case.
-- No new human grant, effect or free-form manager input; finance routing stays separate.
CREATE OR REPLACE FUNCTION app.manager_schedule_reply_targets(
  p_tenant uuid, p_store uuid, p_reply uuid)
RETURNS TABLE(case_id uuid, intent_id uuid, store_id uuid, business_date date, lifecycle text,
  owner_kind text, version integer, active_commitment_id uuid, round_state text)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
#variable_conflict use_column
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id()
      OR app.current_actor_id() IS NOT NULL OR app.current_actor_role() IS NOT NULL THEN
    RAISE EXCEPTION 'staff source targets are for the tenant inbox worker only'
      USING ERRCODE='42501';
  END IF;
  RETURN QUERY
  WITH reply AS (
    SELECT a.vacancy_id,a.subject_staff_id,v.shift_start_at,
      timezone('Asia/Seoul',v.shift_start_at)::date AS day
    FROM public.schedule_vacancy_artifacts a
    JOIN public.schedule_vacancies v ON v.tenant_id=a.tenant_id AND v.id=a.vacancy_id
      AND v.store_id=a.store_id
    WHERE a.tenant_id=p_tenant AND a.store_id=p_store AND a.id=p_reply
      AND a.artifact_kind IN ('candidate_response','withdrawal','employee_objection')
      AND a.actor_role='staff' AND a.actor_id=a.subject_staff_id
  ), accepted AS (
    SELECT DISTINCT c.case_id,s.intent_id,c.store_id,r.day,c.lifecycle,c.owner_kind,c.version
    FROM reply r JOIN public.manager_vacancy_contact_preparations p
      ON p.tenant_id=p_tenant AND p.store_id=p_store AND p.vacancy_id=r.vacancy_id
      AND (p.manager_contact_preview->'contact'->'recipient_ids') ? r.subject_staff_id
    JOIN public.schedule_cycles cycle ON cycle.tenant_id=p.tenant_id
      AND cycle.id=p.cycle_id AND cycle.store_id=p.store_id
      AND cycle.status<>'cancelled'
      AND timezone(cycle.timezone,r.shift_start_at)::date BETWEEN cycle.week_start AND cycle.week_start+6
    JOIN public.manager_cases c ON c.tenant_id=p.tenant_id AND c.case_id=p.case_id
      AND c.store_id=p.store_id AND c.feature_id='F03' AND c.primary_capability_id='peo01'
      AND c.source_type='manager_intent' AND c.lifecycle NOT IN ('resolved','cancelled','failed')
    JOIN public.agent_accepted_intent_snapshots s ON s.tenant_id=c.tenant_id
      AND s.case_id=c.case_id AND s.store_id=c.store_id
      AND c.source_ref='accepted-intent:'||s.snapshot_id::text
      AND s.expires_at>statement_timestamp()
    JOIN LATERAL (
      -- Recheck reads the acceptor's original evidence period. A later contact
      -- preparation must not silently move that work into another weekly cycle.
      SELECT min(e.payload->>'business_date')::date AS day
      FROM jsonb_array_elements(s.payload->'reviewed_payload'->'basis') basis
      LEFT JOIN public.agent_manager_work_evidence e ON e.tenant_id=p_tenant
        AND e.evidence_id::text=substr(basis->>'evidence_ref',length('manager-work-evidence:')+1)
        AND e.evidence_version=(basis->>'version')::integer
        AND e.owner_actor_id=s.accepted_by AND e.expires_at>statement_timestamp()
      WHERE starts_with(basis->>'evidence_ref','manager-work-evidence:')
      HAVING bool_and(e.payload->>'business_date' IS NOT NULL)
        AND count(DISTINCT e.payload->>'business_date')=1
    ) evidence ON evidence.day BETWEEN cycle.week_start AND cycle.week_start+6
  )
  SELECT a.case_id,a.intent_id,a.store_id,a.day,a.lifecycle,a.owner_kind,a.version,
    w.commitment_id,
    CASE
      WHEN k.status='attention' THEN 'attention'
      WHEN k.status='claimed' THEN 'in_progress'
      WHEN k.status='linked' AND NOT EXISTS(SELECT 1 FROM public.graph_runs g
          WHERE g.tenant_id=k.tenant_id AND g.run_id=k.run_id
            AND g.status IN ('completed','failed','timed_out','budget_exhausted','cancelled',
              'approval_rejected','policy_denied','model_blocked','policy_drift'))
        THEN 'in_progress'
      WHEN k.status='linked' THEN 'attention'
      ELSE 'none'
    END
  FROM accepted a LEFT JOIN public.agent_wakeup_commitments w
    ON w.tenant_id=p_tenant AND w.subject_kind='manager_case' AND w.subject_id=a.case_id
      AND w.purpose='case_monitoring_recheck' AND w.status='active'
  LEFT JOIN public.agent_wakeup_claims k ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id
  ORDER BY a.case_id;
END $$;
REVOKE ALL ON FUNCTION app.manager_schedule_reply_targets(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_schedule_reply_targets(uuid,uuid,uuid) TO app;
COMMENT ON FUNCTION app.manager_schedule_reply_targets(uuid,uuid,uuid) IS
  'K07 tenant worker only: exact own reply and prepared recipient -> accepted F03 Case metadata; no private body';
