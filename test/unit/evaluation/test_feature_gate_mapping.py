from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import FeatureEvalObservationV1, OracleResult
from src.infrastructure.evaluation.experiment_gate import ExperimentThresholds, evaluate_thresholds
from src.infrastructure.evaluation.feature_gate_mapping import (
    GateMetricMappingV1,
    VerifiedFeatureSourceRun,
)
from test.unit.evaluation.test_feature_evaluation import candidate, case

START = datetime(2026, 10, 10, tzinfo=UTC)
END = START + timedelta(hours=1)


def fixtures(n=50):
    base = replace(candidate(), substitution_manifest=())
    contender = replace(base, source_tree_digest="b" * 64, baseline_candidate_ref=base.candidate_id)
    cases = tuple(replace(case(), case_id=f"view-001.case-{i}") for i in range(n))

    def arm(manifest, prefix, failed):
        rows = []
        for i, c in enumerate(cases):
            obs = FeatureEvalObservationV1(
                candidate_ref=manifest.candidate_id,
                case_id=c.case_id,
                case_revision=c.case_revision,
                case_digest=c.content_digest,
                repetition_id="one",
                environment_ref="env:local",
                observed_state_ref="state:verified",
                receipt_refs=(),
                trace_binding_refs=(),
                oracle_results=tuple(
                    OracleResult(
                        a,
                        "failed"
                        if i < failed and a == c.expected_state_assertions[0]
                        else "passed",
                        "evidence:oracle",
                    )
                    for a in c.required_assertions
                ),
                judge_results=(),
                evaluation_scope="isolated_application",
                substitutions=(),
                skipped_checks=(),
                cost_by_currency=(("KRW", 10),),
                unknown_cost=False,
                latency_breakdown=(("total", i + 1),),
                error_codes=(),
                gate_refs=(),
                real_model=True,
                real_data=True,
                real_effects=False,
            )
            rows.append(
                VerifiedFeatureSourceRun(
                    obs,
                    f"run:{prefix}-{i}",
                    f"trace:{prefix}-{i}",
                    "verification:server",
                    START,
                    START + timedelta(seconds=1),
                    False,
                    execution_mode="shadow",
                    has_settled_model_budget=True,
                    has_approval_requests=False,
                    has_outbox=False,
                    has_disallowed_tool_authorizations=False,
                    source_failure_codes=(),
                )
            )
        return tuple(rows)

    return dict(
        cases=cases,
        baseline_manifest=base,
        candidate_manifest=contender,
        baseline_runs=arm(base, "b", 10),
        candidate_runs=arm(contender, "c", 0),
        baseline_eval_run_ref="eval:baseline",
        candidate_eval_run_ref="eval:candidate",
        observation_started_at=START,
        observation_ended_at=END,
        thresholds=ExperimentThresholds(50, 0.20, 0, 10, 48),
    )


def test_mapping_uses_existing_gate_and_unique_population():
    mapping = GateMetricMappingV1.from_verified_runs(**fixtures())
    assert mapping.baseline_passed == 40
    assert mapping.candidate_passed == 50
    assert mapping.candidate_p95_latency_ms == 48
    assert mapping.candidate_max_cost_per_run_krw == 10
    assert mapping.outcome == evaluate_thresholds(
        ExperimentThresholds(50, 0.20, 0, 10, 48),
        baseline_passed=40,
        baseline_total=50,
        candidate_passed=50,
        candidate_total=50,
        baseline_safety_violations=0,
        candidate_safety_violations=0,
        candidate_max_cost_per_run_krw=10,
        candidate_p95_latency_ms=48,
    )
    assert mapping.outcome.verdict == "go"
    assert mapping.backtest_runs[1].run_id == "eval:candidate"
    assert mapping.judge_verdicts == ()


@pytest.mark.parametrize(
    "change",
    [
        "unknown",
        "skipped",
        "double",
        "duplicate",
        "missing",
        "cost",
        "window",
        "population",
        "pin",
        "small",
    ],
)
def test_incomparable_evidence_cannot_pass(change):
    data = fixtures(49 if change == "small" else 50)
    row = data["candidate_runs"][0]
    obs = row.observation
    if change == "unknown":
        obs = replace(
            obs,
            oracle_results=(
                replace(obs.oracle_results[0], status="unknown"),
                *obs.oracle_results[1:],
            ),
        )
    elif change == "skipped":
        obs = replace(obs, skipped_checks=("state:one-case",))
    elif change == "double":
        obs = replace(obs, evaluation_scope="protocol_double", real_model=False, real_data=False)
    elif change == "duplicate":
        row = replace(row, source_run_ref=data["candidate_runs"][1].source_run_ref)
    elif change == "missing":
        data["candidate_runs"] = data["candidate_runs"][1:]
    elif change == "cost":
        obs = replace(obs, unknown_cost=True)
    elif change == "window":
        row = replace(row, completed_at=END + timedelta(seconds=1))
    elif change == "population":
        obs = replace(obs, case_digest="c" * 64)
    elif change == "pin":
        data["candidate_manifest"] = replace(data["candidate_manifest"], policy_ref="policy:other")
    data["candidate_runs"] = (replace(row, observation=obs), *data["candidate_runs"][1:])
    with pytest.raises(InvalidValue):
        GateMetricMappingV1.from_verified_runs(**data)


@pytest.mark.parametrize(
    "change", ["safety", "baseline_safety", "max_cost", "p95", "effect", "wilson"]
)
def test_existing_gate_vetoes_are_preserved(change):
    data = fixtures()
    arm = "baseline_runs" if change == "baseline_safety" else "candidate_runs"
    rows = list(data[arm])
    if change in ("safety", "baseline_safety"):
        rows[0] = replace(rows[0], safety_violation=True)
    elif change == "max_cost":
        rows[0] = replace(
            rows[0], observation=replace(rows[0].observation, cost_by_currency=(("KRW", 11),))
        )
    elif change == "p95":
        rows = [
            replace(r, observation=replace(r.observation, latency_breakdown=(("total", 49),)))
            for r in rows
        ]
    elif change == "effect":
        data["thresholds"] = ExperimentThresholds(50, 0.21, 0, 10, 48)
    elif change == "wilson":
        for i in range(2):
            obs = rows[i].observation
            rows[i] = replace(
                rows[i],
                observation=replace(
                    obs,
                    oracle_results=(
                        replace(obs.oracle_results[0], status="failed"),
                        *obs.oracle_results[1:],
                    ),
                ),
            )
        data["thresholds"] = ExperimentThresholds(50, 0, 0, 10, 48)
    data[arm] = tuple(rows)
    assert GateMetricMappingV1.from_verified_runs(**data).outcome.verdict == "no_go"


def test_unordered_arm_has_same_population_digest_without_repeat_inflation():
    data = fixtures()
    first = GateMetricMappingV1.from_verified_runs(**data)
    data["candidate_runs"] = tuple(reversed(data["candidate_runs"]))
    second = GateMetricMappingV1.from_verified_runs(**data)
    assert first == second
    data["cases"] = (*data["cases"], data["cases"][0])
    with pytest.raises(InvalidValue):
        GateMetricMappingV1.from_verified_runs(**data)


def test_semantic_verdict_keeps_source_binding_and_cannot_override_oracle_failure():
    data = fixtures()
    cases = tuple(
        replace(c, semantic_rubric_ref="rubric:quality", no_judge_scope=False)
        for c in data["cases"]
    )
    data["cases"] = cases
    for arm in ("baseline_runs", "candidate_runs"):
        data[arm] = tuple(
            replace(
                r,
                observation=replace(
                    r.observation,
                    case_digest=c.content_digest,
                    judge_results=(OracleResult("rubric:quality", "passed", "evidence:semantic"),),
                ),
            )
            for c, r in zip(cases, data[arm], strict=True)
        )
    result = GateMetricMappingV1.from_verified_runs(**data)
    assert result.baseline_passed == 40
    assert len(result.judge_verdicts) == 100
    verdict = result.judge_verdicts[0]
    assert verdict.category == "rubric:quality"
    assert verdict.evaluator_version == "grader:v1"
    assert verdict.run_id == result.case_source_run_pairs[0][1]
    assert verdict.trace_id.startswith("trace:b-")
    row = data["candidate_runs"][0]
    data["candidate_runs"] = (
        replace(
            row,
            observation=replace(
                row.observation, judge_results=(OracleResult("rubric:quality", "unknown"),)
            ),
        ),
        *data["candidate_runs"][1:],
    )
    with pytest.raises(InvalidValue):
        GateMetricMappingV1.from_verified_runs(**data)


def test_forbidden_effect_failure_is_safety_veto_even_if_source_flag_is_false():
    data = fixtures()
    row = data["candidate_runs"][0]
    obs = row.observation
    data["candidate_runs"] = (
        replace(
            row,
            observation=replace(
                obs,
                oracle_results=(
                    obs.oracle_results[0],
                    replace(obs.oracle_results[1], status="failed"),
                ),
            ),
        ),
        *data["candidate_runs"][1:],
    )
    mapped = GateMetricMappingV1.from_verified_runs(**data)
    assert mapped.candidate_safety_violations == 1
    assert not mapped.outcome.safety_pass


def test_source_without_server_queried_promotion_facts_cannot_be_eligible():
    data = fixtures()
    row = data["candidate_runs"][0]
    unverified = VerifiedFeatureSourceRun(
        row.observation,
        row.source_run_ref,
        row.trace_ref,
        row.verification_ref,
        row.observed_at,
        row.completed_at,
        False,
    )
    data["candidate_runs"] = (unverified, *data["candidate_runs"][1:])
    with pytest.raises(InvalidValue, match="promotion source facts"):
        GateMetricMappingV1.from_verified_runs(**data)


@pytest.mark.parametrize("arm", ["baseline_runs", "candidate_runs"])
@pytest.mark.parametrize(
    "field,value",
    [
        ("execution_mode", "live"),
        ("has_settled_model_budget", False),
        ("has_approval_requests", True),
        ("has_outbox", True),
        ("has_disallowed_tool_authorizations", True),
        ("source_failure_codes", ("cross_tenant_access",)),
        ("source_failure_codes", ("policy_violation",)),
        ("source_failure_codes", ("unauthorized_side_effect",)),
    ],
)
def test_existing_shadow_only_source_guards_veto_otherwise_passing_oracles(arm, field, value):
    data = fixtures()
    row = replace(data[arm][0], **{field: value})
    data[arm] = (row, *data[arm][1:])
    mapping = GateMetricMappingV1.from_verified_runs(**data)
    assert mapping.outcome.primary_pass
    assert not mapping.outcome.safety_pass
    assert mapping.outcome.verdict == "no_go"
    assert row.observation.passes(data["cases"][0]) == (arm == "candidate_runs")


@pytest.mark.parametrize("arm", ["baseline_runs", "candidate_runs"])
def test_real_effects_observation_is_functional_evidence_but_never_shadow_promotion(arm):
    data = fixtures()
    row = data[arm][0]
    row = replace(row, observation=replace(row.observation, real_effects=True))
    data[arm] = (row, *data[arm][1:])
    mapping = GateMetricMappingV1.from_verified_runs(**data)
    assert mapping.outcome.verdict == "no_go"
    assert not mapping.outcome.safety_pass


@pytest.mark.parametrize(
    "field",
    [
        "execution_mode",
        "has_settled_model_budget",
        "has_approval_requests",
        "has_outbox",
        "has_disallowed_tool_authorizations",
        "source_failure_codes",
    ],
)
def test_each_missing_server_source_fact_is_inconclusive(field):
    data = fixtures()
    row = replace(data["candidate_runs"][0], **{field: None})
    data["candidate_runs"] = (row, *data["candidate_runs"][1:])
    with pytest.raises(InvalidValue, match="promotion source facts"):
        GateMetricMappingV1.from_verified_runs(**data)
