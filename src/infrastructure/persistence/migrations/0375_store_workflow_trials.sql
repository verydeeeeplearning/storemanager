-- Synthetic graph trials are separate from live workflow runs and manager messages.
CREATE TABLE store_workflow_trials (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  trial_id uuid NOT NULL,
  workflow_id uuid NOT NULL,
  revision integer NOT NULL,
  semantic_digest text NOT NULL CHECK(semantic_digest ~ '^[0-9a-f]{64}$'),
  definition jsonb NOT NULL CHECK(jsonb_typeof(definition)='object'),
  command_id uuid NOT NULL,
  requested_by uuid NOT NULL,
  request_digest text NOT NULL CHECK(request_digest ~ '^[0-9a-f]{64}$'),
  business_date date NOT NULL,
  input_snapshot jsonb NOT NULL CHECK(jsonb_typeof(input_snapshot)='object'),
  runtime text NOT NULL CHECK(runtime='langgraph'),
  runtime_version text NOT NULL,
  mode text NOT NULL CHECK(mode='deterministic'),
  simulation_only boolean NOT NULL CHECK(simulation_only),
  status text NOT NULL CHECK(status IN ('completed','failed')),
  steps jsonb NOT NULL CHECK(jsonb_typeof(steps)='array'),
  simulation_result jsonb NOT NULL CHECK(jsonb_typeof(simulation_result)='object'),
  error_code text,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,store_id,trial_id),
  UNIQUE(tenant_id,store_id,command_id),
  FOREIGN KEY(tenant_id,store_id,workflow_id,revision)
    REFERENCES store_workflow_revisions(tenant_id,store_id,workflow_id,revision),
  FOREIGN KEY(tenant_id,requested_by) REFERENCES users(tenant_id,id)
);
ALTER TABLE store_workflow_trials ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_workflow_trials FORCE ROW LEVEL SECURITY;
CREATE POLICY workflow_trial_current_scope ON store_workflow_trials FOR ALL TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
GRANT SELECT,INSERT ON store_workflow_trials TO app;
CREATE INDEX store_workflow_trials_recent
  ON store_workflow_trials(tenant_id,store_id,workflow_id,created_at DESC,trial_id);
