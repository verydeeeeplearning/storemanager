"""Frozen feature evaluation run contract and a typed promotion judgement.

`GateMetricMappingV1` does the arithmetic through `experiment_gate.evaluate_thresholds` but
raises `InvalidValue` for every kind of unusable evidence. A caller cannot tell a small sample
(wait), a mixed population (reject) and a real failure (no_go) apart. This module classifies
those cases before the mapping runs and returns one of four verdicts:

* ``go``       the mapping ran and every frozen condition held.
* ``no_go``    the mapping ran and at least one frozen condition failed.
* ``hold``     the evidence is inconclusive (small sample, skipped, unknown, smoke, missing
               server facts, unfinished cases). Nothing is computed and nothing is promoted.
* ``rejected`` the arms are not comparable (mixed population, other candidate, reused run).

Authority stays with ``experiment_gate.require_passing_experiment``. A judgement can only add
a veto to that gate (`combine_with_existing_gate`); it never grants promotion by itself.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import EvalCandidateManifestV1, FeatureEvalCaseV1
from src.infrastructure.evaluation.experiment_gate import ExperimentThresholds
from src.infrastructure.evaluation.feature_gate_mapping import (
    GateMetricMappingV1,
    VerifiedFeatureSourceRun,
    feature_population_digest,
)

PromotionVerdict = Literal["go", "no_go", "hold", "rejected"]
UploadStatus = Literal["not_requested", "uploaded", "failed"]

_SERVER_FACT_FIELDS = (
    "execution_mode",
    "has_settled_model_budget",
    "has_approval_requests",
    "has_outbox",
    "has_disallowed_tool_authorizations",
    "source_failure_codes",
)
_EXISTING_GATE_VERDICTS = ("go", "no_go")


@dataclass(frozen=True)
class FrozenExperimentFacts:
    """Facts of one frozen ``eval_experiment_specs`` row, read by the bridge only.

    The SDK side never chooses its own thresholds or window. They come from the frozen spec.
    """

    experiment_id: str
    experiment_ref: str
    spec_digest: str
    dataset_id: str
    evaluator_version: str
    baseline_version: str
    candidate_version: str
    eligible_population_ref: str
    thresholds: ExperimentThresholds
    observation_started_at: datetime
    observation_ended_at: datetime


@dataclass(frozen=True)
class FeatureEvalRunContractV1:
    """Everything an evaluation run fixes before the first case executes.

    Model, prompt and skill digest, tool registry, policy, dataset and grader live in the two
    candidate manifests. Fixture, initial state, authority, connector behaviour and clock
    fixture live in each case and are covered by the case content digest. The observation
    window and the thresholds are frozen here. Fewer than ``min_sample_size`` cases is
    representable on purpose: the judgement turns it into a hold instead of an exception.
    """

    cases: tuple[FeatureEvalCaseV1, ...]
    baseline_manifest: EvalCandidateManifestV1
    candidate_manifest: EvalCandidateManifestV1
    thresholds: ExperimentThresholds
    observation_started_at: datetime
    observation_ended_at: datetime
    experiment_ref: str | None = None
    spec_digest: str | None = None

    def __post_init__(self) -> None:
        if (
            self.observation_started_at.utcoffset() is None
            or self.observation_ended_at.utcoffset() is None
            or self.observation_ended_at <= self.observation_started_at
        ):
            raise InvalidValue("frozen observation window must be aware and ordered")
        if not isinstance(self.cases, tuple) or not self.cases:
            raise InvalidValue("run contract requires a tuple of frozen cases")
        if len({c.case_id for c in self.cases}) != len(self.cases):
            raise InvalidValue("run contract cases must be unique")
        if len({c.view_key for c in self.cases}) != 1:
            raise InvalidValue("run contract population must be feature scoped")
        base, cand = self.baseline_manifest, self.candidate_manifest
        for name in (
            "dataset_content_digest",
            "dataset_vendor_version_pin",
            "grader_version",
            "policy_ref",
            "environment_manifest",
            "preregistered_threshold_ref",
        ):
            if getattr(base, name) != getattr(cand, name):
                raise InvalidValue(f"run contract differs from frozen {name}")
        if (
            cand.baseline_candidate_ref != base.candidate_id
            or cand.candidate_id == base.candidate_id
        ):
            raise InvalidValue("candidate must bind its distinct baseline manifest")
        if base.substitution_manifest or cand.substitution_manifest:
            raise InvalidValue("substituted candidates are not promotion evidence")
        if any(c.dataset_content_digest != base.dataset_content_digest for c in self.cases):
            raise InvalidValue("case dataset differs from pinned dataset")
        if (self.experiment_ref is None) != (self.spec_digest is None):
            raise InvalidValue("experiment_ref and spec_digest are frozen together")

    @classmethod
    def from_frozen_experiment(
        cls,
        facts: FrozenExperimentFacts,
        *,
        cases: tuple[FeatureEvalCaseV1, ...],
        baseline_manifest: EvalCandidateManifestV1,
        candidate_manifest: EvalCandidateManifestV1,
        golden_case_keys: tuple[str, ...],
    ) -> FeatureEvalRunContractV1:
        """Bind a contract to a persisted pre-registered experiment.

        Thresholds and window come from the frozen spec. The spec must have been registered
        with ``eligible_population_ref == "population:<feature population digest>"`` so the
        immutable spec digest covers this exact feature population. Each feature case id must
        be the ``case_key`` of exactly one golden case of the experiment dataset.
        """
        contract = cls(
            cases=cases,
            baseline_manifest=baseline_manifest,
            candidate_manifest=candidate_manifest,
            thresholds=facts.thresholds,
            observation_started_at=facts.observation_started_at,
            observation_ended_at=facts.observation_ended_at,
            experiment_ref=facts.experiment_ref,
            spec_digest=facts.spec_digest,
        )
        if facts.eligible_population_ref != f"population:{contract.population_digest}":
            raise InvalidValue("feature population differs from the frozen experiment population")
        if facts.evaluator_version != baseline_manifest.grader_version:
            raise InvalidValue("grader differs from the frozen experiment evaluator")
        if tuple(sorted(golden_case_keys)) != tuple(sorted(c.case_id for c in cases)) or len(
            set(golden_case_keys)
        ) != len(golden_case_keys):
            raise InvalidValue("feature cases are not the experiment's golden cases")
        return contract

    @property
    def population_digest(self) -> str:
        return feature_population_digest(self.cases)

    @property
    def contract_digest(self) -> str:
        frozen = {
            "baseline": self.baseline_manifest.candidate_id,
            "candidate": self.candidate_manifest.candidate_id,
            "population": self.population_digest,
            "window": [
                self.observation_started_at.isoformat(),
                self.observation_ended_at.isoformat(),
            ],
            "thresholds": asdict(self.thresholds),
            "experiment_ref": self.experiment_ref,
            "spec_digest": self.spec_digest,
        }
        return hashlib.sha256(
            json.dumps(frozen, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()


@dataclass(frozen=True)
class ArmEvidenceV1:
    """One arm's server-verified rows plus what could not be completed.

    ``incomplete_case_ids`` keeps unfinished cases in the denominator question: an arm with
    unfinished cases is a hold, never a smaller sample that passes.
    """

    runs: tuple[VerifiedFeatureSourceRun, ...]
    incomplete_case_ids: tuple[str, ...] = ()
    population_digest: str | None = None
    error_codes: tuple[str, ...] = ()
    upload_status: UploadStatus = "not_requested"


@dataclass(frozen=True)
class FeaturePromotionJudgementV1:
    verdict: PromotionVerdict
    reason_codes: tuple[str, ...]
    contract_digest: str
    experiment_ref: str | None
    mapping: GateMetricMappingV1 | None


def _judgement(
    contract: FeatureEvalRunContractV1,
    verdict: PromotionVerdict,
    reasons: set[str] | tuple[str, ...],
    mapping: GateMetricMappingV1 | None = None,
) -> FeaturePromotionJudgementV1:
    return FeaturePromotionJudgementV1(
        verdict=verdict,
        reason_codes=tuple(sorted(reasons)),
        contract_digest=contract.contract_digest,
        experiment_ref=contract.experiment_ref,
        mapping=mapping,
    )


def _rejections(
    contract: FeatureEvalRunContractV1,
    arm: ArmEvidenceV1,
    manifest: EvalCandidateManifestV1,
) -> set[str]:
    reasons: set[str] = set()
    by_id = {c.case_id: c for c in contract.cases}
    seen: set[str] = set()
    if arm.population_digest is not None and arm.population_digest != contract.population_digest:
        reasons.add("population_digest_mismatch")
    for run in arm.runs:
        obs = run.observation
        case = by_id.get(obs.case_id)
        if (
            case is None
            or obs.case_id in seen
            or (obs.case_revision, obs.case_digest) != (case.case_revision, case.content_digest)
        ):
            reasons.add("population_mismatch")
        seen.add(obs.case_id)
        if obs.candidate_ref != manifest.candidate_id:
            reasons.add("candidate_mismatch")
    if len({r.source_run_ref for r in arm.runs}) != len(arm.runs):
        reasons.add("duplicate_source_run")
    return reasons


def _holds(contract: FeatureEvalRunContractV1, arm: ArmEvidenceV1) -> set[str]:
    reasons: set[str] = set()
    if len(contract.cases) < contract.thresholds.min_sample_size:
        reasons.add("insufficient_sample")
    if len(arm.runs) < contract.thresholds.min_sample_size:
        reasons.add("insufficient_sample")
    accounted = {r.observation.case_id for r in arm.runs} | set(arm.incomplete_case_ids)
    if arm.incomplete_case_ids or accounted != {c.case_id for c in contract.cases}:
        reasons.add("incomplete_arm")
    by_id = {c.case_id: c for c in contract.cases}
    for run in arm.runs:
        obs = run.observation
        case = by_id.get(obs.case_id)
        if obs.skipped_checks:
            reasons.add("skipped_check")
        if obs.unknown_cost or tuple(c for c, _ in obs.cost_by_currency) != ("KRW",):
            reasons.add("unknown_cost")
        if obs.observed_state_ref is None:
            reasons.add("missing_observed_state")
        if "unsupported_scenario" in obs.error_codes:
            reasons.add("unsupported_scenario")
        if obs.evaluation_scope != "isolated_application":
            reasons.add("non_isolated_scope")
        if any(
            r.status not in ("passed", "failed") for r in (*obs.oracle_results, *obs.judge_results)
        ):
            reasons.add("unknown_oracle")
        if case is not None and {r.assertion_ref for r in obs.oracle_results} != set(
            case.required_assertions
        ):
            reasons.add("unknown_oracle")
        if any(getattr(run, name) is None for name in _SERVER_FACT_FIELDS):
            reasons.add("missing_server_facts")
        if "total" not in dict(obs.latency_breakdown):
            reasons.add("missing_server_facts")
    return reasons


def judge_feature_promotion(
    contract: FeatureEvalRunContractV1,
    *,
    baseline: ArmEvidenceV1,
    candidate: ArmEvidenceV1,
    baseline_eval_run_ref: str,
    candidate_eval_run_ref: str,
) -> FeaturePromotionJudgementV1:
    """Classify the evidence, then let ``GateMetricMappingV1`` do the arithmetic."""

    rejected = _rejections(contract, baseline, contract.baseline_manifest) | _rejections(
        contract, candidate, contract.candidate_manifest
    )
    if {r.source_run_ref for r in baseline.runs} & {r.source_run_ref for r in candidate.runs}:
        rejected.add("duplicate_source_run")
    if rejected:
        return _judgement(contract, "rejected", rejected)
    held = _holds(contract, baseline) | _holds(contract, candidate)
    if held:
        return _judgement(contract, "hold", held)
    try:
        mapping = GateMetricMappingV1.from_verified_runs(
            cases=contract.cases,
            baseline_manifest=contract.baseline_manifest,
            candidate_manifest=contract.candidate_manifest,
            baseline_runs=baseline.runs,
            candidate_runs=candidate.runs,
            baseline_eval_run_ref=baseline_eval_run_ref,
            candidate_eval_run_ref=candidate_eval_run_ref,
            observation_started_at=contract.observation_started_at,
            observation_ended_at=contract.observation_ended_at,
            thresholds=contract.thresholds,
        )
    except InvalidValue:
        # Remaining integrity failures (window, duplicate run, environment pin) are not
        # inconclusive. The message is dropped so no source detail reaches a caller.
        return _judgement(contract, "rejected", ("mapping_rejected",))
    outcome = mapping.outcome
    if outcome.verdict == "go":
        return _judgement(contract, "go", (), mapping)
    failed = {
        code
        for passed, code in (
            (outcome.primary_pass, "primary_not_met"),
            (outcome.safety_pass, "safety_violation"),
            (outcome.cost_pass, "cost_over_limit"),
            (outcome.latency_pass, "latency_over_limit"),
        )
        if not passed
    }
    return _judgement(contract, "no_go", failed, mapping)


def combine_with_existing_gate(
    judgement: FeaturePromotionJudgementV1, existing_verdict: str
) -> PromotionVerdict:
    """The feature judgement may veto the existing gate verdict but never grant it."""

    if existing_verdict not in _EXISTING_GATE_VERDICTS:
        raise InvalidValue("existing promotion gate verdict must be go or no_go")
    if existing_verdict == "no_go":
        return "no_go"
    return judgement.verdict
