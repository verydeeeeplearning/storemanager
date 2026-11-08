-- PLAN_72 Phase 2: every workflow edit is one change set with its base versions and checks.
-- Base active/control versions are read under the head lock by the server, never by a model.
CREATE TABLE store_workflow_change_sets (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  change_id uuid NOT NULL,
  workflow_id uuid NOT NULL,
  command_id uuid NOT NULL,
  request_digest text NOT NULL CHECK(request_digest ~ '^[0-9a-f]{64}$'),
  actor_id uuid NOT NULL,
  origin text NOT NULL CHECK(origin IN ('manager','studio')),
  source_message_id uuid,
  operations jsonb NOT NULL CHECK(jsonb_typeof(operations)='array'),
  summary jsonb NOT NULL CHECK(jsonb_typeof(summary)='array'),
  base_draft_revision integer NOT NULL CHECK(base_draft_revision>0),
  base_active_revision integer CHECK(base_active_revision>0),
  base_control_version integer NOT NULL CHECK(base_control_version>=0),
  base_state text NOT NULL CHECK(base_state IN ('draft','active','paused','stopped')),
  proposed_definition jsonb NOT NULL CHECK(jsonb_typeof(proposed_definition)='object'),
  proposed_semantic_digest text NOT NULL CHECK(proposed_semantic_digest ~ '^[0-9a-f]{64}$'),
  check_report jsonb NOT NULL CHECK(jsonb_typeof(check_report)='object'),
  status text NOT NULL CHECK(status IN ('applied','blocked','cancelled','undone','save_failed')),
  result_revision integer CHECK(result_revision>0),
  undo_revision integer CHECK(undo_revision>0),
  failure_code text,
  closed_command_id uuid,
  closed_by uuid,
  closed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,store_id,change_id),
  UNIQUE(tenant_id,store_id,command_id),
  FOREIGN KEY(tenant_id,store_id,workflow_id)
    REFERENCES store_workflows(tenant_id,store_id,workflow_id),
  FOREIGN KEY(tenant_id,store_id,workflow_id,base_draft_revision)
    REFERENCES store_workflow_revisions(tenant_id,store_id,workflow_id,revision),
  FOREIGN KEY(tenant_id,store_id,workflow_id,result_revision)
    REFERENCES store_workflow_revisions(tenant_id,store_id,workflow_id,revision),
  FOREIGN KEY(tenant_id,store_id,workflow_id,undo_revision)
    REFERENCES store_workflow_revisions(tenant_id,store_id,workflow_id,revision),
  FOREIGN KEY(tenant_id,actor_id) REFERENCES users(tenant_id,id),
  FOREIGN KEY(tenant_id,closed_by) REFERENCES users(tenant_id,id),
  CHECK((status IN ('applied','undone')) = (result_revision IS NOT NULL)),
  CHECK((status='undone') = (undo_revision IS NOT NULL)),
  CHECK((status='save_failed') = (failure_code IS NOT NULL)),
  CHECK((status IN ('cancelled','undone'))
    = (closed_command_id IS NOT NULL AND closed_by IS NOT NULL AND closed_at IS NOT NULL))
);
ALTER TABLE store_workflow_change_sets ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_workflow_change_sets FORCE ROW LEVEL SECURITY;
CREATE POLICY workflow_change_set_current_scope ON store_workflow_change_sets FOR ALL TO app
  USING(app.manager_repository_scope_allowed(tenant_id,store_id))
  WITH CHECK(app.manager_repository_scope_allowed(tenant_id,store_id));
-- The decision record is append-only except for the closing transition.
GRANT SELECT,INSERT ON store_workflow_change_sets TO app;
GRANT UPDATE(status,undo_revision,closed_command_id,closed_by,closed_at,updated_at)
  ON store_workflow_change_sets TO app;
CREATE INDEX store_workflow_change_sets_recent
  ON store_workflow_change_sets(tenant_id,store_id,workflow_id,created_at DESC,change_id);
