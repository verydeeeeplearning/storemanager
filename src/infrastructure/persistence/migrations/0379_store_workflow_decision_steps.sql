-- PLAN_72 Phase 6: run steps may record the Decision block. Existing rows already satisfy it.
ALTER TABLE store_workflow_run_steps
  DROP CONSTRAINT store_workflow_run_steps_node_type_check,
  ADD CONSTRAINT store_workflow_run_steps_node_type_check
    CHECK(node_type IN ('start','read','calculate','condition','decide','verify','notify'));
