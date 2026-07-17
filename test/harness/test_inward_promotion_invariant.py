"""PLAN_33 P4 — 안쪽 승급 플라이휠 불변식 센서 (always-green, 마커 없음).

'traces are not automatically datasets': 3단계 게이트(SME 승인·redaction·assertion eval)를
모두 통과한 trace만 golden dataset으로 승격된다. 이 불변식은 상시 실행 센서로 코드 강제한다.
"""

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import FeedbackFlywheelEntry
from src.domain.services.flywheel import assert_promotion_consistency, is_promotable


def _entry(*, sme=False, red=False, assertion=False, status="candidate"):
    return FeedbackFlywheelEntry(
        source_run_id="run-1",
        target_dataset_ref="tag:v1",
        inputs_ref="in:1",
        outputs_ref="out:1",
        correction_ref=None,
        sme_approved=sme,
        redaction_applied=red,
        assertion_eval_passed=assertion,
        promotion_status=status,
    )


def test_all_three_gates_passed_is_promotable():
    assert is_promotable(_entry(sme=True, red=True, assertion=True))


def test_any_gate_missing_is_not_promotable():
    assert not is_promotable(_entry(sme=True, red=True, assertion=False))
    assert not is_promotable(_entry(sme=True, red=False, assertion=True))
    assert not is_promotable(_entry(sme=False, red=True, assertion=True))


def test_promoted_without_three_gates_is_rejected():
    with pytest.raises(InvalidValue):
        assert_promotion_consistency(_entry(sme=True, red=True, assertion=False, status="promoted"))


def test_promoted_with_three_gates_is_consistent():
    assert_promotion_consistency(_entry(sme=True, red=True, assertion=True, status="promoted"))


def test_candidate_and_rejected_are_not_constrained():
    # 아직 promoted가 아니면 3단계 미충족이어도 일관성 위반 아님(후보 단계)
    assert_promotion_consistency(_entry(status="candidate"))
    assert_promotion_consistency(_entry(status="rejected"))
