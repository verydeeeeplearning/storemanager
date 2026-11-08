-- A durable calendar cursor and exact activation authority feed the existing message queue.
ALTER TABLE store_workflows
  ADD COLUMN control_version integer NOT NULL DEFAULT 0 CHECK(control_version>=0),
  ADD COLUMN cancellation_epoch integer NOT NULL DEFAULT 0 CHECK(cancellation_epoch>=0),
  ADD COLUMN current_activation_command_id uuid,
  ADD COLUMN next_due_at timestamptz,
  ADD COLUMN last_schedule_error text,
  ADD COLUMN last_schedule_checked_at timestamptz,
  ADD CONSTRAINT workflow_schedule_state CHECK(next_due_at IS NULL OR
    (state='active' AND current_activation_command_id IS NOT NULL));

ALTER TABLE store_workflow_activations
  ADD COLUMN acting_for_role text CHECK(acting_for_role IN ('owner','hq_admin','store_manager')),
  ADD COLUMN membership_ref uuid,
  ADD CONSTRAINT workflow_activation_membership CHECK((acting_for_role IS NULL)=(membership_ref IS NULL)),
  ADD CONSTRAINT workflow_activation_command_binding UNIQUE(tenant_id,store_id,workflow_id,command_id,revision),
  ADD CONSTRAINT workflow_activation_head_binding UNIQUE(tenant_id,store_id,workflow_id,command_id);

ALTER TABLE store_workflows ADD CONSTRAINT workflow_current_activation_binding
  FOREIGN KEY(tenant_id,store_id,workflow_id,current_activation_command_id)
  REFERENCES store_workflow_activations(tenant_id,store_id,workflow_id,command_id)
  DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE store_workflow_runs
  ADD COLUMN trigger_kind text NOT NULL DEFAULT 'manual' CHECK(trigger_kind IN ('manual','schedule')),
  ADD COLUMN activation_command_id uuid,
  ADD COLUMN scheduled_for_at timestamptz,
  ADD COLUMN cancellation_epoch integer NOT NULL DEFAULT 0 CHECK(cancellation_epoch>=0),
  ADD COLUMN coalesced_from_at timestamptz,
  ADD CONSTRAINT workflow_scheduled_occurrence UNIQUE(tenant_id,store_id,workflow_id,activation_command_id,scheduled_for_at),
  ADD CONSTRAINT workflow_run_activation_binding
    FOREIGN KEY(tenant_id,store_id,workflow_id,activation_command_id,revision)
    REFERENCES store_workflow_activations(tenant_id,store_id,workflow_id,command_id,revision),
  ADD CONSTRAINT workflow_run_schedule_source CHECK(
    (trigger_kind='manual' AND activation_command_id IS NULL AND scheduled_for_at IS NULL AND coalesced_from_at IS NULL)
    OR (trigger_kind='schedule' AND activation_command_id IS NOT NULL AND scheduled_for_at IS NOT NULL
        AND (coalesced_from_at IS NULL OR coalesced_from_at<scheduled_for_at)));

CREATE INDEX store_workflows_due ON store_workflows(tenant_id,store_id,next_due_at,workflow_id)
  WHERE state='active' AND next_due_at IS NOT NULL;
