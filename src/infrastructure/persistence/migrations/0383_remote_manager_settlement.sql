-- PLAN76 P6-B. Same RLS/retention as the existing execution receipt; no answer body.
-- 0380 was previously unqualified against the current text-valued actor helper.
-- Also repair an already-created policy on an upgrade, preserving actor isolation.
ALTER POLICY tenant_isolation ON agent_remote_executions
 USING (app.manager_repository_scope_allowed(tenant_id,(source->>'store_id')::uuid)
        AND source->>'actor_id'=app.current_actor_id()::text)
 WITH CHECK (app.manager_repository_scope_allowed(tenant_id,(source->>'store_id')::uuid)
        AND source->>'actor_id'=app.current_actor_id()::text);
ALTER TABLE agent_remote_executions
 ADD COLUMN result_key uuid,
 ADD COLUMN result_ref uuid,
 ADD COLUMN result_sha256 text,
 ADD COLUMN result_status text,
 ADD COLUMN result_message_id uuid,
 ADD COLUMN result_native_run_id uuid,
 ADD COLUMN settled_run_version bigint,
 ADD CONSTRAINT remote_manager_settlement_complete CHECK (
   (result_key IS NULL AND result_ref IS NULL AND result_sha256 IS NULL
    AND result_status IS NULL AND result_message_id IS NULL
    AND result_native_run_id IS NULL AND settled_run_version IS NULL)
   OR
   (result_key IS NOT NULL AND result_ref IS NOT NULL AND result_sha256 IS NOT NULL
    AND result_status IS NOT NULL AND settled_run_version IS NOT NULL
    AND result_sha256 ~ '^[0-9a-f]{64}$'
    AND result_status IN ('completed','failed','timed_out','cancelled')
    AND settled_run_version > (source->>'run_version')::bigint
    AND (result_status <> 'completed' OR result_message_id IS NOT NULL))
 );
