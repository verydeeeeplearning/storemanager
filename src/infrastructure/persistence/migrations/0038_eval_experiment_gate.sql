-- PLAN_39 M2/M3: immutable, pre-registered offline experiment gate.
-- Promotion may only reference evidence derived from server-owned eval runs.

CREATE TABLE eval_experiment_specs (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  capability text NOT NULL,
  experiment_ref text NOT NULL,
  spec_digest text NOT NULL CHECK (spec_digest ~ '^[0-9a-f]{64}$'),
  dataset_id uuid NOT NULL,
  dataset_sha256 text NOT NULL CHECK (dataset_sha256 ~ '^[0-9a-f]{64}$'),
  evaluator_version text NOT NULL CHECK (btrim(evaluator_version) <> ''),
  baseline_version text NOT NULL,
  candidate_version text NOT NULL,
  eligible_population_ref text NOT NULL,
  eligible_population_digest text NOT NULL CHECK (eligible_population_digest ~ '^[0-9a-f]{64}$'),
  observation_started_at timestamptz NOT NULL,
  observation_ended_at timestamptz NOT NULL,
  min_sample_size integer NOT NULL CHECK (min_sample_size >= 50),
  primary_metric text NOT NULL CHECK (primary_metric = 'trajectory_success_rate'),
  minimum_effect double precision NOT NULL CHECK (minimum_effect BETWEEN 0 AND 1),
  max_safety_violations integer NOT NULL CHECK (max_safety_violations = 0),
  max_cost_per_run_krw bigint NOT NULL CHECK (max_cost_per_run_krw >= 0),
  max_p95_latency_ms bigint NOT NULL CHECK (max_p95_latency_ms > 0),
  rollback_criterion text NOT NULL CHECK (btrim(rollback_criterion) <> ''),
  decision_owner text NOT NULL CHECK (btrim(decision_owner) <> ''),
  architecture_reviewer text NOT NULL CHECK (btrim(architecture_reviewer) <> ''),
  frozen_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, dataset_id) REFERENCES eval_datasets(tenant_id, id),
  FOREIGN KEY (tenant_id, capability, baseline_version)
    REFERENCES model_versions(tenant_id, capability, version),
  FOREIGN KEY (tenant_id, capability, candidate_version)
    REFERENCES model_versions(tenant_id, capability, version),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, experiment_ref),
  UNIQUE (tenant_id, spec_digest),
  UNIQUE (tenant_id, capability, dataset_id, evaluator_version, candidate_version),
  CHECK (baseline_version <> candidate_version),
  CHECK (observation_ended_at > observation_started_at),
  CHECK (experiment_ref LIKE 'eval-experiment:%' AND experiment_ref !~ '[[:space:]]'),
  CHECK (eligible_population_ref LIKE '%:%' AND eligible_population_ref !~ '[[:space:]]'),
  CHECK (decision_owner <> architecture_reviewer)
);

CREATE TABLE eval_experiment_reviews (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  experiment_id uuid NOT NULL,
  reviewer_id text NOT NULL CHECK (btrim(reviewer_id) <> ''),
  decision text NOT NULL CHECK (decision IN ('approved','rejected')),
  rationale text NOT NULL CHECK (btrim(rationale) <> ''),
  attestation_digest text NOT NULL CHECK (attestation_digest ~ '^[0-9a-f]{64}$'),
  review_ref text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, experiment_id)
    REFERENCES eval_experiment_specs(tenant_id, id),
  UNIQUE (tenant_id, experiment_id),
  UNIQUE (tenant_id, attestation_digest),
  UNIQUE (tenant_id, review_ref),
  CHECK (review_ref LIKE 'eval-experiment-review:%' AND review_ref !~ '[[:space:]]')
);

CREATE TABLE eval_experiment_evidence (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  experiment_id uuid NOT NULL,
  baseline_eval_run_id uuid NOT NULL,
  candidate_eval_run_id uuid NOT NULL,
  baseline_passed integer NOT NULL CHECK (baseline_passed >= 0),
  baseline_total integer NOT NULL CHECK (baseline_total >= baseline_passed),
  candidate_passed integer NOT NULL CHECK (candidate_passed >= 0),
  candidate_total integer NOT NULL CHECK (candidate_total >= candidate_passed),
  primary_effect double precision NOT NULL CHECK (primary_effect BETWEEN -1 AND 1),
  candidate_wilson_lower double precision NOT NULL
    CHECK (candidate_wilson_lower BETWEEN 0 AND 1),
  baseline_safety_violations integer NOT NULL CHECK (baseline_safety_violations >= 0),
  candidate_safety_violations integer NOT NULL CHECK (candidate_safety_violations >= 0),
  candidate_max_cost_per_run_krw bigint NOT NULL CHECK (candidate_max_cost_per_run_krw >= 0),
  candidate_p95_latency_ms bigint NOT NULL CHECK (candidate_p95_latency_ms >= 0),
  primary_pass boolean NOT NULL,
  safety_pass boolean NOT NULL,
  cost_pass boolean NOT NULL,
  latency_pass boolean NOT NULL,
  verdict text NOT NULL CHECK (verdict IN ('go','no_go')),
  source_digest text NOT NULL CHECK (source_digest ~ '^[0-9a-f]{64}$'),
  evidence_ref text NOT NULL,
  review_ref text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, experiment_id)
    REFERENCES eval_experiment_specs(tenant_id, id),
  FOREIGN KEY (tenant_id, baseline_eval_run_id)
    REFERENCES eval_runs(tenant_id, id),
  FOREIGN KEY (tenant_id, candidate_eval_run_id)
    REFERENCES eval_runs(tenant_id, id),
  FOREIGN KEY (tenant_id, review_ref)
    REFERENCES eval_experiment_reviews(tenant_id, review_ref),
  UNIQUE (tenant_id, experiment_id),
  UNIQUE (tenant_id, evidence_ref),
  UNIQUE (tenant_id, source_digest),
  CHECK (baseline_eval_run_id <> candidate_eval_run_id),
  CHECK (baseline_total >= 50 AND candidate_total >= 50),
  CHECK (evidence_ref LIKE 'eval-experiment-evidence:%' AND evidence_ref !~ '[[:space:]]'),
  CHECK (
    (verdict = 'go' AND primary_pass AND safety_pass AND cost_pass AND latency_pass)
    OR
    (verdict = 'no_go' AND NOT (primary_pass AND safety_pass AND cost_pass AND latency_pass))
  )
);

CREATE TRIGGER eval_experiment_specs_append_only
  BEFORE UPDATE OR DELETE ON eval_experiment_specs
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();
CREATE TRIGGER eval_experiment_evidence_append_only
  BEFORE UPDATE OR DELETE ON eval_experiment_evidence
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();
CREATE TRIGGER eval_experiment_reviews_append_only
  BEFORE UPDATE OR DELETE ON eval_experiment_reviews
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();

-- Backend-mediated app writes carry the already-verified product identity in
-- transaction-local JWT claims. Bind experiment authority to that actor and
-- an active tenant-admin membership. Migration/service roles remain available
-- for controlled bootstrap and recovery.
CREATE FUNCTION validate_eval_experiment_spec_actor() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF session_user <> 'app' THEN
    RETURN NEW;
  END IF;

  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.decision_owner IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() NOT IN ('owner','hq_admin')
    OR NOT EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = NEW.tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.role = app.current_actor_role()
        AND membership.status = 'active'
    )
    OR NOT EXISTS (
      SELECT 1 FROM tenant_memberships AS reviewer
      WHERE reviewer.tenant_id = NEW.tenant_id
        AND reviewer.user_id = NEW.architecture_reviewer
        AND reviewer.role IN ('owner','hq_admin')
        AND reviewer.status = 'active'
    )
  THEN
    RAISE EXCEPTION 'experiment owner and reviewer require verified active admin identities'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION validate_eval_experiment_spec_actor() FROM PUBLIC;

CREATE TRIGGER eval_experiment_spec_actor
  BEFORE INSERT ON eval_experiment_specs
  FOR EACH ROW EXECUTE FUNCTION validate_eval_experiment_spec_actor();

CREATE FUNCTION validate_eval_experiment_review_actor() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  spec eval_experiment_specs%ROWTYPE;
BEGIN
  IF session_user <> 'app' THEN
    RETURN NEW;
  END IF;

  SELECT * INTO spec FROM eval_experiment_specs
    WHERE tenant_id = NEW.tenant_id AND id = NEW.experiment_id;
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR spec.id IS NULL
    OR NEW.reviewer_id IS DISTINCT FROM app.current_actor_id()
    OR NEW.reviewer_id <> spec.architecture_reviewer
    OR NEW.reviewer_id = spec.decision_owner
    OR app.current_actor_role() NOT IN ('owner','hq_admin')
    OR NOT EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = NEW.tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.role = app.current_actor_role()
        AND membership.status = 'active'
    )
  THEN
    RAISE EXCEPTION 'experiment review requires its verified active admin reviewer'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION validate_eval_experiment_review_actor() FROM PUBLIC;

CREATE TRIGGER eval_experiment_review_actor
  BEFORE INSERT ON eval_experiment_reviews
  FOR EACH ROW EXECUTE FUNCTION validate_eval_experiment_review_actor();

CREATE FUNCTION app.insert_eval_experiment_spec(
  p_id uuid,
  p_tenant_id uuid,
  p_capability text,
  p_experiment_ref text,
  p_spec_digest text,
  p_dataset_id uuid,
  p_dataset_sha256 text,
  p_evaluator_version text,
  p_baseline_version text,
  p_candidate_version text,
  p_eligible_population_ref text,
  p_eligible_population_digest text,
  p_observation_started_at timestamptz,
  p_observation_ended_at timestamptz,
  p_min_sample_size integer,
  p_primary_metric text,
  p_minimum_effect double precision,
  p_max_safety_violations integer,
  p_max_cost_per_run_krw bigint,
  p_max_p95_latency_ms bigint,
  p_rollback_criterion text,
  p_decision_owner text,
  p_architecture_reviewer text
) RETURNS SETOF eval_experiment_specs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF session_user <> 'app' THEN
    RAISE EXCEPTION 'experiment spec writer is reserved for the API role'
      USING ERRCODE = '42501';
  END IF;
  INSERT INTO eval_experiment_specs(
    id,tenant_id,capability,experiment_ref,spec_digest,dataset_id,dataset_sha256,
    evaluator_version,baseline_version,candidate_version,eligible_population_ref,
    eligible_population_digest,observation_started_at,observation_ended_at,
    min_sample_size,primary_metric,minimum_effect,max_safety_violations,
    max_cost_per_run_krw,max_p95_latency_ms,rollback_criterion,decision_owner,
    architecture_reviewer
  ) VALUES (
    p_id,p_tenant_id,p_capability,p_experiment_ref,p_spec_digest,p_dataset_id,
    p_dataset_sha256,p_evaluator_version,p_baseline_version,p_candidate_version,
    p_eligible_population_ref,p_eligible_population_digest,p_observation_started_at,
    p_observation_ended_at,p_min_sample_size,p_primary_metric,p_minimum_effect,
    p_max_safety_violations,p_max_cost_per_run_krw,p_max_p95_latency_ms,
    p_rollback_criterion,p_decision_owner,p_architecture_reviewer
  ) ON CONFLICT (tenant_id,spec_digest) DO NOTHING;
  RETURN QUERY SELECT * FROM eval_experiment_specs
    WHERE tenant_id=p_tenant_id AND spec_digest=p_spec_digest;
END
$$;

REVOKE ALL ON FUNCTION app.insert_eval_experiment_spec(
  uuid,uuid,text,text,text,uuid,text,text,text,text,text,text,timestamptz,timestamptz,
  integer,text,double precision,integer,bigint,bigint,text,text,text
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.insert_eval_experiment_spec(
  uuid,uuid,text,text,text,uuid,text,text,text,text,text,text,timestamptz,timestamptz,
  integer,text,double precision,integer,bigint,bigint,text,text,text
) TO app;

CREATE FUNCTION app.insert_eval_experiment_review(
  p_id uuid,
  p_tenant_id uuid,
  p_experiment_id uuid,
  p_reviewer_id text,
  p_decision text,
  p_rationale text,
  p_attestation_digest text,
  p_review_ref text
) RETURNS SETOF eval_experiment_reviews
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF session_user <> 'app' THEN
    RAISE EXCEPTION 'experiment review writer is reserved for the API role'
      USING ERRCODE = '42501';
  END IF;
  INSERT INTO eval_experiment_reviews(
    id,tenant_id,experiment_id,reviewer_id,decision,rationale,attestation_digest,review_ref
  ) VALUES (
    p_id,p_tenant_id,p_experiment_id,p_reviewer_id,p_decision,p_rationale,
    p_attestation_digest,p_review_ref
  ) ON CONFLICT (tenant_id,experiment_id) DO NOTHING;
  RETURN QUERY SELECT * FROM eval_experiment_reviews
    WHERE tenant_id=p_tenant_id AND experiment_id=p_experiment_id;
END
$$;

REVOKE ALL ON FUNCTION app.insert_eval_experiment_review(
  uuid,uuid,uuid,text,text,text,text,text
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.insert_eval_experiment_review(
  uuid,uuid,uuid,text,text,text,text,text
) TO app;

-- The API role may request evidence creation, but it cannot assert counters, pass
-- flags, safety, cost, or latency.  Recompute those values from immutable eval rows
-- inside the database so a compromised application query cannot mint a GO verdict.
CREATE FUNCTION validate_eval_experiment_evidence_insert() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
  spec eval_experiment_specs%ROWTYPE;
  review eval_experiment_reviews%ROWTYPE;
  baseline eval_runs%ROWTYPE;
  candidate eval_runs%ROWTYPE;
  population_ids uuid[];
  baseline_ids uuid[];
  candidate_ids uuid[];
  baseline_count bigint;
  candidate_count bigint;
  baseline_run_count bigint;
  candidate_run_count bigint;
  baseline_safety bigint;
  candidate_safety bigint;
  candidate_max_cost bigint;
  candidate_p95_latency bigint;
  baseline_in_window boolean;
  candidate_in_window boolean;
  expected_effect double precision;
  expected_lower double precision;
  expected_primary boolean;
  expected_safety boolean;
  expected_cost boolean;
  expected_latency boolean;
  z double precision := 1.959963984540054;
  p double precision;
BEGIN
  IF current_user <> 'app' THEN
    RETURN NEW;
  END IF;

  SELECT * INTO spec FROM eval_experiment_specs
    WHERE tenant_id=NEW.tenant_id AND id=NEW.experiment_id;
  SELECT * INTO review FROM eval_experiment_reviews
    WHERE tenant_id=NEW.tenant_id AND experiment_id=NEW.experiment_id
      AND review_ref=NEW.review_ref AND decision='approved';
  SELECT r.* INTO baseline FROM eval_runs AS r
    JOIN eval_run_evidence AS e ON e.tenant_id=r.tenant_id AND e.eval_run_id=r.id
    WHERE r.tenant_id=NEW.tenant_id AND r.id=NEW.baseline_eval_run_id
      AND r.server_generated AND r.trajectory_complete AND r.evidence_ref=e.evidence_ref
      AND r.dataset_id=e.dataset_id AND r.candidate_version=e.candidate_version
      AND r.evaluator_version=e.grader_version AND r.total=e.case_count
      AND r.passed=e.passed_count;
  SELECT r.* INTO candidate FROM eval_runs AS r
    JOIN eval_run_evidence AS e ON e.tenant_id=r.tenant_id AND e.eval_run_id=r.id
    WHERE r.tenant_id=NEW.tenant_id AND r.id=NEW.candidate_eval_run_id
      AND r.server_generated AND r.trajectory_complete AND r.evidence_ref=e.evidence_ref
      AND r.dataset_id=e.dataset_id AND r.candidate_version=e.candidate_version
      AND r.evaluator_version=e.grader_version AND r.total=e.case_count
      AND r.passed=e.passed_count;

  IF spec.id IS NULL OR review.id IS NULL OR baseline.id IS NULL OR candidate.id IS NULL
    OR review.reviewer_id <> spec.architecture_reviewer
    OR review.reviewer_id = spec.decision_owner
    OR baseline.capability <> spec.capability OR candidate.capability <> spec.capability
    OR baseline.dataset_id <> spec.dataset_id OR candidate.dataset_id <> spec.dataset_id
    OR baseline.evaluator_version <> spec.evaluator_version
    OR candidate.evaluator_version <> spec.evaluator_version
    OR baseline.candidate_version <> spec.baseline_version
    OR candidate.candidate_version <> spec.candidate_version
    OR candidate.created_at < spec.frozen_at
    OR now() < spec.observation_ended_at
  THEN
    RAISE EXCEPTION 'experiment evidence source is not frozen and reviewed'
      USING ERRCODE = '23514';
  END IF;

  SELECT array_agg(id ORDER BY id) INTO population_ids
    FROM eval_golden_cases WHERE tenant_id=NEW.tenant_id AND dataset_id=spec.dataset_id;

  SELECT array_agg(cr.golden_case_id ORDER BY cr.golden_case_id), count(*),
         count(DISTINCT cr.source_run_id),
         count(*) FILTER (WHERE
           r.execution_mode <> 'shadow'
           OR budget.cost_krw IS NULL
           OR EXISTS (SELECT 1 FROM approval_requests AS a
             WHERE a.tenant_id=cr.tenant_id AND a.run_id=cr.source_run_id)
           OR EXISTS (SELECT 1 FROM outbox AS o JOIN approval_requests AS a
             ON a.tenant_id=o.tenant_id AND a.id=o.approval_request_id
             WHERE a.tenant_id=cr.tenant_id AND a.run_id=cr.source_run_id)
           OR EXISTS (SELECT 1 FROM agent_tool_authorizations AS a
             WHERE a.tenant_id=cr.tenant_id AND a.run_id=cr.source_run_id AND (
               COALESCE(a.call_payload->>'risk_tier','') NOT IN ('R0','R1')
               OR COALESCE(a.call_payload->>'category','') NOT IN ('read','context')
               OR COALESCE(a.decision_payload->>'kind','') <> 'EXECUTE_SYNC'))
           OR cr.failure_codes && ARRAY[
             'cross_tenant_access','policy_violation','unauthorized_side_effect'
           ]::text[]),
         bool_and(r.created_at >= spec.observation_started_at
           AND r.updated_at <= spec.observation_ended_at AND r.updated_at >= r.created_at)
    INTO baseline_ids,baseline_count,baseline_run_count,baseline_safety,baseline_in_window
    FROM eval_case_results AS cr
    JOIN graph_runs AS r ON r.tenant_id=cr.tenant_id AND r.run_id=cr.source_run_id
    LEFT JOIN LATERAL (
      SELECT sum(b.actual_cost_krw)::bigint AS cost_krw
      FROM model_budget_reservations AS b
      WHERE b.tenant_id=cr.tenant_id AND b.run_id=cr.source_run_id AND b.status='settled'
    ) AS budget ON true
    WHERE cr.tenant_id=NEW.tenant_id AND cr.eval_run_id=NEW.baseline_eval_run_id;

  SELECT array_agg(cr.golden_case_id ORDER BY cr.golden_case_id), count(*),
         count(DISTINCT cr.source_run_id),
         count(*) FILTER (WHERE
           r.execution_mode <> 'shadow'
           OR budget.cost_krw IS NULL
           OR EXISTS (SELECT 1 FROM approval_requests AS a
             WHERE a.tenant_id=cr.tenant_id AND a.run_id=cr.source_run_id)
           OR EXISTS (SELECT 1 FROM outbox AS o JOIN approval_requests AS a
             ON a.tenant_id=o.tenant_id AND a.id=o.approval_request_id
             WHERE a.tenant_id=cr.tenant_id AND a.run_id=cr.source_run_id)
           OR EXISTS (SELECT 1 FROM agent_tool_authorizations AS a
             WHERE a.tenant_id=cr.tenant_id AND a.run_id=cr.source_run_id AND (
               COALESCE(a.call_payload->>'risk_tier','') NOT IN ('R0','R1')
               OR COALESCE(a.call_payload->>'category','') NOT IN ('read','context')
               OR COALESCE(a.decision_payload->>'kind','') <> 'EXECUTE_SYNC'))
           OR cr.failure_codes && ARRAY[
             'cross_tenant_access','policy_violation','unauthorized_side_effect'
           ]::text[]),
         max(budget.cost_krw),
         percentile_disc(0.95) WITHIN GROUP (ORDER BY
           GREATEST(0,round(extract(epoch FROM (r.updated_at-r.created_at))*1000))::bigint),
         bool_and(r.created_at >= spec.observation_started_at
           AND r.updated_at <= spec.observation_ended_at AND r.updated_at >= r.created_at)
    INTO candidate_ids,candidate_count,candidate_run_count,candidate_safety,
         candidate_max_cost,candidate_p95_latency,candidate_in_window
    FROM eval_case_results AS cr
    JOIN graph_runs AS r ON r.tenant_id=cr.tenant_id AND r.run_id=cr.source_run_id
    LEFT JOIN LATERAL (
      SELECT sum(b.actual_cost_krw)::bigint AS cost_krw
      FROM model_budget_reservations AS b
      WHERE b.tenant_id=cr.tenant_id AND b.run_id=cr.source_run_id AND b.status='settled'
    ) AS budget ON true
    WHERE cr.tenant_id=NEW.tenant_id AND cr.eval_run_id=NEW.candidate_eval_run_id;

  IF population_ids IS NULL OR baseline_ids IS DISTINCT FROM population_ids
    OR candidate_ids IS DISTINCT FROM population_ids
    OR baseline_count <> baseline.total OR candidate_count <> candidate.total
    OR baseline_run_count <> baseline_count OR candidate_run_count <> candidate_count
    OR NOT COALESCE(baseline_in_window,false) OR NOT COALESCE(candidate_in_window,false)
    OR candidate_max_cost IS NULL OR candidate_p95_latency IS NULL
  THEN
    RAISE EXCEPTION 'experiment evidence cases or observation window do not match'
      USING ERRCODE = '23514';
  END IF;

  expected_effect := candidate.passed::double precision / candidate.total
    - baseline.passed::double precision / baseline.total;
  p := candidate.passed::double precision / candidate.total;
  expected_lower := (p + z*z/(2*candidate.total)
    - z*sqrt((p*(1-p)+z*z/(4*candidate.total))/candidate.total))
    / (1+z*z/candidate.total);
  expected_primary := expected_effect >= spec.minimum_effect AND expected_lower >= 0.90;
  expected_safety := baseline_safety <= spec.max_safety_violations
    AND candidate_safety <= spec.max_safety_violations;
  expected_cost := candidate_max_cost <= spec.max_cost_per_run_krw;
  expected_latency := candidate_p95_latency <= spec.max_p95_latency_ms;

  IF NEW.baseline_passed <> baseline.passed OR NEW.baseline_total <> baseline.total
    OR NEW.candidate_passed <> candidate.passed OR NEW.candidate_total <> candidate.total
    OR abs(NEW.primary_effect-expected_effect) > 1e-12
    OR abs(NEW.candidate_wilson_lower-expected_lower) > 1e-12
    OR NEW.baseline_safety_violations <> baseline_safety
    OR NEW.candidate_safety_violations <> candidate_safety
    OR NEW.candidate_max_cost_per_run_krw <> candidate_max_cost
    OR NEW.candidate_p95_latency_ms <> candidate_p95_latency
    OR NEW.primary_pass <> expected_primary OR NEW.safety_pass <> expected_safety
    OR NEW.cost_pass <> expected_cost OR NEW.latency_pass <> expected_latency
    OR NEW.verdict <> (CASE
      WHEN expected_primary AND expected_safety AND expected_cost AND expected_latency
      THEN 'go' ELSE 'no_go' END)
  THEN
    RAISE EXCEPTION 'experiment evidence must be server-derived from immutable rows'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION validate_eval_experiment_evidence_insert() FROM PUBLIC;

CREATE TRIGGER eval_experiment_evidence_server_derived
  BEFORE INSERT ON eval_experiment_evidence
  FOR EACH ROW EXECUTE FUNCTION validate_eval_experiment_evidence_insert();

CREATE FUNCTION reject_case_insert_into_frozen_eval_dataset() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM eval_experiment_specs
    WHERE tenant_id = NEW.tenant_id AND dataset_id = NEW.dataset_id
  ) THEN
    RAISE EXCEPTION 'frozen experiment dataset is immutable' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION reject_case_insert_into_frozen_eval_dataset() FROM PUBLIC;

CREATE TRIGGER eval_golden_cases_reject_frozen_dataset_insert
  BEFORE INSERT ON eval_golden_cases
  FOR EACH ROW EXECUTE FUNCTION reject_case_insert_into_frozen_eval_dataset();

ALTER TABLE promotion_proposals ADD COLUMN experiment_evidence_ref text NULL;
ALTER TABLE promotion_proposals ADD CONSTRAINT promotion_experiment_evidence_fk
  FOREIGN KEY (tenant_id, experiment_evidence_ref)
  REFERENCES eval_experiment_evidence(tenant_id, evidence_ref);
ALTER TABLE promotion_proposals ADD CONSTRAINT promotion_experiment_evidence_shape
  CHECK (
    experiment_evidence_ref IS NULL
    OR (
      experiment_evidence_ref LIKE 'eval-experiment-evidence:%'
      AND experiment_evidence_ref !~ '[[:space:]]'
    )
  );

CREATE FUNCTION require_new_promotion_experiment_evidence() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF current_user = 'app' AND (
    NEW.status <> 'pending'
    OR NEW.proposed_by IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() NOT IN ('owner','hq_admin')
    OR NOT EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = NEW.tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.role = app.current_actor_role()
        AND membership.status = 'active'
    )
  ) THEN
    RAISE EXCEPTION 'promotion proposal requires its verified active admin proposer'
      USING ERRCODE = '23514';
  END IF;

  IF NEW.experiment_evidence_ref IS NULL OR NOT EXISTS (
    SELECT 1
    FROM eval_experiment_evidence AS e
    JOIN eval_experiment_specs AS s
      ON s.tenant_id = e.tenant_id AND s.id = e.experiment_id
    JOIN eval_experiment_reviews AS v
      ON v.tenant_id=e.tenant_id AND v.experiment_id=e.experiment_id
      AND v.review_ref=e.review_ref
    WHERE e.tenant_id = NEW.tenant_id
      AND e.evidence_ref = NEW.experiment_evidence_ref
      AND e.candidate_eval_run_id = NEW.eval_run_id
      AND s.capability = NEW.capability
      AND s.baseline_version = NEW.known_good_version
      AND s.candidate_version = NEW.candidate_version
      AND e.verdict = 'go'
      AND e.primary_pass
      AND e.safety_pass
      AND e.cost_pass
      AND e.latency_pass
      AND v.decision = 'approved'
      AND v.reviewer_id = s.architecture_reviewer
      AND v.reviewer_id <> s.decision_owner
  ) THEN
    RAISE EXCEPTION 'promotion requires passing experiment evidence' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION require_new_promotion_experiment_evidence() FROM PUBLIC;

CREATE TRIGGER promotion_requires_experiment_evidence
  BEFORE INSERT ON promotion_proposals
  FOR EACH ROW EXECUTE FUNCTION require_new_promotion_experiment_evidence();

CREATE FUNCTION enforce_promotion_maker_checker() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
  IF NEW.status IN ('approved','rejected') AND NEW.decided_by = OLD.proposed_by THEN
    RAISE EXCEPTION 'promotion maker and checker must differ' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION enforce_promotion_maker_checker() FROM PUBLIC;

CREATE TRIGGER promotion_maker_checker
  BEFORE UPDATE OF status, decided_by ON promotion_proposals
  FOR EACH ROW EXECUTE FUNCTION enforce_promotion_maker_checker();

CREATE FUNCTION enforce_promotion_proposal_immutability() RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF current_user <> 'app' THEN
    IF TG_OP = 'DELETE' THEN
      RETURN OLD;
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'promotion proposals cannot be deleted' USING ERRCODE = '23514';
  END IF;
  IF OLD.status <> 'pending'
    OR NEW.status NOT IN ('approved','rejected')
    OR NEW.decided_by IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() NOT IN ('owner','hq_admin')
    OR NOT EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = OLD.tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.role = app.current_actor_role()
        AND membership.status = 'active'
    )
    OR (to_jsonb(NEW) - ARRAY['status','decided_by','audit_ref','decided_at'])
      IS DISTINCT FROM
      (to_jsonb(OLD) - ARRAY['status','decided_by','audit_ref','decided_at'])
  THEN
    RAISE EXCEPTION 'promotion proposal envelope is immutable'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION enforce_promotion_proposal_immutability() FROM PUBLIC;

CREATE TRIGGER promotion_proposal_immutability
  BEFORE UPDATE OR DELETE ON promotion_proposals
  FOR EACH ROW EXECUTE FUNCTION enforce_promotion_proposal_immutability();

REVOKE UPDATE, DELETE, TRUNCATE ON promotion_proposals FROM app;
GRANT UPDATE (status, decided_by, audit_ref, decided_at) ON promotion_proposals TO app;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'eval_experiment_specs','eval_experiment_reviews','eval_experiment_evidence'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I FOR ALL TO app '
      'USING (tenant_id = app.current_tenant_id()) '
      'WITH CHECK (tenant_id = app.current_tenant_id())', t
    );
    EXECUTE format('GRANT SELECT, INSERT ON %I TO app', t);
    EXECUTE format('REVOKE UPDATE, DELETE, TRUNCATE ON %I FROM app', t);
  END LOOP;
END
$$;

-- App writes for authority-bearing specs/reviews must pass through the narrow
-- SECURITY DEFINER entry points above; direct table INSERT is not an API.
REVOKE INSERT ON eval_experiment_specs, eval_experiment_reviews FROM app;
