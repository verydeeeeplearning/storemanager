-- PLAN76 P3. No private input body, JWT or signing key is retained here.
ALTER TABLE graph_runs ADD COLUMN execution_backend text NOT NULL DEFAULT 'local'
 CHECK (execution_backend IN ('local','langsmith'));
CREATE TABLE agent_remote_executions (
    tenant_id uuid NOT NULL,
    run_id uuid NOT NULL,
    request_key text NOT NULL,
    source jsonb NOT NULL,
    stopped boolean NOT NULL DEFAULT false,
    PRIMARY KEY (tenant_id, run_id),
    UNIQUE (tenant_id, request_key),
    FOREIGN KEY (tenant_id, run_id) REFERENCES graph_runs(tenant_id, run_id) ON DELETE CASCADE,
    CHECK (source->>'tenant_id' = tenant_id::text AND source->>'run_id' = run_id::text)
);
CREATE TABLE agent_remote_operations (
    tenant_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    run_id uuid NOT NULL,
    value jsonb NOT NULL,
    sending boolean NOT NULL DEFAULT false,
    consumed boolean NOT NULL DEFAULT false,
    native_run_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, operation_id),
    FOREIGN KEY (tenant_id, run_id) REFERENCES agent_remote_executions(tenant_id,run_id) ON DELETE CASCADE
);
CREATE INDEX agent_remote_operations_run ON agent_remote_operations(tenant_id,run_id,created_at);
ALTER TABLE agent_remote_executions ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_remote_executions FORCE ROW LEVEL SECURITY;
ALTER TABLE agent_remote_operations ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_remote_operations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_remote_executions
 USING (app.manager_repository_scope_allowed(tenant_id,(source->>'store_id')::uuid)
        AND source->>'actor_id'=app.current_actor_id()::text)
 WITH CHECK (app.manager_repository_scope_allowed(tenant_id,(source->>'store_id')::uuid)
        AND source->>'actor_id'=app.current_actor_id()::text);
CREATE POLICY tenant_isolation ON agent_remote_operations
 USING (EXISTS (SELECT 1 FROM agent_remote_executions e WHERE e.tenant_id=agent_remote_operations.tenant_id AND e.run_id=agent_remote_operations.run_id))
 WITH CHECK (EXISTS (SELECT 1 FROM agent_remote_executions e WHERE e.tenant_id=agent_remote_operations.tenant_id AND e.run_id=agent_remote_operations.run_id));
GRANT SELECT,INSERT,UPDATE,DELETE ON agent_remote_executions,agent_remote_operations TO app;
