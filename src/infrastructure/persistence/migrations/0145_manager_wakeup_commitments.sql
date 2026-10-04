-- PLAN68 K05: the single owner of "when work resumes".
-- manager_cases.next_check_at is a display/intent projection; the one active row here is the
-- due authority. Rescheduling supersedes the active row, stopping cancels it, and K06 will
-- consume it. One active commitment per (tenant, subject, purpose).
CREATE TABLE agent_wakeup_commitments (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  commitment_id uuid NOT NULL,
  subject_kind text NOT NULL CHECK(subject_kind IN ('manager_case','responsibility')),
  subject_id uuid NOT NULL,
  store_id uuid NULL,
  purpose text NOT NULL CHECK(purpose IN ('case_monitoring_recheck')),
  due_at timestamptz NOT NULL,
  recurrence_seconds integer NULL CHECK(recurrence_seconds IS NULL OR recurrence_seconds>=300),
  status text NOT NULL CHECK(status IN ('active','superseded','cancelled','consumed')),
  version integer NOT NULL CHECK(version>0),
  supersedes_id uuid NULL,
  source_ref text NOT NULL CHECK(length(btrim(source_ref)) BETWEEN 1 AND 300),
  reason_code text NOT NULL CHECK(reason_code ~ '^[a-z][a-z0-9_]{0,63}$'),
  created_by text NOT NULL CHECK(btrim(created_by)<>''),
  created_at timestamptz NOT NULL,
  closed_at timestamptz NULL,
  PRIMARY KEY(tenant_id,commitment_id),
  -- Replay of the same source event converges on one commitment.
  UNIQUE(tenant_id,purpose,source_ref),
  FOREIGN KEY(tenant_id,supersedes_id) REFERENCES agent_wakeup_commitments(tenant_id,commitment_id),
  CHECK((status='active')=(closed_at IS NULL)),
  CHECK(closed_at IS NULL OR closed_at>=created_at),
  CHECK(due_at>created_at),
  CHECK(supersedes_id IS NULL OR supersedes_id<>commitment_id)
);
CREATE UNIQUE INDEX agent_wakeup_one_active
  ON agent_wakeup_commitments(tenant_id,subject_kind,subject_id,purpose) WHERE status='active';
CREATE UNIQUE INDEX agent_wakeup_one_successor
  ON agent_wakeup_commitments(tenant_id,supersedes_id) WHERE supersedes_id IS NOT NULL;
-- K06 due selection.
CREATE INDEX agent_wakeup_due ON agent_wakeup_commitments(due_at) WHERE status='active';

-- A new active commitment must agree with its subject at insert time. Responsibility
-- wakeups stay closed until the responsibility activation owner is wired (K10).
CREATE OR REPLACE FUNCTION app.require_wakeup_commitment_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.status<>'active' OR NEW.version<>1 OR NEW.closed_at IS NOT NULL THEN
    RAISE EXCEPTION 'a wakeup commitment starts active at version 1' USING ERRCODE='42501';
  END IF;
  IF NEW.subject_kind<>'manager_case' THEN
    RAISE EXCEPTION 'responsibility wakeups are not wired' USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id
        AND c.store_id IS NOT DISTINCT FROM NEW.store_id
        AND c.lifecycle='monitoring' AND c.next_check_at=NEW.due_at) THEN
    RAISE EXCEPTION 'case monitoring wakeup must match the monitoring case next check'
      USING ERRCODE='42501';
  END IF;
  IF NEW.supersedes_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM agent_wakeup_commitments p
      WHERE p.tenant_id=NEW.tenant_id AND p.commitment_id=NEW.supersedes_id
        AND p.subject_kind=NEW.subject_kind AND p.subject_id=NEW.subject_id
        AND p.purpose=NEW.purpose AND p.store_id IS NOT DISTINCT FROM NEW.store_id
        AND p.status='superseded') THEN
    RAISE EXCEPTION 'a successor must name its own superseded predecessor' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER wakeup_commitment_binding BEFORE INSERT ON agent_wakeup_commitments
  FOR EACH ROW EXECUTE FUNCTION app.require_wakeup_commitment_binding();

-- Only the close transition is an update; everything else is append-only.
CREATE OR REPLACE FUNCTION app.restrict_wakeup_commitment_update()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'wakeup commitments are append-only' USING ERRCODE='42501';
  END IF;
  IF OLD.status<>'active' OR NEW.status NOT IN ('superseded','cancelled','consumed')
      OR NEW.version<>OLD.version+1 OR NEW.closed_at IS NULL
      OR (NEW.tenant_id,NEW.commitment_id,NEW.subject_kind,NEW.subject_id,NEW.store_id,
          NEW.purpose,NEW.due_at,NEW.recurrence_seconds,NEW.supersedes_id,NEW.source_ref,
          NEW.created_by,NEW.created_at)
        IS DISTINCT FROM
         (OLD.tenant_id,OLD.commitment_id,OLD.subject_kind,OLD.subject_id,OLD.store_id,
          OLD.purpose,OLD.due_at,OLD.recurrence_seconds,OLD.supersedes_id,OLD.source_ref,
          OLD.created_by,OLD.created_at) THEN
    RAISE EXCEPTION 'a wakeup commitment may only close once' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER wakeup_commitment_close_only BEFORE UPDATE OR DELETE ON agent_wakeup_commitments
  FOR EACH ROW EXECUTE FUNCTION app.restrict_wakeup_commitment_update();

-- Every writer that moves a case out of monitoring (case command, control, projection)
-- cancels its recheck in the same transaction, so no active commitment outlives monitoring.
CREATE OR REPLACE FUNCTION app.cancel_wakeups_when_case_leaves_monitoring()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF OLD.lifecycle='monitoring' AND NEW.lifecycle<>'monitoring' THEN
    UPDATE agent_wakeup_commitments
      SET status='cancelled',closed_at=GREATEST(clock_timestamp(),created_at),
          version=version+1,reason_code='case_left_monitoring'
      WHERE tenant_id=NEW.tenant_id AND subject_kind='manager_case' AND subject_id=NEW.case_id
        AND purpose='case_monitoring_recheck' AND status='active';
  END IF;
  RETURN NULL;
END $$;
CREATE TRIGGER manager_case_cancels_monitoring_wakeup AFTER UPDATE OF lifecycle ON manager_cases
  FOR EACH ROW EXECUTE FUNCTION app.cancel_wakeups_when_case_leaves_monitoring();

ALTER TABLE agent_wakeup_commitments ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_wakeup_commitments FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_wakeup_commitments FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
REVOKE ALL ON agent_wakeup_commitments FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT,UPDATE ON agent_wakeup_commitments TO app;

REVOKE ALL ON FUNCTION app.require_wakeup_commitment_binding(),
  app.restrict_wakeup_commitment_update(),app.cancel_wakeups_when_case_leaves_monitoring()
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_wakeup_commitment_binding(),
  app.restrict_wakeup_commitment_update(),app.cancel_wakeups_when_case_leaves_monitoring() TO app;
COMMENT ON TABLE agent_wakeup_commitments IS
  'PLAN68 K05 wakeup ledger: one active commitment per subject/purpose is the due authority; manager_cases.next_check_at is a projection.';
