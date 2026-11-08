-- Shared chat/GUI definitions. No execution or scheduled success is manufactured here.
CREATE TABLE store_workflows (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  workflow_id uuid NOT NULL,
  draft_revision integer NOT NULL CHECK(draft_revision>0),
  active_revision integer CHECK(active_revision>0),
  layout_revision integer NOT NULL DEFAULT 1 CHECK(layout_revision>0),
  layout jsonb NOT NULL CHECK(jsonb_typeof(layout)='object'),
  state text NOT NULL DEFAULT 'draft' CHECK(state IN ('draft','active','paused','stopped')),
  created_by uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,store_id,workflow_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,created_by) REFERENCES users(tenant_id,id),
  CHECK(state='draft' OR active_revision IS NOT NULL)
);

CREATE TABLE store_workflow_revisions (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  workflow_id uuid NOT NULL,
  revision integer NOT NULL CHECK(revision>0),
  definition jsonb NOT NULL CHECK(jsonb_typeof(definition)='object'),
  semantic_digest text NOT NULL CHECK(semantic_digest ~ '^[0-9a-f]{64}$'),
  created_by uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,store_id,workflow_id,revision),
  FOREIGN KEY(tenant_id,store_id,workflow_id) REFERENCES store_workflows(tenant_id,store_id,workflow_id),
  FOREIGN KEY(tenant_id,created_by) REFERENCES users(tenant_id,id)
);
ALTER TABLE store_workflows ADD CONSTRAINT workflow_draft_revision_binding
  FOREIGN KEY(tenant_id,store_id,workflow_id,draft_revision)
  REFERENCES store_workflow_revisions(tenant_id,store_id,workflow_id,revision)
  DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE store_workflows ADD CONSTRAINT workflow_active_revision_binding
  FOREIGN KEY(tenant_id,store_id,workflow_id,active_revision)
  REFERENCES store_workflow_revisions(tenant_id,store_id,workflow_id,revision)
  DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE store_workflow_commands (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  command_id uuid NOT NULL,
  workflow_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  operation text NOT NULL CHECK(operation IN ('create','draft','layout','activate','control')),
  request_digest text NOT NULL CHECK(request_digest ~ '^[0-9a-f]{64}$'),
  receipt jsonb NOT NULL CHECK(jsonb_typeof(receipt)='object'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,store_id,command_id),
  FOREIGN KEY(tenant_id,store_id,workflow_id) REFERENCES store_workflows(tenant_id,store_id,workflow_id),
  FOREIGN KEY(tenant_id,actor_id) REFERENCES users(tenant_id,id)
);

CREATE TABLE store_workflow_activations (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  workflow_id uuid NOT NULL,
  command_id uuid NOT NULL,
  revision integer NOT NULL,
  state text NOT NULL CHECK(state IN ('active','paused','stopped')),
  actor_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,store_id,command_id),
  FOREIGN KEY(tenant_id,store_id,workflow_id,revision)
    REFERENCES store_workflow_revisions(tenant_id,store_id,workflow_id,revision),
  FOREIGN KEY(tenant_id,store_id,command_id)
    REFERENCES store_workflow_commands(tenant_id,store_id,command_id) DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY(tenant_id,actor_id) REFERENCES users(tenant_id,id)
);

DO $$
DECLARE target text;
BEGIN
  FOREACH target IN ARRAY ARRAY['store_workflows','store_workflow_revisions','store_workflow_commands','store_workflow_activations'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', target);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', target);
    EXECUTE format('CREATE POLICY workflow_current_scope ON %I FOR ALL TO app USING (app.manager_repository_scope_allowed(tenant_id,store_id)) WITH CHECK (app.manager_repository_scope_allowed(tenant_id,store_id))', target);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO app', target);
  END LOOP;
END $$;
GRANT UPDATE ON store_workflows TO app;
CREATE INDEX store_workflow_recent ON store_workflows(tenant_id,store_id,updated_at DESC,workflow_id);
