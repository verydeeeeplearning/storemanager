-- A manual workflow is pinned before the existing manager receives its message.
CREATE TABLE store_workflow_runs (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  run_id uuid NOT NULL,
  workflow_id uuid NOT NULL,
  revision integer NOT NULL,
  semantic_digest text NOT NULL CHECK(semantic_digest ~ '^[0-9a-f]{64}$'),
  requested_by uuid NOT NULL,
  command_id uuid NOT NULL,
  business_date date NOT NULL,
  status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','completed','withheld','cancelled','failed')),
  conversation_id uuid,
  message_id uuid,
  agent_run_id uuid,
  result jsonb CHECK(result IS NULL OR jsonb_typeof(result)='object'),
  error_code text,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,store_id,run_id),
  UNIQUE(tenant_id,store_id,command_id),
  FOREIGN KEY(tenant_id,store_id,workflow_id,revision)
    REFERENCES store_workflow_revisions(tenant_id,store_id,workflow_id,revision),
  FOREIGN KEY(tenant_id,requested_by) REFERENCES users(tenant_id,id),
  CHECK((conversation_id IS NULL)=(message_id IS NULL))
);

CREATE TABLE store_workflow_run_steps (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  run_id uuid NOT NULL,
  node_id text NOT NULL,
  node_type text NOT NULL CHECK(node_type IN ('start','read','calculate','condition','verify','notify')),
  ordinal integer NOT NULL CHECK(ordinal>0),
  output jsonb NOT NULL CHECK(jsonb_typeof(output)='object'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,store_id,run_id,node_id),
  UNIQUE(tenant_id,store_id,run_id,ordinal),
  FOREIGN KEY(tenant_id,store_id,run_id) REFERENCES store_workflow_runs(tenant_id,store_id,run_id)
);

DO $$
DECLARE target text;
BEGIN
  FOREACH target IN ARRAY ARRAY['store_workflow_runs','store_workflow_run_steps'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', target);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', target);
    EXECUTE format('CREATE POLICY workflow_run_current_scope ON %I FOR ALL TO app USING (app.manager_repository_scope_allowed(tenant_id,store_id)) WITH CHECK (app.manager_repository_scope_allowed(tenant_id,store_id))', target);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO app', target);
  END LOOP;
END $$;
GRANT UPDATE(status,conversation_id,message_id,agent_run_id,result,error_code,updated_at)
  ON store_workflow_runs TO app;
CREATE INDEX store_workflow_runs_recent
  ON store_workflow_runs(tenant_id,store_id,workflow_id,created_at DESC,run_id);
