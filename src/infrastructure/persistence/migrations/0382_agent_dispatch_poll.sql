-- PLAN76 P5: a poll marker rotates bounded scans; it never grants execution authority.
ALTER TABLE agent_remote_executions ADD COLUMN last_polled_at timestamptz;
