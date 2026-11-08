-- PLAN76 P4. Tombstones are retained independently from private reply payloads.
ALTER TABLE agent_remote_operations ADD CONSTRAINT agent_remote_operations_run_key
 UNIQUE(tenant_id,run_id,operation_id);
CREATE TABLE agent_remote_calls (
 tenant_id uuid NOT NULL,
 call_id uuid NOT NULL,
 run_id uuid NOT NULL,
 operation_ref uuid NOT NULL,
 store_id uuid NOT NULL,
 method text NOT NULL CHECK (method IN ('model.complete','model.classify','model.embed','tool')),
 request_sha256 text NOT NULL CHECK (request_sha256 ~ '^[a-f0-9]{64}$'),
 expires_at timestamptz NOT NULL,
 state text NOT NULL DEFAULT 'running' CHECK (state IN ('running','done','uncertain')),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 completed_at timestamptz,
 PRIMARY KEY(tenant_id,call_id),
 UNIQUE(tenant_id,run_id,call_id),
 FOREIGN KEY(tenant_id,run_id,operation_ref)
  REFERENCES agent_remote_operations(tenant_id,run_id,operation_id)
);
CREATE TABLE agent_remote_call_payloads (
 tenant_id uuid NOT NULL,
 call_id uuid NOT NULL,
 run_id uuid NOT NULL,
 store_id uuid NOT NULL,
 reply jsonb NOT NULL,
 expires_at timestamptz NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(tenant_id,call_id),
 FOREIGN KEY(tenant_id,run_id,call_id) REFERENCES agent_remote_calls(tenant_id,run_id,call_id)
);
CREATE INDEX agent_remote_call_payloads_expiry ON agent_remote_call_payloads(expires_at);
ALTER TABLE agent_remote_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_remote_calls FORCE ROW LEVEL SECURITY;
ALTER TABLE agent_remote_call_payloads ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_remote_call_payloads FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_remote_calls
 USING (EXISTS (SELECT 1 FROM agent_remote_executions e WHERE e.tenant_id=agent_remote_calls.tenant_id
  AND e.run_id=agent_remote_calls.run_id AND e.source->>'store_id'=agent_remote_calls.store_id::text))
 WITH CHECK (EXISTS (SELECT 1 FROM agent_remote_executions e WHERE e.tenant_id=agent_remote_calls.tenant_id
  AND e.run_id=agent_remote_calls.run_id AND e.source->>'store_id'=agent_remote_calls.store_id::text));
CREATE POLICY tenant_isolation ON agent_remote_call_payloads
 USING (EXISTS (SELECT 1 FROM agent_remote_calls c WHERE c.tenant_id=agent_remote_call_payloads.tenant_id
  AND c.call_id=agent_remote_call_payloads.call_id AND c.store_id=agent_remote_call_payloads.store_id))
 WITH CHECK (EXISTS (SELECT 1 FROM agent_remote_calls c WHERE c.tenant_id=agent_remote_call_payloads.tenant_id
  AND c.call_id=agent_remote_call_payloads.call_id AND c.store_id=agent_remote_call_payloads.store_id));
GRANT SELECT,INSERT,UPDATE ON agent_remote_calls TO app;
REVOKE DELETE ON agent_remote_calls FROM app;
GRANT SELECT,INSERT,DELETE ON agent_remote_call_payloads TO app;
