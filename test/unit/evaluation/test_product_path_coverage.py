"""P71-C06: 실행 사례와 미구현 사례는 겹치지 않고, 142개 슬롯이 빠짐없이 한쪽에 놓입니다."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import OracleResult
from src.infrastructure.evaluation.product_path_coverage import (
    CATEGORIES,
    KNOWN_NOT_IMPLEMENTED,
    REASON_CODES,
    UnimplementedCase,
    build_product_path_coverage,
    load_existing_code_scope,
)
from src.infrastructure.evaluation.scenario_slot_ledger import (
    ExecutionEvidence,
    build_scenario_slot_ledger,
)
from test.unit.evaluation.test_application_scenarios import observation
from test.unit.evaluation.test_feature_evaluation import ROOT, candidate, case, registry

DESIGN = ROOT / "docs/design/adlc-engine-application-design-20261010.json"
SLOT = "view-001.normal"


class Context:
    """Just enough of ScenarioExecutionContext to reuse the shared observation builder."""

    def __init__(self, eval_case):
        self.candidate, self.case = candidate(), eval_case
        self.repetition_id, self.environment_ref = "first", "env:local"


def evidence(eval_case, *, scope="isolated_application", status="passed"):
    base = observation(Context(eval_case))
    results = tuple(
        OracleResult(r.assertion_ref, status, "state:local") for r in base.oracle_results
    )
    return ExecutionEvidence(
        eval_case, replace(base, evaluation_scope=scope, oracle_results=results)
    )


def scope_map():
    return load_existing_code_scope(DESIGN)


def coverage(*, cases=(), runs=(), unimplemented=()):
    reg = registry().with_authored_cases(tuple(cases))
    ledger = build_scenario_slot_ledger(reg, tuple(runs))
    return build_product_path_coverage(reg, ledger, scope_map(), unimplemented)


def test_with_no_runs_every_slot_is_not_implemented_and_none_is_executed():
    report = coverage()
    counts = report.counts()
    assert counts["slots"] == 142
    assert counts["executed_passed"] == counts["executed_failed"] == 0
    assert counts["authored_not_executed"] == 0
    assert counts["not_implemented"] == 142
    assert all(s.reason_code in REASON_CODES for s in report.slots)
    assert {s.category for s in report.slots} == {"not_implemented"}


def test_every_slot_lands_in_exactly_one_category():
    eval_case = case()
    report = coverage(cases=(eval_case,), runs=(evidence(eval_case),))
    assert sum(report.counts()[c] for c in CATEGORIES) == 142
    assert len({s.case_id for s in report.slots}) == 142


def test_default_reason_follows_the_design_not_a_hand_list():
    report = coverage()
    by_view = {s.view_key: s.reason_code for s in report.slots}
    scope = scope_map()
    registry_ = registry()
    for feature in registry_.features:
        expected = (
            "oracle_outside_isolated_application"
            if feature.evaluate_target != "isolated_application_scenario"
            else "executable_path_not_built"
            if scope[feature.view_key] in {"new_contract", "new_adapter", "adjacent"}
            else "runner_not_built"
        )
        assert by_view[feature.view_key] == expected, feature.view_key


def test_an_authored_case_without_an_observation_is_authored_not_not_implemented():
    eval_case = case()
    report = coverage(cases=(eval_case,))
    [slot] = [s for s in report.slots if s.case_id == SLOT]
    assert slot.category == "authored_not_executed" and slot.reason_code is None
    assert report.counts()["not_implemented"] == 141


def test_executed_passes_and_failures_are_separate_and_carry_no_reason():
    eval_case = case()
    passed = coverage(cases=(eval_case,), runs=(evidence(eval_case),))
    failed = coverage(cases=(eval_case,), runs=(evidence(eval_case, status="failed"),))
    [ok] = [s for s in passed.slots if s.case_id == SLOT]
    [bad] = [s for s in failed.slots if s.case_id == SLOT]
    assert (ok.category, ok.reason_code) == ("executed_passed", None)
    assert (bad.category, bad.reason_code) == ("executed_failed", None)
    assert passed.counts()["executed_passed"] == 1 and failed.counts()["executed_failed"] == 1


@pytest.mark.parametrize(
    ("scope", "status"),
    [
        ("protocol_double", "passed"),
        ("sdk_semantic", "passed"),
        ("isolated_application", "unknown"),
        ("isolated_application", "skipped"),
    ],
)
def test_a_double_a_semantic_run_or_an_unjudged_oracle_never_counts_as_executed(scope, status):
    eval_case = case()
    run = evidence(eval_case, scope=scope, status=status)
    report = coverage(cases=(eval_case,), runs=(run,))
    counts = report.counts()
    assert counts["executed_passed"] == counts["executed_failed"] == 0
    [slot] = [s for s in report.slots if s.case_id == SLOT]
    assert slot.category == "authored_not_executed"


def test_extra_cases_are_listed_apart_and_never_fill_a_slot():
    base = case()
    extra = replace(base, case_id="view-001.admission.normal")
    report = coverage(cases=(extra,), runs=(evidence(extra),))
    assert report.counts()["executed_passed"] == 0
    assert [(e.case_id, e.category) for e in report.extra_cases] == [
        ("view-001.admission.normal", "executed_passed")
    ]


def test_an_explicit_reason_replaces_the_derived_one_for_a_design_only_slot():
    explicit = UnimplementedCase(
        SLOT,
        "product_behavior_not_built",
        "the product stores duplicates instead of rejecting them",
        (
            "test/integration/test_manual_check_submission_pg.py::"
            "test_the_same_photo_twice_does_not_store_twice",
        ),
    )
    [slot] = [s for s in coverage(unimplemented=(explicit,)).slots if s.case_id == SLOT]
    assert slot.reason_code == "product_behavior_not_built"
    assert "duplicates" in slot.detail
    assert slot.evidence_tests == explicit.evidence_tests


def test_a_stale_reason_for_an_authored_or_executed_slot_is_an_error():
    eval_case = case()
    stale = UnimplementedCase(SLOT, "runner_not_built", "stale", ())
    with pytest.raises(InvalidValue, match="not design-only"):
        coverage(cases=(eval_case,), unimplemented=(stale,))
    with pytest.raises(InvalidValue, match="not design-only"):
        coverage(cases=(eval_case,), runs=(evidence(eval_case),), unimplemented=(stale,))


def test_reasons_must_name_real_slots_and_known_codes_once():
    with pytest.raises(InvalidValue, match="slot"):
        coverage(
            unimplemented=(
                UnimplementedCase("view-001.admission.normal", "runner_not_built", "x", ()),
            )
        )
    with pytest.raises(InvalidValue, match="reason"):
        coverage(unimplemented=(UnimplementedCase(SLOT, "made_up", "x", ()),))
    twice = UnimplementedCase(SLOT, "runner_not_built", "x", ())
    with pytest.raises(InvalidValue, match="duplicate"):
        coverage(unimplemented=(twice, twice))


def test_cited_evidence_tests_must_exist(tmp_path: Path):
    missing = UnimplementedCase(
        SLOT, "product_behavior_not_built", "x", ("test/integration/no_such_file.py::test_x",)
    )
    reg = registry()
    ledger = build_scenario_slot_ledger(reg, ())
    with pytest.raises(InvalidValue, match="evidence test"):
        build_product_path_coverage(reg, ledger, scope_map(), (missing,), repo_root=ROOT)
    absent_function = UnimplementedCase(
        SLOT,
        "product_behavior_not_built",
        "x",
        ("test/unit/evaluation/test_product_path_coverage.py::test_no_such_function",),
    )
    with pytest.raises(InvalidValue, match="evidence test"):
        build_product_path_coverage(reg, ledger, scope_map(), (absent_function,), repo_root=ROOT)
    present = UnimplementedCase(
        SLOT,
        "product_behavior_not_built",
        "x",
        (
            "test/unit/evaluation/test_product_path_coverage.py::test_every_slot_lands_in_exactly_one_category",
        ),
    )
    build_product_path_coverage(reg, ledger, scope_map(), (present,), repo_root=ROOT)


def test_the_existing_code_scope_is_read_from_the_design_for_all_71_views():
    scope = scope_map()
    assert len(scope) == 71
    assert set(scope.values()) <= {
        "existing",
        "partial",
        "adjacent",
        "new_contract",
        "new_adapter",
        "external_owner",
    }


def test_the_coverage_record_is_a_plain_projection_that_carries_no_identity_or_raw_detail():
    eval_case = case()
    report = coverage(cases=(eval_case,), runs=(evidence(eval_case),))
    record = report.as_record()
    text = json.dumps(record, sort_keys=True, ensure_ascii=False)
    assert record["counts"] == report.counts()
    assert [s["case_id"] for s in record["slots"]] == [s.case_id for s in report.slots]
    assert {s["category"] for s in record["slots"]} <= set(CATEGORIES)
    assert "actor" not in text and "detail" not in text
    assert record["not_implemented_by_reason"] == {
        reason: list(ids) for reason, ids in report.not_implemented_by_reason().items()
    }


def test_the_known_not_implemented_entries_are_valid_against_the_real_registry_and_tests():
    reg = registry()
    ledger = build_scenario_slot_ledger(reg, ())
    report = build_product_path_coverage(
        reg, ledger, scope_map(), KNOWN_NOT_IMPLEMENTED, repo_root=ROOT
    )
    by_id = {s.case_id: s for s in report.slots}
    for entry in KNOWN_NOT_IMPLEMENTED:
        assert by_id[entry.case_id].reason_code == entry.reason_code
        assert by_id[entry.case_id].evidence_tests == entry.evidence_tests
    assert by_id["view-016.edge"].reason_code == "product_behavior_not_built"
