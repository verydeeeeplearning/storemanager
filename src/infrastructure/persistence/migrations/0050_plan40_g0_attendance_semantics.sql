-- PLAN_40 G0: a missing clock-in is neutral until a human confirms absence.
-- Historical classifier output did not carry human confirmation evidence, so
-- every legacy `absent` row is conservatively migrated to `record_missing`.

UPDATE attendance_records
SET status = 'record_missing'
WHERE status = 'absent';
