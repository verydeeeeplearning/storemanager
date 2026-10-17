"""P71-C02: 142개 설계 슬롯은 설계만, 정의 작성, 제품 경로 실행으로 증거에 따라 구분합니다."""

from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import OracleResult
from src.infrastructure.evaluation.application_scenarios import (
    ApplicationScenarioRunner,
    AuthenticatedEvalPrincipal,
    ScenarioExecutorBinding,
)
from src.infrastructure.evaluation.scenario_slot_ledger import (
    ExecutionEvidence,
    build_scenario_slot_ledger,
)
from test.unit.evaluation.test_application_scenarios import Resolver, observation
from test.unit.evaluation.test_feature_evaluation import candidate, case, registry

SLOT = "view-001.normal"
OTHER_SLOT = "view-001.edge"


def isolated(context):
    return replace(observation(context), evaluation_scope="isolated_application")


def failing(context):
    value = isolated(context)
    first = value.oracle_results[0]
    return replace(
        value,
        oracle_results=(OracleResult(first.assertion_ref, "failed", "evidence:bad"),)
        + value.oracle_results[1:],
    )


def run_case(eval_case, scope, execute):
    active = ApplicationScenarioRunner(
        registry=registry().with_authored_cases((eval_case,)),
        fixture_resolver=Resolver(),
        executors=(
            ScenarioExecutorBinding(
                case_id=eval_case.case_id,
                case_revision=eval_case.case_revision,
                case_digest=eval_case.content_digest,
                approval_ref="approval:local",
                evaluation_scope=scope,
                execute=execute,
            ),
        ),
    )
    active.run(
        case=eval_case,
        candidate=candidate(),
        principal=AuthenticatedEvalPrincipal("principal:eval", "tenant-a", "auth:valid"),
        repetition_id="first",
        environment_ref="env:local",
    )
    return active


def counts(ledger):
    return {
        "slots": len(ledger.slots),
        "design_only": sum(s.state == "design_only" for s in ledger.slots),
        "authored": sum(s.state == "authored" for s in ledger.slots),
        "executed": sum(s.state == "executed" for s in ledger.slots),
    }


def test_registered_design_alone_leaves_all_142_slots_design_only():
    ledger = build_scenario_slot_ledger(registry(), ())
    assert counts(ledger) == {"slots": 142, "design_only": 142, "authored": 0, "executed": 0}
    assert ledger.extra_cases == ()


def test_authoring_a_slot_case_is_not_execution():
    ledger = build_scenario_slot_ledger(registry().with_authored_cases((case(),)), ())
    assert counts(ledger) == {"slots": 142, "design_only": 141, "authored": 1, "executed": 0}
    states = {s.case_id: s.state for s in ledger.slots}
    assert states[SLOT] == "authored" and states[OTHER_SLOT] == "design_only"


def test_a_protocol_double_or_sdk_semantic_run_does_not_make_a_slot_executed():
    for scope, execute in (
        ("protocol_double", observation),
        ("sdk_semantic", lambda c: replace(observation(c), evaluation_scope="sdk_semantic")),
    ):
        active = run_case(case(), scope, execute)
        assert active.executed_case_ids == ()
        ledger = build_scenario_slot_ledger(active.registry, active.evidence)
        assert counts(ledger)["executed"] == 0 and counts(ledger)["authored"] == 1


def test_a_product_path_run_marks_only_its_own_slot_and_records_the_verdict():
    active = run_case(case(), "isolated_application", isolated)
    assert active.executed_case_ids == (SLOT,)
    ledger = build_scenario_slot_ledger(active.registry, active.evidence)
    assert counts(ledger) == {"slots": 142, "design_only": 141, "authored": 0, "executed": 1}
    executed = next(s for s in ledger.slots if s.case_id == SLOT)
    assert executed.state == "executed" and executed.passed is True
    assert next(s for s in ledger.slots if s.case_id == OTHER_SLOT).state == "design_only"


def test_a_failed_product_run_is_executed_but_not_passed():
    active = run_case(case(), "isolated_application", failing)
    ledger = build_scenario_slot_ledger(active.registry, active.evidence)
    executed = next(s for s in ledger.slots if s.case_id == SLOT)
    assert executed.state == "executed" and executed.passed is False


@pytest.mark.parametrize(
    "degrade",
    [
        lambda v: replace(v, skipped_checks=(v.oracle_results[0].assertion_ref,)),
        lambda v: replace(v, oracle_results=()),
        lambda v: replace(
            v,
            oracle_results=(OracleResult(v.oracle_results[0].assertion_ref, "unknown"),)
            + v.oracle_results[1:],
        ),
        lambda v: replace(v, error_codes=("unsupported_scenario",)),
    ],
)
def test_a_run_without_a_verdict_from_every_required_oracle_is_not_executed(degrade):
    active = run_case(case(), "isolated_application", lambda c: degrade(isolated(c)))
    assert active.executed_case_ids == ()
    ledger = build_scenario_slot_ledger(active.registry, active.evidence)
    assert counts(ledger)["executed"] == 0


def test_an_extra_case_never_promotes_a_design_slot():
    extra = replace(case(), case_id="view-001.admission.normal", case_revision="admission-v1")
    active = run_case(extra, "isolated_application", isolated)
    ledger = build_scenario_slot_ledger(active.registry, active.evidence)
    assert counts(ledger) == {"slots": 142, "design_only": 142, "authored": 0, "executed": 0}
    assert [(e.case_id, e.state) for e in ledger.extra_cases] == [(extra.case_id, "executed")]


def test_evidence_for_a_case_that_was_never_authored_is_rejected():
    active = run_case(case(), "isolated_application", isolated)
    bare = registry()
    with pytest.raises(InvalidValue):
        build_scenario_slot_ledger(bare, active.evidence)


def test_evidence_that_does_not_bind_its_case_content_is_rejected():
    active = run_case(case(), "isolated_application", isolated)
    forged = ExecutionEvidence(
        case=active.evidence[0].case,
        observation=replace(active.evidence[0].observation, case_digest="b" * 64),
    )
    with pytest.raises(InvalidValue):
        build_scenario_slot_ledger(active.registry, (forged,))


def test_runner_refuses_a_slot_case_that_is_not_authored_in_the_registry():
    active = ApplicationScenarioRunner(
        registry=registry(), fixture_resolver=Resolver(), executors=()
    )
    with pytest.raises(InvalidValue):
        active.run(
            case=case(),
            candidate=candidate(),
            principal=AuthenticatedEvalPrincipal("principal:eval", "tenant-a", "auth:valid"),
            repetition_id="first",
            environment_ref="env:local",
        )


def test_an_authored_case_without_an_executor_stays_authored_and_unavailable():
    active = ApplicationScenarioRunner(
        registry=registry().with_authored_cases((case(),)),
        fixture_resolver=Resolver(),
        executors=(),
    )
    result = active.run(
        case=case(),
        candidate=candidate(),
        principal=AuthenticatedEvalPrincipal("principal:eval", "tenant-a", "auth:valid"),
        repetition_id="first",
        environment_ref="env:local",
    )
    assert result.error_codes == ("unsupported_scenario",)
    ledger = build_scenario_slot_ledger(active.registry, active.evidence)
    assert counts(ledger)["executed"] == 0 and counts(ledger)["authored"] == 1
