-- PLAN_70 Phase 3 D-03: records for the once-a-day grant deadline sweep that /tick runs.
-- Decision : docs/plans/PLAN_70_autonomous_manager_agent.md Phase 3, section 3.2 (D-03, option A)
-- Report   : docs/release/plan70/phase3-triage/p3-triage-ba1.md (D-03)
--
-- The sweep reads each store's candidate grants and makes one in-app notification per recipient
-- when a grant's deadline is exactly 7 or 3 days away (Korean calendar).  Nothing is sent outside
-- the app.  The notification itself is a notification_deliveries row (UNIQUE tenant_id,
-- idempotency_key); the two tables below make the sweep idempotent and cheap:
--
--   grant_deadline_alerts : one row per store, grant and base date.  The base date is the Korean
--                           calendar date of the sweep.  The row and the notification rows are
--                           written in one transaction, so a crash cannot leave one without the
--                           other, and ticking twice on the same day makes one notification.
--   grant_deadline_sweeps : one row per tenant and Korean date, written after every alert of that
--                           day was made.  It lets the next /tick skip the catalog scan.  It is a
--                           marker only; losing it cannot duplicate a notification.
--
-- grant_id has no foreign key on purpose: the catalog is replaced by ingestion runs, and a
-- deleted catalog row must not block the sweep records (the record is evidence of what was told).
-- Both tables are append-only for the app role (no UPDATE, no DELETE).  Forward-only: older
-- migration files stay untouched because their checksums are recorded.

CREATE TABLE grant_deadline_alerts (
  tenant_id  uuid        NOT NULL REFERENCES tenants,
  store_id   uuid        NOT NULL,
  grant_id   uuid        NOT NULL,
  alert_date date        NOT NULL,
  days_left  integer     NOT NULL CHECK (days_left > 0),
  deadline   date        NOT NULL,
  recipients integer     NOT NULL CHECK (recipients >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, store_id, grant_id, alert_date),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores (tenant_id, id)
);

CREATE TABLE grant_deadline_sweeps (
  tenant_id    uuid        NOT NULL REFERENCES tenants,
  sweep_date   date        NOT NULL,
  alerts       integer     NOT NULL CHECK (alerts >= 0),
  completed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, sweep_date)
);

ALTER TABLE grant_deadline_alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE grant_deadline_alerts FORCE ROW LEVEL SECURITY;
CREATE POLICY grant_deadline_alerts_read ON grant_deadline_alerts
  FOR SELECT TO app USING (tenant_id = app.current_tenant_id());
CREATE POLICY grant_deadline_alerts_insert ON grant_deadline_alerts
  FOR INSERT TO app WITH CHECK (tenant_id = app.current_tenant_id());
GRANT SELECT, INSERT ON grant_deadline_alerts TO app;

ALTER TABLE grant_deadline_sweeps ENABLE ROW LEVEL SECURITY;
ALTER TABLE grant_deadline_sweeps FORCE ROW LEVEL SECURITY;
CREATE POLICY grant_deadline_sweeps_read ON grant_deadline_sweeps
  FOR SELECT TO app USING (tenant_id = app.current_tenant_id());
CREATE POLICY grant_deadline_sweeps_insert ON grant_deadline_sweeps
  FOR INSERT TO app WITH CHECK (tenant_id = app.current_tenant_id());
GRANT SELECT, INSERT ON grant_deadline_sweeps TO app;
