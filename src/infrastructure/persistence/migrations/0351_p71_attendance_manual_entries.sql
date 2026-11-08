-- F020: attendance a manager typed in or closed by hand leaves a source, so it stays distinguishable
-- from what the employee recorded.
--
-- A manager could submit a full attendance session for any member (`POST /v1/attendance/sessions`)
-- and the resulting row looked the same as an employee clock-out. An employee who forgot to clock
-- out left an open work session that produced no attendance row and no payroll hours. One immutable
-- row per attendance record now says who entered it and why. Records the employee clocked stay
-- without a row, which is how the list tells the two apart.
CREATE TABLE attendance_manual_entries (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  attendance_id uuid NOT NULL REFERENCES attendance_records(id),
  entry_kind text NOT NULL CHECK (entry_kind IN ('direct_input', 'forgotten_clock_out')),
  entered_by text NOT NULL CHECK (length(btrim(entered_by)) BETWEEN 1 AND 200),
  reason text NULL CHECK (reason IS NULL OR length(btrim(reason)) BETWEEN 1 AND 500),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (tenant_id, attendance_id),
  CHECK ((entry_kind = 'forgotten_clock_out') = (reason IS NOT NULL)),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);
ALTER TABLE attendance_manual_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE attendance_manual_entries FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON attendance_manual_entries FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
REVOKE ALL ON attendance_manual_entries FROM PUBLIC, app, authenticated;
GRANT SELECT, INSERT ON attendance_manual_entries TO app;
CREATE TRIGGER attendance_manual_entries_immutable
  BEFORE UPDATE OR DELETE ON attendance_manual_entries
  FOR EACH ROW EXECUTE FUNCTION app.reject_schedule_proposal_mutation();

COMMENT ON TABLE attendance_manual_entries IS
  'Who typed in or closed an attendance record by hand, and why; one immutable row per record';
