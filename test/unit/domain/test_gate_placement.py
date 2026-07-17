"""PLAN_33 P1 — 게이트 배치규칙 순수 도메인 테스트 (non-awaiting, GREEN).

안쪽 루프(L0/L1)는 결정론 Code Gate 필수. judge는 go/no_go(bool)이지 rubric 점수 아님.
"""

from dataclasses import fields
from typing import get_args, get_type_hints

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    EnforcementMode,
    EvalLayerSpec,
    EvaluationContract,
    GateType,
    JudgeVerdict,
)
from src.domain.services.gate_placement import validate_gate_placement


def _layer(level, gate, enf, cats=()):
    return EvalLayerSpec(
        level=level, gate_type=gate, enforcement=enf, blocking=True, judge_categories=cats
    )


def _contract(*layers):
    return EvaluationContract(
        capability="exe01",
        rubric_registry_ref="reg:exe01",
        layers=tuple(layers),
        holdout_dataset_ref="tag:v1",
    )


def test_l0_l1_with_deterministic_code_gate_passes():
    contract = _contract(
        _layer("L0_step", GateType.CODE, EnforcementMode.DETERMINISTIC_BLOCK),
        _layer("L1_run", GateType.CODE, EnforcementMode.DETERMINISTIC_BLOCK),
        _layer("L2_release", GateType.LLM_JUDGE, EnforcementMode.ADVISORY_ALERT, ("relevance",)),
    )
    validate_gate_placement(contract)  # no raise


def test_inner_loop_without_code_gate_rejected():
    # L1이 judge만 가지면(결정론 code 게이트 부재) 거부
    contract = _contract(
        _layer("L1_run", GateType.LLM_JUDGE, EnforcementMode.ADVISORY_ALERT, ("quality",)),
    )
    with pytest.raises(InvalidValue):
        validate_gate_placement(contract)


def test_llm_judge_without_categories_rejected():
    contract = _contract(
        _layer("L2_release", GateType.LLM_JUDGE, EnforcementMode.ADVISORY_ALERT, ()),
    )
    with pytest.raises(InvalidValue):
        validate_gate_placement(contract)


def test_l0_hitl_rejected():
    # L0은 순수·side-effect 0 → HITL 배치 금지
    contract = _contract(_layer("L0_step", GateType.HITL, EnforcementMode.HITL_APPROVAL))
    with pytest.raises(InvalidValue):
        validate_gate_placement(contract)


def test_contract_without_inner_levels_is_allowed():
    # L2/L3만 선언한 계약(예: 릴리스 전용)은 안쪽 결정론 의무 대상 아님
    contract = _contract(
        _layer("L2_release", GateType.CODE, EnforcementMode.DETERMINISTIC_BLOCK),
        _layer("L3_production", GateType.HITL, EnforcementMode.HITL_APPROVAL),
    )
    validate_gate_placement(contract)  # no raise


def test_judge_verdict_is_go_no_go_not_rubric_score():
    # LLM-judge = 카테고리별 go/no_go(bool) + 사유. 연속 rubric 점수/threshold 아님.
    assert set(get_args(get_type_hints(JudgeVerdict)["verdict"])) == {"go", "no_go"}
    field_names = {f.name for f in fields(JudgeVerdict)}
    assert "score" not in field_names
    assert "threshold" not in field_names
    assert "reason" in field_names  # 사유 누적
