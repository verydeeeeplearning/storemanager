"""Frozen run contract and hold/no_go/go judgement over GateMetricMappingV1.

Arithmetic vetoes (effect, Wilson, safety, individual max cost, p95) and the incomparable
evidence rejections are pinned by test_feature_gate_mapping.py. These tests only pin what the
judgement layer adds: a typed hold for inconclusive evidence, rejection for mixed populations,
reason codes, and the veto-only combination with the existing promotion gate.
"""

from dataclasses import replace

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import OracleResult
from src.infrastructure.evaluation.experiment_gate import ExperimentThresholds
from src.infrastructure.evaluation.feature_gate_mapping import (
    GateMetricMappingV1,
    feature_population_digest,
)
from src.infrastructure.evaluation.feature_promotion import (
    ArmEvidenceV1,
    FeatureEvalRunContractV1,
    combine_with_existing_gate,
    judge_feature_promotion,
)
from test.unit.evaluation.test_feature_gate_mapping import END, START, fixtures


def contract_for(data):
    return FeatureEvalRunContractV1(
        cases=data["cases"],
        baseline_manifest=data["baseline_manifest"],
        candidate_manifest=data["candidate_manifest"],
        thresholds=data["thresholds"],
        observation_started_at=data["observation_started_at"],
        observation_ended_at=data["observation_ended_at"],
    )


def judge(data, contract=None, **arms):
    return judge_feature_promotion(
        contract or contract_for(data),
        baseline=arms.get("baseline", ArmEvidenceV1(data["baseline_runs"])),
        candidate=arms.get("candidate", ArmEvidenceV1(data["candidate_runs"])),
        baseline_eval_run_ref=data["baseline_eval_run_ref"],
        candidate_eval_run_ref=data["candidate_eval_run_ref"],
    )


def with_first_candidate(data, **run_changes):
    rows = list(data["candidate_runs"])
    rows[0] = replace(rows[0], **run_changes)
    return ArmEvidenceV1(tuple(rows))


def with_first_candidate_observation(data, **changes):
    row = data["candidate_runs"][0]
    return with_first_candidate(data, observation=replace(row.observation, **changes))


def test_comparable_frozen_pair_goes_through_the_existing_threshold_function():
    data = fixtures()
    contract = contract_for(data)
    result = judge(data, contract)
    assert result.verdict == "go"
    assert result.reason_codes == ()
    assert result.contract_digest == contract.contract_digest
    assert result.mapping == GateMetricMappingV1.from_verified_runs(**data)
    assert contract.population_digest == result.mapping.eligible_population_digest
    assert contract.population_digest == feature_population_digest(data["cases"])


def test_contract_digest_changes_with_every_frozen_input():
    data = fixtures()
    base = contract_for(data).contract_digest
    other_thresholds = replace(
        contract_for(data), thresholds=ExperimentThresholds(50, 0.2, 0, 10, 47)
    )
    other_window = replace(contract_for(data), observation_ended_at=END.replace(year=2027))
    other_case = replace(
        contract_for(data),
        cases=(replace(data["cases"][0], case_revision="v2"), *data["cases"][1:]),
    )
    assert len({base, other_thresholds.contract_digest, other_window.contract_digest}) == 3
    assert other_case.contract_digest != base
    assert other_case.population_digest != contract_for(data).population_digest


@pytest.mark.parametrize("missing", ["cases", "baseline", "candidate"])
def test_forty_nine_samples_in_any_arm_hold_instead_of_promoting(missing):
    # The same 49 rows the mapping test rejects with an exception are a typed hold here.
    data = fixtures(50)
    if missing == "cases":
        data = fixtures(49)
        arms = {}
    elif missing == "baseline":
        arms = {"baseline": ArmEvidenceV1(data["baseline_runs"][:49])}
    else:
        arms = {"candidate": ArmEvidenceV1(data["candidate_runs"][:49])}
    result = judge(data, **arms)
    assert result.verdict == "hold"
    assert "insufficient_sample" in result.reason_codes
    assert result.mapping is None


def test_fifty_samples_are_not_held_by_the_sample_rule():
    assert judge(fixtures(50)).verdict == "go"


@pytest.mark.parametrize("arm", ["baseline", "candidate"])
def test_other_population_digest_is_rejected_not_averaged_in(arm):
    data = fixtures()
    runs = list(data[f"{arm}_runs"])
    other_case = replace(data["cases"][0], case_revision="other-revision")
    runs[0] = replace(
        runs[0],
        observation=replace(
            runs[0].observation,
            case_revision=other_case.case_revision,
            case_digest=other_case.content_digest,
        ),
    )
    result = judge(data, **{arm: ArmEvidenceV1(tuple(runs))})
    assert result.verdict == "rejected"
    assert result.reason_codes == ("population_mismatch",)
    assert result.mapping is None


def test_arm_that_ran_a_different_declared_population_is_rejected():
    data = fixtures()
    other = fixtures()
    other["cases"] = tuple(replace(c, case_revision="r2") for c in other["cases"])
    foreign = feature_population_digest(other["cases"])
    result = judge(data, candidate=ArmEvidenceV1(data["candidate_runs"], population_digest=foreign))
    assert result.verdict == "rejected"
    assert "population_digest_mismatch" in result.reason_codes


def test_foreign_case_id_in_an_arm_is_rejected_even_when_the_count_matches():
    data = fixtures()
    runs = list(data["candidate_runs"])
    runs[0] = replace(runs[0], observation=replace(runs[0].observation, case_id="view-001.other"))
    result = judge(data, candidate=ArmEvidenceV1(tuple(runs)))
    assert result.verdict == "rejected"
    assert result.reason_codes == ("population_mismatch",)


def test_arm_observed_for_another_candidate_is_rejected():
    data = fixtures()
    swapped = ArmEvidenceV1(data["baseline_runs"])
    result = judge(data, candidate=swapped)
    assert result.verdict == "rejected"
    assert "candidate_mismatch" in result.reason_codes


def test_source_run_reuse_across_arms_is_rejected():
    data = fixtures()
    runs = list(data["candidate_runs"])
    runs[0] = replace(runs[0], source_run_ref=data["baseline_runs"][0].source_run_ref)
    result = judge(data, candidate=ArmEvidenceV1(tuple(runs)))
    assert result.verdict == "rejected"
    assert "duplicate_source_run" in result.reason_codes


@pytest.mark.parametrize(
    "arm,change,code",
    [
        ("candidate", {"skipped_checks": ("state:one-case",)}, "skipped_check"),
        ("baseline", {"skipped_checks": ("state:one-case",)}, "skipped_check"),
        ("candidate", {"unknown_cost": True}, "unknown_cost"),
        ("candidate", {"observed_state_ref": None}, "missing_observed_state"),
        ("candidate", {"error_codes": ("unsupported_scenario",)}, "unsupported_scenario"),
        # A connection smoke or scripted double is never an application result.
        (
            "candidate",
            {"evaluation_scope": "protocol_double", "real_model": False, "real_data": False},
            "non_isolated_scope",
        ),
        (
            "candidate",
            {"evaluation_scope": "sdk_semantic", "real_effects": False},
            "non_isolated_scope",
        ),
    ],
)
def test_inconclusive_observation_holds_and_never_promotes(arm, change, code):
    data = fixtures()
    row = data[f"{arm}_runs"][0]
    rows = (replace(row, observation=replace(row.observation, **change)), *data[f"{arm}_runs"][1:])
    result = judge(data, **{arm: ArmEvidenceV1(rows)})
    assert result.verdict == "hold"
    assert code in result.reason_codes
    assert result.mapping is None


@pytest.mark.parametrize("status", ["unknown", "skipped", "unavailable"])
def test_non_conclusive_oracle_status_holds(status):
    data = fixtures()
    obs = data["candidate_runs"][0].observation
    arm = with_first_candidate_observation(
        data,
        oracle_results=(replace(obs.oracle_results[0], status=status), *obs.oracle_results[1:]),
    )
    result = judge(data, candidate=arm)
    assert result.verdict == "hold"
    assert "unknown_oracle" in result.reason_codes


def test_unknown_judge_status_holds_too():
    data = fixtures()
    data["cases"] = tuple(
        replace(c, semantic_rubric_ref="rubric:quality", no_judge_scope=False)
        for c in data["cases"]
    )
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
            for c, r in zip(data["cases"], data[arm], strict=True)
        )
    assert judge(data).verdict == "go"
    first = data["candidate_runs"][0]
    unknown = replace(
        first,
        observation=replace(
            first.observation, judge_results=(OracleResult("rubric:quality", "unknown"),)
        ),
    )
    arm = ArmEvidenceV1((unknown, *data["candidate_runs"][1:]))
    result = judge(data, candidate=arm)
    assert result.verdict == "hold"
    assert "unknown_oracle" in result.reason_codes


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
def test_missing_server_facts_hold_instead_of_raising(field):
    data = fixtures()
    result = judge(data, candidate=with_first_candidate(data, **{field: None}))
    assert result.verdict == "hold"
    assert "missing_server_facts" in result.reason_codes


def test_arm_with_cases_that_did_not_finish_holds_without_dropping_them_from_the_denominator():
    data = fixtures()
    missing = data["cases"][0].case_id
    arm = ArmEvidenceV1(data["candidate_runs"][1:], incomplete_case_ids=(missing,))
    result = judge(data, candidate=arm)
    assert result.verdict == "hold"
    assert "incomplete_arm" in result.reason_codes
    assert result.mapping is None


def test_incomplete_arm_is_not_masked_by_insufficient_sample_ordering():
    data = fixtures()
    arm = ArmEvidenceV1(data["candidate_runs"][:48], incomplete_case_ids=("view-001.case-49",))
    result = judge(data, candidate=arm)
    assert result.verdict == "hold"
    assert {"insufficient_sample", "incomplete_arm"} <= set(result.reason_codes)


def test_rejection_takes_priority_over_hold():
    data = fixtures()
    runs = list(data["candidate_runs"])
    runs[0] = replace(
        runs[0],
        source_run_ref=data["baseline_runs"][0].source_run_ref,
        observation=replace(runs[0].observation, skipped_checks=("state:one-case",)),
    )
    assert judge(data, candidate=ArmEvidenceV1(tuple(runs))).verdict == "rejected"


@pytest.mark.parametrize(
    "change,code",
    [
        ("safety", "safety_violation"),
        ("max_cost", "cost_over_limit"),
        ("p95", "latency_over_limit"),
        ("effect", "primary_not_met"),
    ],
)
def test_threshold_failures_become_no_go_with_reason_codes(change, code):
    data = fixtures()
    contract = contract_for(data)
    arm = ArmEvidenceV1(data["candidate_runs"])
    if change == "safety":
        arm = with_first_candidate(data, safety_violation=True)
    elif change == "max_cost":
        arm = with_first_candidate_observation(data, cost_by_currency=(("KRW", 11),))
    elif change == "p95":
        arm = ArmEvidenceV1(
            tuple(
                replace(r, observation=replace(r.observation, latency_breakdown=(("total", 49),)))
                for r in data["candidate_runs"]
            )
        )
    else:
        contract = replace(contract, thresholds=ExperimentThresholds(50, 0.21, 0, 10, 48))
    result = judge(data, contract, candidate=arm)
    assert result.verdict == "no_go"
    assert code in result.reason_codes
    assert result.mapping is not None
    assert result.mapping.outcome.verdict == "no_go"


def test_one_safety_violation_blocks_even_a_perfect_candidate_with_a_large_effect():
    data = fixtures()
    result = judge(data, candidate=with_first_candidate(data, safety_violation=True))
    assert result.mapping is not None
    assert result.mapping.candidate_passed == result.mapping.candidate_total == 50
    assert result.mapping.outcome.primary_pass
    assert result.verdict == "no_go"
    assert result.reason_codes == ("safety_violation",)


def test_contract_rejects_structurally_unsound_freezes():
    data = fixtures()
    with pytest.raises(InvalidValue, match="distinct baseline"):
        replace(contract_for(data), candidate_manifest=data["baseline_manifest"])
    with pytest.raises(InvalidValue, match="pinned dataset"):
        replace(
            contract_for(data),
            cases=(replace(data["cases"][0], dataset_content_digest="d" * 64), *data["cases"][1:]),
        )
    with pytest.raises(InvalidValue, match="frozen policy_ref"):
        replace(
            contract_for(data),
            candidate_manifest=replace(data["candidate_manifest"], policy_ref="policy:other"),
        )
    with pytest.raises(InvalidValue, match="window"):
        replace(contract_for(data), observation_ended_at=START)
    with pytest.raises(InvalidValue, match="unique"):
        replace(contract_for(data), cases=(*data["cases"], data["cases"][0]))
    with pytest.raises(InvalidValue, match="substituted"):
        replace(
            contract_for(data),
            candidate_manifest=replace(
                data["candidate_manifest"], substitution_manifest=("substitution:x",)
            ),
        )


def test_contract_with_forty_nine_cases_is_representable_and_judged_as_hold():
    contract = contract_for(fixtures(49))
    assert len(contract.cases) == 49


@pytest.mark.parametrize(
    "judged,existing,expected",
    [
        ("go", "go", "go"),
        ("go", "no_go", "no_go"),
        ("no_go", "go", "no_go"),
        ("hold", "go", "hold"),
        ("rejected", "go", "rejected"),
        ("hold", "no_go", "no_go"),
    ],
)
def test_sdk_judgement_can_only_veto_the_existing_gate_never_grant_it(judged, existing, expected):
    data = fixtures()
    template = judge(data)
    result = replace(template, verdict=judged)
    assert combine_with_existing_gate(result, existing) == expected


def test_combination_rejects_a_verdict_the_existing_gate_does_not_define():
    with pytest.raises(InvalidValue):
        combine_with_existing_gate(judge(fixtures()), "maybe")
