-- Each execution belongs to a real graph run OR a real dossier job, never a fabricated parent.
ALTER TABLE deep_agent_jobs ADD COLUMN execution_backend text NOT NULL DEFAULT 'local'
 CHECK (execution_backend IN ('local','langsmith'));
GRANT UPDATE(execution_backend) ON deep_agent_jobs TO app;
ALTER TABLE agent_remote_calls DROP CONSTRAINT agent_remote_calls_method_check;
ALTER TABLE agent_remote_calls ADD CONSTRAINT agent_remote_calls_method_check
 CHECK (method IN ('model.complete','model.classify','model.embed','tool','store.batch','notify.signal'));
ALTER TABLE agent_remote_executions
 DROP CONSTRAINT agent_remote_executions_tenant_id_run_id_fkey,
 ADD COLUMN graph_run_id uuid,
 ADD COLUMN job_id uuid;
UPDATE agent_remote_executions SET graph_run_id=run_id;
ALTER TABLE agent_remote_executions
 ADD FOREIGN KEY (tenant_id,graph_run_id) REFERENCES graph_runs(tenant_id,run_id) ON DELETE CASCADE,
 ADD FOREIGN KEY (tenant_id,job_id) REFERENCES deep_agent_jobs(tenant_id,job_id) ON DELETE CASCADE,
 ADD CONSTRAINT remote_execution_canonical_owner CHECK (
   (graph_run_id=run_id AND job_id IS NULL AND graph_run_id IS NOT NULL)
   OR (job_id=run_id AND graph_run_id IS NULL AND job_id IS NOT NULL
       AND source->>'graph'='dossier' AND source->>'context_run_id' IS NOT NULL)
 ),
 DROP CONSTRAINT remote_manager_settlement_complete,
 ADD CONSTRAINT remote_manager_settlement_complete CHECK (
   (result_key IS NULL AND result_ref IS NULL AND result_sha256 IS NULL
    AND result_status IS NULL AND result_message_id IS NULL
    AND result_native_run_id IS NULL AND settled_run_version IS NULL)
   OR
   (result_key IS NOT NULL AND result_ref IS NOT NULL AND result_sha256 IS NOT NULL
    AND result_status IS NOT NULL AND settled_run_version IS NOT NULL
    AND result_sha256 ~ '^[0-9a-f]{64}$'
    AND result_status IN ('completed','failed','timed_out','cancelled')
    AND ((job_id IS NULL AND settled_run_version > (source->>'run_version')::bigint)
         OR (job_id IS NOT NULL AND settled_run_version = (source->>'run_version')::bigint))
    AND (result_status <> 'completed' OR source->>'graph'<>'manager' OR result_message_id IS NOT NULL))
 );

-- Dispatcher metadata only. The service may see a settlement boolean for jobs it
-- already enumerates, while actor-private source/operations remain under their RLS.
CREATE OR REPLACE FUNCTION app.remote_execution_is_settled(p_tenant uuid,p_run uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
 SELECT COALESCE(current_setting('app.manager_principal_kind',true)='service'
   AND app.manager_repository_scope_allowed(p_tenant,NULL)
   AND EXISTS(SELECT 1 FROM public.agent_remote_executions e
     WHERE e.tenant_id=p_tenant AND e.run_id=p_run AND e.result_ref IS NOT NULL),false)
$$;
REVOKE ALL ON FUNCTION app.remote_execution_is_settled(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.remote_execution_is_settled(uuid,uuid) TO app;
