-- PLAN_35 PEO-02 durable staff clock lifecycle.
-- A clock session is server-created and may be finalized only once. Partial indexes
-- leave manager-authored/imported self_report rows on their existing contract.

CREATE UNIQUE INDEX work_sessions_clock_staff_day_unique
  ON work_sessions (tenant_id, staff_id, work_date)
  WHERE source = 'clock';

CREATE UNIQUE INDEX work_sessions_clock_staff_active_unique
  ON work_sessions (tenant_id, staff_id)
  WHERE source = 'clock' AND actual_in IS NOT NULL AND actual_out IS NULL;

ALTER TABLE work_sessions
  ADD CONSTRAINT work_sessions_clock_lifecycle_check
  CHECK (
    source <> 'clock'
    OR (
      staff_id IS NOT NULL
      AND work_date IS NOT NULL
      AND actual_in IS NOT NULL
      AND (actual_out IS NULL OR actual_out > actual_in)
    )
  );
