-- PLAN_72 Phase 4: each run step records when it ran, how it ended, why, and its sources.
-- Steps recorded before this migration keep NULL timing and status; they are not rewritten.
ALTER TABLE store_workflow_run_steps
  ADD COLUMN started_at timestamptz,
  ADD COLUMN finished_at timestamptz,
  ADD COLUMN status text CHECK(status IN ('completed','withheld')),
  ADD COLUMN reason_codes jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK(jsonb_typeof(reason_codes)='array'),
  ADD COLUMN source_refs jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK(jsonb_typeof(source_refs)='array'),
  ADD COLUMN branch text CHECK(branch IN ('yes','no')),
  ADD CONSTRAINT workflow_step_finishes_after_start
    CHECK(started_at IS NULL OR finished_at IS NULL OR finished_at>=started_at),
  ADD CONSTRAINT workflow_step_timeline_complete
    CHECK((started_at IS NULL)=(finished_at IS NULL) AND (started_at IS NULL)=(status IS NULL));
