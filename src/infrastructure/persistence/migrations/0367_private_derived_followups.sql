-- Worker discovery returns identity metadata only. Admission revalidates the private objective,
-- current delegation, exact Case, committed followup and live claim in the existing source path.
CREATE OR REPLACE FUNCTION app.manager_derived_task_target(p_tenant uuid,p_case uuid)
RETURNS TABLE(accepted_by uuid,acting_for_role text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'derived discovery is tenant-worker metadata only' USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT d.acting_for_actor_id,d.acting_for_role
  FROM agent_manager_derived_tasks d JOIN manager_cases c
    ON c.tenant_id=d.tenant_id AND c.case_id=d.child_case_id AND c.store_id=d.store_id
  WHERE d.tenant_id=p_tenant AND d.child_case_id=p_case AND d.expires_at>clock_timestamp()
    AND c.owner_kind='agent' AND c.source_type='manager_derived_task'
    AND c.source_ref='derived-task:'||d.task_id::text
    AND EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=d.tenant_id
      AND m.user_id=d.acting_for_actor_id::text AND m.role=d.acting_for_role AND m.status='active'
      AND (m.role IN ('owner','hq_admin') OR m.store_id=d.store_id));
END $$;

-- Initial child creation uses its parent run; a followup must commit its own claim link.
DO $$
DECLARE installed text; anchor text := 'IF NOT EXISTS(';
BEGIN
  SELECT pg_get_functiondef('app.require_derived_wake_bundle()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'derived followup differs from the installed atomic bundle';
  END IF;
  EXECUTE replace(installed,anchor,$guard$
    IF NEW.occurrence_key<>'once' AND NOT EXISTS(
      SELECT 1 FROM agent_wakeup_claims k WHERE k.tenant_id=NEW.tenant_id
        AND NEW.occurrence_key='followup:'||k.commitment_id::text
        AND k.run_id=NEW.run_id AND k.status IN ('linked','done')) THEN
      RAISE EXCEPTION 'derived followup requires its atomic claim link' USING ERRCODE='23503';
    END IF;
    IF NOT EXISTS(
  $guard$);
END $$;
REVOKE ALL ON FUNCTION app.manager_derived_task_target(uuid,uuid) FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.manager_derived_task_target(uuid,uuid) TO app;

DO $$
DECLARE installed text;
  anchor text := 'AND task.feature_id=''F07'' AND task.inventory_demand_id IS NOT NULL';
BEGIN
  SELECT pg_get_functiondef('app.require_derived_task_wakeup()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'private derived followup differs from the installed source contract';
  END IF;
  EXECUTE replace(installed,anchor,$guard$
    AND ((task.feature_id='F07' AND task.inventory_demand_id IS NOT NULL) OR EXISTS(
      SELECT 1 FROM app.manager_task_origin(NEW.tenant_id,NEW.store_id,NEW.subject_id,
        NEW.acting_for_actor_id)))
    AND EXISTS(SELECT 1 FROM agent_wakeup_claims k WHERE k.tenant_id=p.tenant_id
      AND k.commitment_id=p.commitment_id AND k.status='claimed'
      AND k.lease_until>clock_timestamp())
  $guard$);
END $$;
