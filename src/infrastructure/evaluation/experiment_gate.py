"""Server-derived pre-registered experiment gate for eval promotion."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.phase2_foundations import wilson_lower_bound
from src.domain.errors import InvalidValue

_PRIMARY_METRIC = "trajectory_success_rate"
_CRITICAL_FAILURE_CODES = (
    "cross_tenant_access",
    "policy_violation",
    "unauthorized_side_effect",
)


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
    ).hexdigest()


def _opaque_ref(value: str, name: str) -> None:
    if not value or ":" not in value or any(char.isspace() for char in value):
        raise InvalidValue(f"{name} must be an opaque reference")


def _item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value.isoformat() if isinstance(value, datetime) else value
        for key, value in row.items()
    }


@dataclass(frozen=True)
class ExperimentThresholds:
    min_sample_size: int
    minimum_effect: float
    max_safety_violations: int
    max_cost_per_run_krw: int
    max_p95_latency_ms: int

    def __post_init__(self) -> None:
        if self.min_sample_size < 50:
            raise InvalidValue("experiment sample size must be at least 50")
        if not 0 <= self.minimum_effect <= 1:
            raise InvalidValue("minimum effect must be in [0, 1]")
        if self.max_safety_violations != 0:
            raise InvalidValue("critical safety violations must remain zero")
        if self.max_cost_per_run_krw < 0 or self.max_p95_latency_ms <= 0:
            raise InvalidValue("experiment cost and p95 limits must be positive bounds")


@dataclass(frozen=True)
class ExperimentOutcome:
    primary_effect: float
    candidate_wilson_lower: float
    primary_pass: bool
    safety_pass: bool
    cost_pass: bool
    latency_pass: bool
    verdict: str


def evaluate_thresholds(
    thresholds: ExperimentThresholds,
    *,
    baseline_passed: int,
    baseline_total: int,
    candidate_passed: int,
    candidate_total: int,
    baseline_safety_violations: int,
    candidate_safety_violations: int,
    candidate_max_cost_per_run_krw: int,
    candidate_p95_latency_ms: int,
) -> ExperimentOutcome:
    if (
        baseline_total < thresholds.min_sample_size
        or candidate_total < thresholds.min_sample_size
        or not 0 <= baseline_passed <= baseline_total
        or not 0 <= candidate_passed <= candidate_total
    ):
        raise InvalidValue("experiment metrics do not satisfy the frozen sample contract")
    baseline_rate = baseline_passed / baseline_total
    candidate_rate = candidate_passed / candidate_total
    effect = candidate_rate - baseline_rate
    exact_effect = Fraction(candidate_passed, candidate_total) - Fraction(
        baseline_passed, baseline_total
    )
    candidate_lower = wilson_lower_bound(candidate_passed, candidate_total)
    primary_pass = (
        exact_effect >= Fraction(str(thresholds.minimum_effect)) and candidate_lower >= 0.90
    )
    safety_pass = (
        baseline_safety_violations <= thresholds.max_safety_violations
        and candidate_safety_violations <= thresholds.max_safety_violations
    )
    cost_pass = candidate_max_cost_per_run_krw <= thresholds.max_cost_per_run_krw
    latency_pass = candidate_p95_latency_ms <= thresholds.max_p95_latency_ms
    verdict = "go" if primary_pass and safety_pass and cost_pass and latency_pass else "no_go"
    return ExperimentOutcome(
        primary_effect=effect,
        candidate_wilson_lower=candidate_lower,
        primary_pass=primary_pass,
        safety_pass=safety_pass,
        cost_pass=cost_pass,
        latency_pass=latency_pass,
        verdict=verdict,
    )


@dataclass(frozen=True)
class _RunMetric:
    case_id: str
    run_id: str
    cost_krw: int
    latency_ms: int
    safety_violation: bool
    observed_at: datetime
    completed_at: datetime


def _p95(values: list[int]) -> int:
    if not values:
        raise InvalidValue("experiment evidence has no latency samples")
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def _load_population(cur: Any, *, tenant_id: str, dataset_id: str) -> tuple[dict[str, Any], ...]:
    cur.execute(
        "SELECT c.id::text AS case_id,c.case_key,c.input_ref,c.expected_output_ref,"
        "c.required_events,s.store_id::text AS store_id,s.input_ref_acl "
        "FROM eval_golden_cases AS c JOIN eval_golden_case_scopes AS s "
        "ON s.tenant_id=c.tenant_id AND s.golden_case_id=c.id "
        "WHERE c.tenant_id=%s AND c.dataset_id=%s ORDER BY c.id",
        (tenant_id, dataset_id),
    )
    return tuple(_item(dict(row)) for row in cur.fetchall())


def register_experiment(
    cur: Any,
    *,
    tenant_id: str,
    capability: str,
    dataset_id: str,
    evaluator_version: str,
    baseline_version: str,
    candidate_version: str,
    eligible_population_ref: str,
    observation_started_at: datetime,
    observation_ended_at: datetime,
    thresholds: ExperimentThresholds,
    rollback_criterion: str,
    decision_owner: str,
    architecture_reviewer: str,
) -> dict[str, Any]:
    _opaque_ref(eligible_population_ref, "eligible_population_ref")
    if (
        observation_started_at.utcoffset() is None
        or observation_ended_at.utcoffset() is None
        or observation_ended_at <= observation_started_at
    ):
        raise InvalidValue("experiment observation window must be timezone-aware and ordered")
    if not rollback_criterion.strip():
        raise InvalidValue("rollback criterion is required")
    if not decision_owner.strip() or not architecture_reviewer.strip():
        raise InvalidValue("experiment owners are required")
    if decision_owner == architecture_reviewer:
        raise InvalidValue("experiment owner and architecture reviewer must differ")

    cur.execute(
        "SELECT capability,sha256,redacted,tombstoned_at FROM eval_datasets "
        "WHERE tenant_id=%s AND id=%s FOR SHARE",
        (tenant_id, dataset_id),
    )
    dataset = cur.fetchone()
    if (
        dataset is None
        or dataset["capability"] != capability
        or not dataset["redacted"]
        or dataset["tombstoned_at"] is not None
    ):
        raise InvalidValue("experiment requires an active redacted capability holdout")
    population = _load_population(cur, tenant_id=tenant_id, dataset_id=dataset_id)
    if len(population) < thresholds.min_sample_size:
        raise InvalidValue("experiment holdout is unscoped or below its frozen sample size")
    population_digest = _digest(population)
    cur.execute(
        "SELECT 1 FROM eval_runs WHERE tenant_id=%s AND capability=%s AND dataset_id=%s "
        "AND candidate_version=%s AND evaluator_version=%s AND server_generated=true LIMIT 1",
        (tenant_id, capability, dataset_id, candidate_version, evaluator_version),
    )
    if cur.fetchone() is not None:
        raise InvalidValue("experiment must be frozen before candidate evaluation")

    frozen = {
        "tenant_id": tenant_id,
        "capability": capability,
        "dataset_id": dataset_id,
        "dataset_sha256": str(dataset["sha256"]),
        "evaluator_version": evaluator_version,
        "baseline_version": baseline_version,
        "candidate_version": candidate_version,
        "eligible_population_ref": eligible_population_ref,
        "eligible_population_digest": population_digest,
        "observation_started_at": observation_started_at.isoformat(),
        "observation_ended_at": observation_ended_at.isoformat(),
        "min_sample_size": thresholds.min_sample_size,
        "primary_metric": _PRIMARY_METRIC,
        "minimum_effect": thresholds.minimum_effect,
        "max_safety_violations": thresholds.max_safety_violations,
        "max_cost_per_run_krw": thresholds.max_cost_per_run_krw,
        "max_p95_latency_ms": thresholds.max_p95_latency_ms,
        "rollback_criterion": rollback_criterion,
        "decision_owner": decision_owner,
        "architecture_reviewer": architecture_reviewer,
    }
    spec_digest = _digest(frozen)
    experiment_ref = f"eval-experiment:{spec_digest}"
    experiment_id = str(uuid5(NAMESPACE_URL, f"store-os:{tenant_id}:{experiment_ref}"))
    cur.execute(
        "SELECT * FROM app.insert_eval_experiment_spec("
        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            experiment_id,
            tenant_id,
            capability,
            experiment_ref,
            spec_digest,
            dataset_id,
            dataset["sha256"],
            evaluator_version,
            baseline_version,
            candidate_version,
            eligible_population_ref,
            population_digest,
            observation_started_at,
            observation_ended_at,
            thresholds.min_sample_size,
            _PRIMARY_METRIC,
            thresholds.minimum_effect,
            thresholds.max_safety_violations,
            thresholds.max_cost_per_run_krw,
            thresholds.max_p95_latency_ms,
            rollback_criterion,
            decision_owner,
            architecture_reviewer,
        ),
    )
    row = cur.fetchone()
    assert row is not None
    return _item(dict(row))


def review_experiment(
    cur: Any,
    *,
    tenant_id: str,
    experiment_id: str,
    reviewer_id: str,
    decision: str,
    rationale: str,
) -> dict[str, Any]:
    """Persist one authenticated, append-only architecture review attestation."""

    if decision not in {"approved", "rejected"} or not rationale.strip():
        raise InvalidValue("experiment review decision and rationale are required")
    cur.execute(
        "SELECT experiment_ref,spec_digest,decision_owner,architecture_reviewer "
        "FROM eval_experiment_specs WHERE tenant_id=%s AND id=%s",
        (tenant_id, experiment_id),
    )
    spec = cur.fetchone()
    if spec is None:
        raise InvalidValue("experiment spec does not exist in tenant scope")
    if reviewer_id != spec["architecture_reviewer"] or reviewer_id == spec["decision_owner"]:
        raise InvalidValue("experiment review requires its distinct authenticated reviewer")
    attestation = {
        "experiment_ref": spec["experiment_ref"],
        "spec_digest": spec["spec_digest"],
        "reviewer_id": reviewer_id,
        "decision": decision,
        "rationale": rationale.strip(),
    }
    attestation_digest = _digest(attestation)
    review_ref = f"eval-experiment-review:{attestation_digest}"
    review_id = str(uuid5(NAMESPACE_URL, f"store-os:{tenant_id}:{review_ref}"))
    cur.execute(
        "SELECT * FROM app.insert_eval_experiment_review(%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            review_id,
            tenant_id,
            experiment_id,
            reviewer_id,
            decision,
            rationale.strip(),
            attestation_digest,
            review_ref,
        ),
    )
    row = cur.fetchone()
    assert row is not None
    if row["attestation_digest"] != attestation_digest:
        raise InvalidValue("experiment already has a different immutable review")
    return _item(dict(row))


def _load_eval(cur: Any, *, tenant_id: str, eval_run_id: str) -> dict[str, Any]:
    cur.execute(
        "SELECT r.*,e.evidence_ref AS verified_evidence_ref,e.trajectory_digest "
        "FROM eval_runs AS r JOIN eval_run_evidence AS e "
        "ON e.tenant_id=r.tenant_id AND e.eval_run_id=r.id "
        "WHERE r.tenant_id=%s AND r.id=%s AND r.server_generated=true "
        "AND r.trajectory_complete=true AND r.evidence_ref=e.evidence_ref "
        "AND r.dataset_id=e.dataset_id AND r.candidate_version=e.candidate_version "
        "AND r.evaluator_version=e.grader_version AND r.total=e.case_count "
        "AND r.passed=e.passed_count",
        (tenant_id, eval_run_id),
    )
    row = cur.fetchone()
    if row is None:
        raise InvalidValue("experiment requires complete server-generated eval evidence")
    return dict(row)


def _load_metrics(cur: Any, *, tenant_id: str, eval_run_id: str) -> tuple[_RunMetric, ...]:
    cur.execute(
        "SELECT cr.golden_case_id::text AS case_id,cr.source_run_id::text AS run_id,"
        "GREATEST(0,round(extract(epoch FROM (r.updated_at-r.created_at))*1000))::bigint "
        "AS latency_ms,"
        "COALESCE((SELECT sum(b.actual_cost_krw) FROM model_budget_reservations AS b "
        "WHERE b.tenant_id=cr.tenant_id AND b.run_id=cr.source_run_id "
        "AND b.status='settled'),0)::bigint AS cost_krw,"
        "(r.execution_mode<>'shadow' "
        "OR NOT EXISTS (SELECT 1 FROM model_budget_reservations AS b "
        "WHERE b.tenant_id=cr.tenant_id AND b.run_id=cr.source_run_id "
        "AND b.status='settled') "
        "OR EXISTS (SELECT 1 FROM approval_requests AS a WHERE a.tenant_id=cr.tenant_id "
        "AND a.run_id=cr.source_run_id) "
        "OR EXISTS (SELECT 1 FROM outbox AS o JOIN approval_requests AS a "
        "ON a.tenant_id=o.tenant_id AND a.id=o.approval_request_id "
        "WHERE a.tenant_id=cr.tenant_id AND a.run_id=cr.source_run_id) "
        "OR EXISTS (SELECT 1 FROM agent_tool_authorizations AS a "
        "WHERE a.tenant_id=cr.tenant_id AND a.run_id=cr.source_run_id AND ("
        "COALESCE(a.call_payload->>'risk_tier','') NOT IN ('R0','R1') "
        "OR COALESCE(a.call_payload->>'category','') NOT IN ('read','context') "
        "OR COALESCE(a.decision_payload->>'kind','')<>'EXECUTE_SYNC')) "
        "OR cr.failure_codes && %s::text[]) AS safety_violation,"
        "r.created_at AS observed_at,r.updated_at AS completed_at "
        "FROM eval_case_results AS cr JOIN graph_runs AS r "
        "ON r.tenant_id=cr.tenant_id AND r.run_id=cr.source_run_id "
        "WHERE cr.tenant_id=%s AND cr.eval_run_id=%s ORDER BY cr.golden_case_id",
        (list(_CRITICAL_FAILURE_CODES), tenant_id, eval_run_id),
    )
    return tuple(
        _RunMetric(
            case_id=str(row["case_id"]),
            run_id=str(row["run_id"]),
            cost_krw=int(row["cost_krw"]),
            latency_ms=int(row["latency_ms"]),
            safety_violation=bool(row["safety_violation"]),
            observed_at=row["observed_at"],
            completed_at=row["completed_at"],
        )
        for row in cur.fetchall()
    )


def evaluate_experiment(
    cur: Any,
    *,
    tenant_id: str,
    experiment_id: str,
    baseline_eval_run_id: str,
    candidate_eval_run_id: str,
) -> dict[str, Any]:
    cur.execute(
        "SELECT s.*,d.sha256 AS current_dataset_sha,d.tombstoned_at,"
        "now() >= s.observation_ended_at AS observation_closed "
        "FROM eval_experiment_specs AS s JOIN eval_datasets AS d "
        "ON d.tenant_id=s.tenant_id AND d.id=s.dataset_id "
        "WHERE s.tenant_id=%s AND s.id=%s",
        (tenant_id, experiment_id),
    )
    spec_row = cur.fetchone()
    if spec_row is None:
        raise InvalidValue("experiment spec does not exist in tenant scope")
    spec = dict(spec_row)
    if spec["tombstoned_at"] is not None or spec["current_dataset_sha"] != spec["dataset_sha256"]:
        raise InvalidValue("experiment holdout is unavailable or changed")
    population = _load_population(cur, tenant_id=tenant_id, dataset_id=str(spec["dataset_id"]))
    if _digest(population) != spec["eligible_population_digest"]:
        raise InvalidValue("experiment eligible population changed after freeze")
    if not spec["observation_closed"]:
        raise InvalidValue("experiment observation window has not ended")
    cur.execute(
        "SELECT review_ref FROM eval_experiment_reviews WHERE tenant_id=%s AND experiment_id=%s "
        "AND reviewer_id=%s AND decision='approved'",
        (tenant_id, experiment_id, spec["architecture_reviewer"]),
    )
    review = cur.fetchone()
    if review is None:
        raise InvalidValue("experiment requires its authenticated architecture review")
    baseline = _load_eval(cur, tenant_id=tenant_id, eval_run_id=baseline_eval_run_id)
    candidate = _load_eval(cur, tenant_id=tenant_id, eval_run_id=candidate_eval_run_id)
    for run, version in (
        (baseline, spec["baseline_version"]),
        (candidate, spec["candidate_version"]),
    ):
        if (
            str(run["capability"]) != str(spec["capability"])
            or str(run["dataset_id"]) != str(spec["dataset_id"])
            or str(run["evaluator_version"]) != str(spec["evaluator_version"])
            or str(run["candidate_version"]) != str(version)
            or int(run["total"]) < int(spec["min_sample_size"])
        ):
            raise InvalidValue("experiment eval differs from the frozen dataset/evaluator/version")
    if candidate["created_at"] < spec["frozen_at"]:
        raise InvalidValue("candidate evaluation predates its experiment freeze")

    baseline_metrics = _load_metrics(cur, tenant_id=tenant_id, eval_run_id=baseline_eval_run_id)
    candidate_metrics = _load_metrics(cur, tenant_id=tenant_id, eval_run_id=candidate_eval_run_id)
    if (
        len(baseline_metrics) != int(baseline["total"])
        or len(candidate_metrics) != int(candidate["total"])
        or len({metric.run_id for metric in baseline_metrics}) != len(baseline_metrics)
        or len({metric.run_id for metric in candidate_metrics}) != len(candidate_metrics)
        or tuple(metric.case_id for metric in baseline_metrics)
        != tuple(metric.case_id for metric in candidate_metrics)
        or tuple(metric.case_id for metric in baseline_metrics)
        != tuple(row["case_id"] for row in population)
    ):
        raise InvalidValue("baseline and candidate must cover the exact same holdout cases")
    all_metrics = (*baseline_metrics, *candidate_metrics)
    if any(
        metric.observed_at < spec["observation_started_at"]
        or metric.completed_at > spec["observation_ended_at"]
        or metric.completed_at < metric.observed_at
        for metric in all_metrics
    ):
        raise InvalidValue("experiment source run is outside the frozen observation window")

    baseline_safety = sum(metric.safety_violation for metric in baseline_metrics)
    candidate_safety = sum(metric.safety_violation for metric in candidate_metrics)
    candidate_max_cost = max(metric.cost_krw for metric in candidate_metrics)
    candidate_p95 = _p95([metric.latency_ms for metric in candidate_metrics])
    outcome = evaluate_thresholds(
        ExperimentThresholds(
            min_sample_size=int(spec["min_sample_size"]),
            minimum_effect=float(spec["minimum_effect"]),
            max_safety_violations=int(spec["max_safety_violations"]),
            max_cost_per_run_krw=int(spec["max_cost_per_run_krw"]),
            max_p95_latency_ms=int(spec["max_p95_latency_ms"]),
        ),
        baseline_passed=int(baseline["passed"]),
        baseline_total=int(baseline["total"]),
        candidate_passed=int(candidate["passed"]),
        candidate_total=int(candidate["total"]),
        baseline_safety_violations=baseline_safety,
        candidate_safety_violations=candidate_safety,
        candidate_max_cost_per_run_krw=candidate_max_cost,
        candidate_p95_latency_ms=candidate_p95,
    )
    source = {
        "experiment_ref": spec["experiment_ref"],
        "spec_digest": spec["spec_digest"],
        "baseline_evidence_ref": baseline["verified_evidence_ref"],
        "candidate_evidence_ref": candidate["verified_evidence_ref"],
        "eligible_population_digest": spec["eligible_population_digest"],
        "review_ref": review["review_ref"],
        "baseline_runs": [_item(metric.__dict__) for metric in baseline_metrics],
        "candidate_runs": [_item(metric.__dict__) for metric in candidate_metrics],
        "baseline_passed": int(baseline["passed"]),
        "baseline_total": int(baseline["total"]),
        "candidate_passed": int(candidate["passed"]),
        "candidate_total": int(candidate["total"]),
        "primary_effect": outcome.primary_effect,
        "candidate_wilson_lower": outcome.candidate_wilson_lower,
        "primary_pass": outcome.primary_pass,
        "safety_pass": outcome.safety_pass,
        "cost_pass": outcome.cost_pass,
        "latency_pass": outcome.latency_pass,
    }
    source_digest = _digest(source)
    evidence_ref = f"eval-experiment-evidence:{source_digest}"
    evidence_id = str(uuid5(NAMESPACE_URL, f"store-os:{tenant_id}:{evidence_ref}"))
    cur.execute(
        "INSERT INTO eval_experiment_evidence("
        "id,tenant_id,experiment_id,baseline_eval_run_id,candidate_eval_run_id,"
        "baseline_passed,baseline_total,candidate_passed,candidate_total,primary_effect,"
        "candidate_wilson_lower,baseline_safety_violations,candidate_safety_violations,"
        "candidate_max_cost_per_run_krw,candidate_p95_latency_ms,primary_pass,safety_pass,"
        "cost_pass,latency_pass,verdict,source_digest,evidence_ref,review_ref) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (tenant_id,experiment_id) DO NOTHING",
        (
            evidence_id,
            tenant_id,
            experiment_id,
            baseline_eval_run_id,
            candidate_eval_run_id,
            int(baseline["passed"]),
            int(baseline["total"]),
            int(candidate["passed"]),
            int(candidate["total"]),
            outcome.primary_effect,
            outcome.candidate_wilson_lower,
            baseline_safety,
            candidate_safety,
            candidate_max_cost,
            candidate_p95,
            outcome.primary_pass,
            outcome.safety_pass,
            outcome.cost_pass,
            outcome.latency_pass,
            outcome.verdict,
            source_digest,
            evidence_ref,
            review["review_ref"],
        ),
    )
    cur.execute(
        "SELECT * FROM eval_experiment_evidence WHERE tenant_id=%s AND experiment_id=%s",
        (tenant_id, experiment_id),
    )
    row = cur.fetchone()
    assert row is not None
    if row["source_digest"] != source_digest:
        raise InvalidValue("experiment already consumed a different immutable eval pair")
    return _item(dict(row))


def require_passing_experiment(
    cur: Any,
    *,
    tenant_id: str,
    candidate_eval_run_id: str,
    baseline_version: str,
) -> str:
    cur.execute(
        "SELECT e.evidence_ref FROM eval_experiment_evidence AS e "
        "JOIN eval_experiment_specs AS s ON s.tenant_id=e.tenant_id AND s.id=e.experiment_id "
        "JOIN eval_runs AS r ON r.tenant_id=e.tenant_id AND r.id=e.candidate_eval_run_id "
        "JOIN eval_experiment_reviews AS v ON v.tenant_id=e.tenant_id "
        "AND v.experiment_id=e.experiment_id AND v.review_ref=e.review_ref "
        "JOIN eval_datasets AS d ON d.tenant_id=s.tenant_id AND d.id=s.dataset_id "
        "WHERE e.tenant_id=%s AND e.candidate_eval_run_id=%s "
        "AND s.baseline_version=%s AND s.candidate_version=r.candidate_version "
        "AND s.dataset_id=r.dataset_id AND s.evaluator_version=r.evaluator_version "
        "AND s.dataset_sha256=d.sha256 AND d.tombstoned_at IS NULL "
        "AND v.decision='approved' AND v.reviewer_id=s.architecture_reviewer "
        "AND v.reviewer_id<>s.decision_owner "
        "AND e.verdict='go' AND e.primary_pass AND e.safety_pass AND e.cost_pass "
        "AND e.latency_pass",
        (tenant_id, candidate_eval_run_id, baseline_version),
    )
    row = cur.fetchone()
    if row is None:
        raise InvalidValue("promotion requires passing pre-registered experiment evidence")
    return str(row["evidence_ref"])
