-- Studio-only discovery and liveness; no ordinary manager work is admitted here.
CREATE TABLE store_workflow_worker_health (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  workflow_ids uuid[],
  running boolean NOT NULL,
  last_poll_at timestamptz NOT NULL,
  last_success_at timestamptz,
  last_error text CHECK(last_error IS NULL OR last_error ~ '^[A-Za-z_][A-Za-z0-9_]{0,99}$'),
  PRIMARY KEY(tenant_id,store_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id)
);
ALTER TABLE store_workflow_worker_health ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_workflow_worker_health FORCE ROW LEVEL SECURITY;
REVOKE ALL ON store_workflow_worker_health FROM PUBLIC,app,authenticated;
GRANT SELECT ON store_workflow_worker_health TO app;
CREATE POLICY workflow_worker_current_scope ON store_workflow_worker_health FOR SELECT TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id));

CREATE OR REPLACE FUNCTION app.record_store_workflow_worker(
  p_tenant uuid,p_stores uuid[],p_workflows uuid[],p_running boolean,p_success boolean,p_error text
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF cardinality(p_stores) NOT BETWEEN 1 AND 100 OR p_running IS NULL OR p_success IS NULL
    OR array_position(p_stores,NULL) IS NOT NULL THEN
    RAISE EXCEPTION 'invalid workflow worker scope' USING ERRCODE='22023';
  END IF;
  INSERT INTO store_workflow_worker_health AS h
    (tenant_id,store_id,workflow_ids,running,last_poll_at,last_success_at,last_error)
  SELECT p_tenant,s,p_workflows,p_running,clock_timestamp(),
    CASE WHEN p_success THEN clock_timestamp() END,p_error FROM unnest(p_stores) s
  ON CONFLICT(tenant_id,store_id) DO UPDATE SET workflow_ids=EXCLUDED.workflow_ids,
    running=EXCLUDED.running,last_poll_at=EXCLUDED.last_poll_at,
    last_success_at=coalesce(EXCLUDED.last_success_at,h.last_success_at),last_error=EXCLUDED.last_error;
END $$;
REVOKE ALL ON FUNCTION app.record_store_workflow_worker(uuid,uuid[],uuid[],boolean,boolean,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.record_store_workflow_worker(uuid,uuid[],uuid[],boolean,boolean,text)
  TO manager_message_maintenance;

CREATE OR REPLACE FUNCTION app.due_store_workflow_messages(p_tenant uuid,p_stores uuid[],p_workflows uuid[],p_limit integer)
RETURNS TABLE(message_id uuid,owner_actor_id uuid,owner_role text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT p.message_id,c.owner_actor_id,coalesce(w.acting_for_role,current_member.role,'owner')
  FROM agent_message_processing p
  JOIN agent_conversation_messages m ON m.tenant_id=p.tenant_id AND m.message_id=p.message_id
  JOIN agent_conversations c ON c.tenant_id=p.tenant_id AND c.conversation_id=p.conversation_id
  LEFT JOIN agent_manager_wakeups w ON w.tenant_id=p.tenant_id AND w.message_id=p.message_id
  LEFT JOIN LATERAL(SELECT tm.role FROM tenant_memberships tm
    WHERE tm.tenant_id=p_tenant AND tm.user_id=c.owner_actor_id::text AND tm.status='active'
      AND tm.role IN ('owner','hq_admin','store_manager')
    ORDER BY CASE tm.role WHEN 'owner' THEN 0 WHEN 'hq_admin' THEN 1 ELSE 2 END LIMIT 1
  ) current_member ON true
  WHERE p.tenant_id=p_tenant AND m.selected_store_id=ANY(p_stores)
    AND m.selected_workflow_id IS NOT NULL AND m.target_case_id IS NULL
    AND (p_workflows IS NULL OR m.selected_workflow_id=ANY(p_workflows))
    AND p.status IN ('pending','processing')
    AND (p.status='processing' OR p.available_at<=statement_timestamp())
  ORDER BY p.available_at,p.message_id LIMIT least(greatest(p_limit,1),100)
$$;
REVOKE ALL ON FUNCTION app.due_store_workflow_messages(uuid,uuid[],uuid[],integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.due_store_workflow_messages(uuid,uuid[],uuid[],integer)
  TO manager_message_maintenance;

CREATE OR REPLACE FUNCTION app.store_workflow_worker_runs(p_tenant uuid,p_stores uuid[],p_workflows uuid[])
RETURNS TABLE(run_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT g.run_id FROM graph_runs g
  JOIN agent_manager_wakeups w ON w.tenant_id=g.tenant_id AND w.run_id=g.run_id
  JOIN agent_conversation_messages m ON m.tenant_id=w.tenant_id AND m.message_id=w.message_id
  WHERE g.tenant_id=p_tenant AND g.capability='mgr01'
    AND g.store_id=m.selected_store_id
    AND g.status IN ('created','context_loading','planning','running','waiting_approval',
      'resuming','dispatching','cancelling')
    AND m.selected_store_id=ANY(p_stores) AND m.selected_workflow_id IS NOT NULL
    AND m.target_case_id IS NULL
    AND (p_workflows IS NULL OR m.selected_workflow_id=ANY(p_workflows))
$$;
REVOKE ALL ON FUNCTION app.store_workflow_worker_runs(uuid,uuid[],uuid[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.store_workflow_worker_runs(uuid,uuid[],uuid[])
  TO manager_message_maintenance;

CREATE OR REPLACE FUNCTION app.store_workflow_worker_busy(p_tenant uuid,p_store uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app,pg_temp AS $$
  SELECT app.manager_repository_scope_allowed(p_tenant,p_store) AND EXISTS(
    SELECT 1 FROM store_workflow_worker_health h JOIN graph_runs g
      ON g.tenant_id=h.tenant_id AND g.store_id=h.store_id
    JOIN agent_manager_wakeups w ON w.tenant_id=g.tenant_id AND w.run_id=g.run_id
    JOIN agent_conversation_messages m ON m.tenant_id=w.tenant_id AND m.message_id=w.message_id
    WHERE h.tenant_id=p_tenant AND h.store_id=p_store AND g.capability='mgr01'
      AND m.selected_store_id=p_store AND m.selected_workflow_id IS NOT NULL
      AND (h.workflow_ids IS NULL OR m.selected_workflow_id=ANY(h.workflow_ids))
      AND g.lease_owner IS NOT NULL AND g.lease_expires_at>clock_timestamp()
  )
$$;
REVOKE ALL ON FUNCTION app.store_workflow_worker_busy(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.store_workflow_worker_busy(uuid,uuid) TO app;
