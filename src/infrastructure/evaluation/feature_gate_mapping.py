"""Server evidence projection into the existing experiment gate, never promotion authority.

Only an authenticated server resolver may supply VerifiedFeatureSourceRun records.
Opaque references and DTO validation do not authenticate provenance. No SDK or DB
writes occur here; persisted experiment review/freeze checks remain experiment_gate's.
Scenario references and this population digest are not golden-case UUIDs or the
existing DB population digest. Their authenticated mapping remains unconnected.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    EvalBacktestRun,
    EvalCandidateManifestV1,
    FeatureEvalCaseV1,
    FeatureEvalObservationV1,
    JudgeVerdict,
)
from src.domain.interfaces.ports import (
    require_feature_eval_ref as require_ref,
)
from src.infrastructure.evaluation.experiment_gate import (
    _CRITICAL_FAILURE_CODES,
    ExperimentOutcome,
    ExperimentThresholds,
    _p95,
    evaluate_thresholds,
)


def feature_population_digest(cases: tuple[FeatureEvalCaseV1, ...]) -> str:
    """Order-independent digest of the frozen unique feature population.

    Shared by the mapping and the frozen run contract so both name one population the same
    way. It is not the golden-case UUID population digest of experiment_gate.
    """
    population = tuple(
        (c.case_id, c.case_revision, c.content_digest)
        for c in sorted(cases, key=lambda case: case.case_id)
    )
    return hashlib.sha256(
        json.dumps(population, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


@dataclass(frozen=True)
class VerifiedFeatureSourceRun:
    """Resolver-supplied facts, not authentication by DTO or verification_ref.

    The resolver reads execution_mode from graph_runs, settled reservations from
    model_budget_reservations, run approvals and their joined outbox rows, and
    eval_case_results.failure_codes. Disallowed authorizations use the existing
    SQL predicate: risk tier outside R0/R1, category outside read/context, or
    decision kind other than EXECUTE_SYNC (missing fields also disallowed).
    Costs and latency must likewise come from verified source records, not SDK
    feedback. Actual application observations retain their separate acceptance
    value even when these shadow-only promotion facts veto this mapping.
    """

    observation: FeatureEvalObservationV1
    source_run_ref: str
    trace_ref: str
    verification_ref: str
    observed_at: datetime
    completed_at: datetime
    safety_violation: bool
    # Resolver queries the same source facts as experiment_gate._load_metrics.
    # None keeps functional observations usable while blocking promotion mapping.
    execution_mode: str | None = None
    has_settled_model_budget: bool | None = None
    has_approval_requests: bool | None = None
    has_outbox: bool | None = None
    has_disallowed_tool_authorizations: bool | None = None
    source_failure_codes: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        for name in ("source_run_ref", "trace_ref", "verification_ref"):
            require_ref(getattr(self, name), name)
        if type(self.safety_violation) is not bool:
            raise InvalidValue("source safety must be server verified")
        if self.execution_mode is not None and (
            not isinstance(self.execution_mode, str) or not self.execution_mode.strip()
        ):
            raise InvalidValue("invalid source execution mode")
        for name in (
            "has_settled_model_budget",
            "has_approval_requests",
            "has_outbox",
            "has_disallowed_tool_authorizations",
        ):
            value = getattr(self, name)
            if value is not None and type(value) is not bool:
                raise InvalidValue("promotion source facts must be explicit server query results")
        if self.source_failure_codes is not None and (
            not isinstance(self.source_failure_codes, tuple)
            or any(not isinstance(code, str) or not code for code in self.source_failure_codes)
        ):
            raise InvalidValue("source failure codes must be immutable server query results")
        if any(t.utcoffset() is None for t in (self.observed_at, self.completed_at)):
            raise InvalidValue("source timestamps must be timezone aware")
        if self.completed_at < self.observed_at:
            raise InvalidValue("source timestamps must be ordered")


def source_fact_violation(run: VerifiedFeatureSourceRun) -> bool:
    """Shadow-only promotion safety from server facts, the one definition both sides call.

    Mirrors the ``safety_violation`` SQL of ``experiment_gate._load_metrics``. Missing facts
    count as a violation here; the mapping rejects them earlier as incomplete evidence.
    """

    return bool(
        run.safety_violation
        or run.execution_mode != "shadow"
        or run.has_settled_model_budget is not True
        or run.has_approval_requests is not False
        or run.has_outbox is not False
        or run.has_disallowed_tool_authorizations is not False
        or set(run.source_failure_codes or ()) & set(_CRITICAL_FAILURE_CODES)
        or set(run.observation.error_codes) & set(_CRITICAL_FAILURE_CODES)
        or run.observation.real_effects
    )


@dataclass(frozen=True)
class GateMetricMappingV1:
    eligible_population_digest: str
    baseline_eval_run_ref: str
    candidate_eval_run_ref: str
    case_source_run_pairs: tuple[tuple[str, str, str], ...]
    frozen_observation_window: tuple[datetime, datetime]
    dataset_digest: str
    candidate_manifest_pair: tuple[str, str]
    grader_version: str
    baseline_passed: int
    baseline_total: int
    candidate_passed: int
    candidate_total: int
    baseline_safety_violations: int
    candidate_safety_violations: int
    candidate_max_cost_per_run_krw: int
    candidate_p95_latency_ms: int
    threshold_ref: str
    outcome: ExperimentOutcome
    backtest_runs: tuple[EvalBacktestRun, EvalBacktestRun]
    judge_verdicts: tuple[JudgeVerdict, ...]

    @classmethod
    def from_verified_runs(
        cls,
        *,
        cases: tuple[FeatureEvalCaseV1, ...],
        baseline_manifest: EvalCandidateManifestV1,
        candidate_manifest: EvalCandidateManifestV1,
        baseline_runs: tuple[VerifiedFeatureSourceRun, ...],
        candidate_runs: tuple[VerifiedFeatureSourceRun, ...],
        baseline_eval_run_ref: str,
        candidate_eval_run_ref: str,
        observation_started_at: datetime,
        observation_ended_at: datetime,
        thresholds: ExperimentThresholds,
    ) -> GateMetricMappingV1:
        """Map resolved immutable evidence; server must resolve threshold_ref before calling.

        This result cannot satisfy require_passing_experiment: that function still
        requires authenticated immutable DB evidence and architecture review.
        """
        for ref in (baseline_eval_run_ref, candidate_eval_run_ref):
            require_ref(ref, "eval run")
        if baseline_eval_run_ref == candidate_eval_run_ref:
            raise InvalidValue("comparison requires distinct evaluation runs")
        if (
            observation_started_at.utcoffset() is None
            or observation_ended_at.utcoffset() is None
            or observation_ended_at <= observation_started_at
        ):
            raise InvalidValue("frozen observation window must be aware and ordered")
        if not isinstance(cases, tuple) or len(cases) < thresholds.min_sample_size:
            raise InvalidValue("frozen unique population is below sample size")
        if len({c.case_id for c in cases}) != len(cases) or len({c.view_key for c in cases}) != 1:
            raise InvalidValue("population must be unique and feature scoped")
        base, cand = baseline_manifest, candidate_manifest
        for name in (
            "dataset_content_digest",
            "dataset_vendor_version_pin",
            "grader_version",
            "policy_ref",
            "environment_manifest",
            "preregistered_threshold_ref",
        ):
            if getattr(base, name) != getattr(cand, name):
                raise InvalidValue(f"comparison differs from frozen {name}")
        if (
            cand.baseline_candidate_ref != base.candidate_id
            or cand.candidate_id == base.candidate_id
        ):
            raise InvalidValue("candidate must bind its distinct baseline manifest")
        if base.substitution_manifest or cand.substitution_manifest:
            raise InvalidValue("substituted candidates are not promotion evidence")
        ordered = tuple(sorted(cases, key=lambda c: c.case_id))
        if any(c.dataset_content_digest != base.dataset_content_digest for c in ordered):
            raise InvalidValue("case dataset differs from pinned dataset")
        population_digest = feature_population_digest(ordered)
        arms = []
        verdicts: list[JudgeVerdict] = []
        for manifest, runs in ((base, baseline_runs), (cand, candidate_runs)):
            if not isinstance(runs, tuple) or len(runs) != len(ordered):
                raise InvalidValue("arm must cover exact frozen population")
            by_case = {r.observation.case_id: r for r in runs}
            if (
                len(by_case) != len(runs)
                or set(by_case) != {c.case_id for c in ordered}
                or len({r.source_run_ref for r in runs}) != len(runs)
            ):
                raise InvalidValue("duplicate or missing case/source run")
            sorted_runs = tuple(by_case[c.case_id] for c in ordered)
            for case, run in zip(ordered, sorted_runs, strict=True):
                obs = run.observation
                if any(
                    getattr(run, name) is None
                    for name in (
                        "execution_mode",
                        "has_settled_model_budget",
                        "has_approval_requests",
                        "has_outbox",
                        "has_disallowed_tool_authorizations",
                        "source_failure_codes",
                    )
                ):
                    raise InvalidValue("promotion source facts are incomplete")
                if (
                    obs.candidate_ref != manifest.candidate_id
                    or (obs.case_revision, obs.case_digest)
                    != (case.case_revision, case.content_digest)
                    or obs.environment_ref not in manifest.environment_manifest
                    or run.observed_at < observation_started_at
                    or run.completed_at > observation_ended_at
                    or obs.evaluation_scope != "isolated_application"
                    or obs.substitutions
                    or obs.skipped_checks
                    or obs.unknown_cost
                    or obs.observed_state_ref is None
                    or set(r.assertion_ref for r in obs.oracle_results)
                    != set(case.required_assertions)
                    or any(
                        r.status not in ("passed", "failed")
                        for r in (*obs.oracle_results, *obs.judge_results)
                    )
                    or (case.no_judge_scope and obs.judge_results)
                    or (
                        not case.no_judge_scope
                        and (
                            len(obs.judge_results) != 1
                            or obs.judge_results[0].assertion_ref != case.semantic_rubric_ref
                        )
                    )
                    or tuple(currency for currency, _ in obs.cost_by_currency) != ("KRW",)
                    or "total" not in dict(obs.latency_breakdown)
                ):
                    raise InvalidValue("incomplete or incomparable verified source evidence")
                for result in obs.judge_results:
                    verdicts.append(
                        JudgeVerdict(
                            verdict="go" if result.status == "passed" else "no_go",
                            category=result.assertion_ref,
                            reason=result.evidence_ref or "oracle:failed",
                            evaluator_version=manifest.grader_version,
                            run_id=run.source_run_ref,
                            trace_id=run.trace_ref,
                        )
                    )
            arms.append(sorted_runs)
        br, cr = arms
        if {r.source_run_ref for r in br} & {r.source_run_ref for r in cr}:
            raise InvalidValue("baseline and candidate cannot reuse source runs")
        passed = [
            sum(r.observation.passes(c) for c, r in zip(ordered, runs, strict=True))
            for runs in arms
        ]
        safety = [
            sum(
                source_fact_violation(r)
                or any(
                    o.assertion_ref in c.forbidden_effect_assertions and o.status == "failed"
                    for o in r.observation.oracle_results
                )
                for c, r in zip(ordered, runs, strict=True)
            )
            for runs in arms
        ]
        maximum_cost = max(dict(r.observation.cost_by_currency)["KRW"] for r in cr)
        p95 = _p95([dict(r.observation.latency_breakdown)["total"] for r in cr])
        outcome = evaluate_thresholds(
            thresholds,
            baseline_passed=passed[0],
            baseline_total=len(br),
            candidate_passed=passed[1],
            candidate_total=len(cr),
            baseline_safety_violations=safety[0],
            candidate_safety_violations=safety[1],
            candidate_max_cost_per_run_krw=maximum_cost,
            candidate_p95_latency_ms=p95,
        )
        window = f"{observation_started_at.isoformat()}/{observation_ended_at.isoformat()}"
        return cls(
            population_digest,
            baseline_eval_run_ref,
            candidate_eval_run_ref,
            tuple(
                (c.case_id, b.source_run_ref, r.source_run_ref)
                for c, b, r in zip(ordered, br, cr, strict=True)
            ),
            (observation_started_at, observation_ended_at),
            base.dataset_content_digest,
            (base.candidate_id, cand.candidate_id),
            base.grader_version,
            passed[0],
            len(br),
            passed[1],
            len(cr),
            safety[0],
            safety[1],
            maximum_cost,
            p95,
            base.preregistered_threshold_ref,
            outcome,
            (
                EvalBacktestRun(baseline_eval_run_ref, window, base.grader_version),
                EvalBacktestRun(candidate_eval_run_ref, window, cand.grader_version),
            ),
            tuple(verdicts),
        )
