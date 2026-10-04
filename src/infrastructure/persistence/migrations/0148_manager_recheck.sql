-- PLAN68 K06 (D68-18): the deterministic recheck of a due wakeup commitment.
--
-- 1. The tick stage runs as the tenant's app role with no human GUC, so it cannot read the
--    accepted-intent snapshot that names who accepted the work. This lookup returns only the
--    acceptor and one candidate role; the caller still re-verifies that membership and its
--    store scope through the normal human session before reading any workload source.
--    The lookup is narrower than the snapshot RLS on purpose: it answers only a session with
--    no human actor, and only for the case of an active commitment that a worker is consuming
--    now (a claim exists and is claimed, linked or waiting for a person).
-- 2. Each consumed occurrence leaves one immutable result row (outcome, reason, unmet
--    conditions, next commitment, source coverage) because case events carry only a hash.

CREATE OR REPLACE FUNCTION app.manager_recheck_owner(p_tenant uuid,p_commitment uuid)
RETURNS TABLE(snapshot_id uuid,store_id uuid,accepted_by uuid,role text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR app.current_actor_id() IS NOT NULL THEN
    RAISE EXCEPTION 'recheck owner lookup is for the tenant wakeup worker only'
      USING ERRCODE='42501';
  END IF;
  RETURN QUERY SELECT s.snapshot_id,s.store_id,s.accepted_by,
    (SELECT m.role FROM tenant_memberships m
      WHERE m.tenant_id=s.tenant_id AND m.user_id=s.accepted_by::text AND m.status='active'
        AND m.role IN ('owner','hq_admin','store_manager')
        AND (m.store_id IS NULL OR m.store_id=s.store_id)
      ORDER BY array_position(ARRAY['owner','hq_admin','store_manager'],m.role),m.id
      LIMIT 1)
    FROM agent_wakeup_commitments w
    JOIN agent_wakeup_claims k ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id
    JOIN manager_cases mc ON mc.tenant_id=w.tenant_id AND mc.case_id=w.subject_id
    JOIN agent_accepted_intent_snapshots s ON s.tenant_id=mc.tenant_id AND s.case_id=mc.case_id
    WHERE w.tenant_id=p_tenant AND w.commitment_id=p_commitment AND w.status='active'
      AND w.subject_kind='manager_case' AND w.purpose='case_monitoring_recheck'
      AND k.status IN ('claimed','linked','attention')
      AND mc.source_type='manager_intent'
      AND mc.source_ref='accepted-intent:'||s.snapshot_id::text
      AND s.expires_at>statement_timestamp();
END $$;
REVOKE ALL ON FUNCTION app.manager_recheck_owner(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.manager_recheck_owner(uuid,uuid) TO app;

CREATE TABLE agent_manager_recheck_results (
  tenant_id uuid NOT NULL,
  commitment_id uuid NOT NULL,
  case_id uuid NOT NULL,
  run_id uuid NULL,
  outcome text NOT NULL
    CHECK(outcome IN ('keep_monitoring','needs_takeover','resolve','skipped')),
  reason_code text NOT NULL CHECK(reason_code ~ '^[a-z][a-z0-9_]{0,63}$'),
  unmet text[] NOT NULL DEFAULT '{}'
    CHECK(cardinality(unmet)<=32 AND array_position(unmet,NULL) IS NULL),
  next_commitment_id uuid NULL,
  decided_at timestamptz NOT NULL,
  -- NULL when the source was not read (acceptor lost, handed over, skipped).
  source_coverage text NULL
    CHECK(source_coverage IS NULL OR source_coverage IN ('complete','partial','unknown','stale')),
  PRIMARY KEY(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,commitment_id)
    REFERENCES agent_wakeup_commitments(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,next_commitment_id)
    REFERENCES agent_wakeup_commitments(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  CHECK((outcome='keep_monitoring')=(next_commitment_id IS NOT NULL)),
  CHECK(next_commitment_id IS DISTINCT FROM commitment_id)
);
ALTER TABLE agent_manager_recheck_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_recheck_results FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_manager_recheck_results FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
REVOKE ALL ON agent_manager_recheck_results FROM PUBLIC,app,authenticated;
-- Append-only: no UPDATE or DELETE grant.
GRANT SELECT,INSERT ON agent_manager_recheck_results TO app;
COMMENT ON TABLE agent_manager_recheck_results IS
  'PLAN68 K06 one immutable result per consumed wakeup occurrence. Holds codes only, no '
  'workload values. K15 purge must delete it before agent_wakeup_commitments.';
