-- A private task's original acceptance is resolved only through canonical child witnesses.
CREATE OR REPLACE FUNCTION app.manager_task_origin(
  p_tenant uuid,p_store uuid,p_case uuid,p_actor uuid)
RETURNS TABLE(root_case_id uuid,parent_case_id uuid,snapshot_id uuid,
  source_message_id uuid,expires_at timestamptz)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
  WITH RECURSIVE lineage AS (
    SELECT c.case_id,c.source_type,c.source_ref,
      'infinity'::timestamptz AS retained_until,ARRAY[c.case_id] AS path
    FROM manager_cases c
    WHERE c.tenant_id=p_tenant AND c.store_id=p_store AND c.case_id=p_case
      AND p_tenant=app.current_tenant_id() AND p_actor::text=app.current_actor_id()
      AND app.manager_conversation_member(p_tenant,p_store)
    UNION ALL
    SELECT parent.case_id,parent.source_type,parent.source_ref,
      LEAST(l.retained_until,edge.expires_at),l.path||parent.case_id
    FROM lineage l
    JOIN LATERAL (
      SELECT n.origin_case_id AS parent_case_id,LEAST(n.expires_at,r.expires_at) AS expires_at
      FROM agent_manager_native_rounds r JOIN agent_manager_native_responsibilities n
        ON n.tenant_id=r.tenant_id AND n.responsibility_id=r.responsibility_id
      WHERE r.tenant_id=p_tenant AND r.store_id=p_store AND n.store_id=p_store
        AND r.child_case_id=l.case_id AND l.source_type='manager_native_round'
        AND l.source_ref='native-responsibility-round:'||r.snapshot_id::text||':e'
          ||r.stop_epoch::text||':r'||r.ordinal::text
        AND r.acting_for_actor_id=p_actor AND n.accepted_by=p_actor
        AND r.acting_for_role=app.current_actor_role()
        AND n.acting_for_role=app.current_actor_role()
      UNION ALL
      SELECT d.parent_case_id,d.expires_at FROM agent_manager_derived_tasks d
      WHERE d.tenant_id=p_tenant AND d.store_id=p_store AND d.child_case_id=l.case_id
        AND l.source_type='manager_derived_task' AND l.source_ref='derived-task:'||d.task_id::text
        AND d.acting_for_actor_id=p_actor AND d.acting_for_role=app.current_actor_role()
    ) edge ON true
    JOIN manager_cases parent ON parent.tenant_id=p_tenant AND parent.store_id=p_store
      AND parent.case_id=edge.parent_case_id
    WHERE edge.expires_at>clock_timestamp() AND NOT parent.case_id=ANY(l.path)
  )
  SELECT s.case_id,l.path[2],s.snapshot_id,s.source_message_tombstone_id,
    LEAST(s.expires_at,l.retained_until)
  FROM lineage l JOIN agent_accepted_intent_snapshots s
    ON s.tenant_id=p_tenant AND s.store_id=p_store AND s.case_id=l.case_id
    AND l.source_ref='accepted-intent:'||s.snapshot_id::text
  JOIN agent_accepted_intent_links b ON b.tenant_id=s.tenant_id AND b.case_id=s.case_id
    AND b.snapshot_id=s.snapshot_id AND b.command_receipt_id=s.command_receipt_id
    AND b.producer_run_id=s.producer_run_id
  JOIN agent_intent_commands k ON k.tenant_id=b.tenant_id
    AND k.command_receipt_id=b.command_receipt_id AND k.actor_id=s.accepted_by
    AND k.producer_run_id=s.producer_run_id
  WHERE s.accepted_by=p_actor AND LEAST(s.expires_at,l.retained_until)>clock_timestamp()
$$;
REVOKE ALL ON FUNCTION app.manager_task_origin(uuid,uuid,uuid,uuid) FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.manager_task_origin(uuid,uuid,uuid,uuid) TO app;
