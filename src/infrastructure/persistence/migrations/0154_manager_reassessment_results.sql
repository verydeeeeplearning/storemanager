-- PLAN68 K08-A: one immutable result per consumed reassessment occurrence.
--
-- A reassessment run records what it decided in the same transaction that applies it: the new
-- Case decision it selected, the person it handed the case to, or the reassessment it reserved
-- again because the facts changed while the model judged. The row also keeps the model's final
-- candidate (codes and opaque refs only) and the record of the tool calls the run made, so a
-- reviewer can see which real tool results a decision followed. A re-driven run finds the row
-- and never calls the model a second time. Earlier selected rows give the repeated-action rule
-- its history.

CREATE TABLE agent_manager_reassessment_results (
  tenant_id uuid NOT NULL,
  commitment_id uuid NOT NULL,
  case_id uuid NOT NULL,
  -- NULL when the occurrence was handed over before a run was linked.
  run_id uuid NULL,
  outcome text NOT NULL CHECK(outcome IN ('selected','escalated','reserved_again','closed')),
  reason_code text NOT NULL CHECK(reason_code ~ '^[a-z][a-z0-9_]{0,63}$'),
  decision_id uuid NULL,
  next_commitment_id uuid NULL,
  input_sha256 text NULL CHECK(input_sha256 IS NULL OR input_sha256 ~ '^[0-9a-f]{64}$'),
  -- Codes and opaque refs only; no workload values.
  candidate jsonb NULL
    CHECK(candidate IS NULL OR (jsonb_typeof(candidate)='object' AND pg_column_size(candidate)<16384)),
  tool_calls jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK(jsonb_typeof(tool_calls)='array' AND jsonb_array_length(tool_calls)<=32),
  decided_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,commitment_id)
    REFERENCES agent_wakeup_commitments(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,next_commitment_id)
    REFERENCES agent_wakeup_commitments(tenant_id,commitment_id),
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  CHECK((outcome='selected')=(decision_id IS NOT NULL)),
  CHECK((outcome='reserved_again')=(next_commitment_id IS NOT NULL)),
  CHECK(next_commitment_id IS DISTINCT FROM commitment_id),
  CHECK(outcome<>'selected' OR (candidate IS NOT NULL AND run_id IS NOT NULL))
);
CREATE INDEX agent_manager_reassessment_results_case
  ON agent_manager_reassessment_results(tenant_id,case_id,decided_at);
ALTER TABLE agent_manager_reassessment_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_reassessment_results FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_manager_reassessment_results FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
REVOKE ALL ON agent_manager_reassessment_results FROM PUBLIC,app,authenticated;
-- Append-only: no UPDATE or DELETE grant.
GRANT SELECT,INSERT ON agent_manager_reassessment_results TO app;
COMMENT ON TABLE agent_manager_reassessment_results IS
  'PLAN68 K08-A one immutable result per consumed reassessment occurrence: decision, handover '
  'or new reservation, the final candidate codes and the tool call record. K15 purge must '
  'delete it before agent_wakeup_commitments.';

-- The heartbeat backlog counts due reassessments too: the same tick stage claims them, so a
-- waiting reassessment is a waiting worker. Only the purpose filter differs from 0149
-- (diff-checked); search_path already ends in pg_temp there. The existing grant to
-- manager_message_maintenance is kept by REPLACE.
CREATE OR REPLACE FUNCTION app.record_manager_worker_heartbeat(p_success boolean)
RETURNS agent_manager_worker_heartbeats
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE
  now_at timestamptz := clock_timestamp();
  leases integer;
  oldest timestamptz;
  saved agent_manager_worker_heartbeats;
BEGIN
  IF p_success IS NULL THEN
    RAISE EXCEPTION 'heartbeat success must be explicit' USING ERRCODE='22004';
  END IF;
  SELECT (SELECT count(*) FROM agent_message_processing
            WHERE status='processing' AND lease_until>now_at)
       + (SELECT count(*) FROM agent_wakeup_claims
            WHERE status='claimed' AND lease_until>now_at)
    INTO leases;
  SELECT min(due) INTO oldest FROM (
    SELECT p.available_at AS due FROM agent_message_processing p
      WHERE p.status IN ('pending','processing') AND p.available_at<=now_at
    UNION ALL
    SELECT w.due_at FROM agent_wakeup_commitments w
      LEFT JOIN agent_wakeup_claims k
        ON k.tenant_id=w.tenant_id AND k.commitment_id=w.commitment_id
      WHERE w.status='active' AND w.purpose IN ('case_monitoring_recheck','case_reassessment')
        AND w.due_at<=now_at
        -- Same occurrences the claim query hands out again: unclaimed, leased, waiting
        -- for a person, or linked to a run that ended without applying a result.
        AND (k.commitment_id IS NULL OR k.status IN ('claimed','attention')
          OR (k.status='linked' AND EXISTS(SELECT 1 FROM graph_runs r
            WHERE r.tenant_id=k.tenant_id AND r.run_id=k.run_id
              AND r.status IN ('completed','failed','timed_out','budget_exhausted','cancelled',
                'approval_rejected','policy_denied','model_blocked','policy_drift'))))
  ) waiting;
  INSERT INTO agent_manager_worker_heartbeats AS h(
      worker,last_attempt_at,last_success_at,in_flight_leases,oldest_due_wait_seconds)
    VALUES ('manager_tick',now_at,CASE WHEN p_success THEN now_at END,leases,
      CASE WHEN oldest IS NOT NULL THEN floor(extract(epoch FROM now_at-oldest))::integer END)
    ON CONFLICT (worker) DO UPDATE SET
      last_attempt_at=EXCLUDED.last_attempt_at,
      last_success_at=COALESCE(EXCLUDED.last_success_at,h.last_success_at),
      in_flight_leases=EXCLUDED.in_flight_leases,
      oldest_due_wait_seconds=EXCLUDED.oldest_due_wait_seconds
    RETURNING * INTO saved;
  RETURN saved;
END $$;

-- A reassessment run is the second producer of mgr01 Case decisions. The 0140 body is kept
-- except the producer stage condition and a trailing pg_temp in search_path, so a temporary
-- object can never shadow a catalog name (diff-checked); the Python producer check
-- (manager_decision_repository._producer) applies the same rule.
CREATE OR REPLACE FUNCTION app.validate_manager_business_capability_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,public,app,pg_temp AS $$
DECLARE feature text; business text; expected text; required_business text;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM graph_runs g WHERE g.tenant_id=NEW.tenant_id
      AND g.run_id=NEW.producer_run_id AND g.capability=NEW.payload->>'capability_ref') THEN
    RAISE EXCEPTION 'decision runtime capability differs from its producer' USING ERRCODE='23503';
  END IF;
  IF NEW.payload->>'capability_ref'<>'mgr01' THEN RETURN NEW; END IF;
  business:=NEW.payload->>'business_capability_ref';
  IF NEW.subject_kind='intent_draft' THEN
    SELECT r.payload->'payload'->>'feature_id',r.payload->'payload'->>'capability_ref'
      INTO feature,expected FROM agent_intent_revisions r WHERE r.tenant_id=NEW.tenant_id
      AND r.intent_id=NEW.subject_id AND r.draft_version=NEW.subject_version;
  ELSIF NEW.subject_kind='case' THEN
    SELECT c.feature_id,c.primary_capability_id INTO feature,expected FROM manager_cases c
      WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.subject_id;
  ELSE
    RAISE EXCEPTION 'manager responsibility business binding is not assembled' USING ERRCODE='42501';
  END IF;
  required_business:=CASE feature WHEN 'F03' THEN 'peo01' WHEN 'F05' THEN 'mon02' WHEN 'F06' THEN 'mon03' END;
  IF business IS DISTINCT FROM expected OR business IS DISTINCT FROM required_business THEN
    RAISE EXCEPTION 'manager decision business owner differs from its subject' USING ERRCODE='23503';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM graph_runs g WHERE g.tenant_id=NEW.tenant_id
      AND g.run_id=NEW.producer_run_id
      AND g.runtime_identity->'authority_context'->>'manager_feature_id'=feature
      AND ((g.runtime_identity->'authority_context'->>'manager_stage'='plan'
        AND g.runtime_identity->'authority_context'->>'manager_instruction_ref'=
          (CASE feature WHEN 'F03' THEN 'manager.staffing.v1' WHEN 'F05' THEN 'manager.margin.v1'
            WHEN 'F06' THEN 'manager.grants.v1' END))
        -- PLAN68 K08-A: a reassessment run produces only its own Case decision, never a draft
        -- decision and never through an acceptance handoff.
        OR (g.runtime_identity->'authority_context'->>'manager_stage'='reassess'
          AND NEW.subject_kind='case' AND NEW.payload->>'producer_handoff_ref' IS NULL
          AND g.runtime_identity->'authority_context'->>'manager_instruction_ref'=
            (CASE feature WHEN 'F03' THEN 'manager.reassess.staffing.v1'
              WHEN 'F05' THEN 'manager.reassess.margin.v1'
              WHEN 'F06' THEN 'manager.reassess.grants.v1' END)))
      AND g.policy_snapshot->>'data_classification_policy_ref'='manager-dc-v1') THEN
    RAISE EXCEPTION 'manager decision producer workload/profile differs' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
