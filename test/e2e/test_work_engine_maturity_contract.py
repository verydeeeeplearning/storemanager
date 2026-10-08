"""PLAN_61 Phase 3.5 — 엔진의 **성숙도 불변식** 양쪽: M2 는 단정하고, M1 은 단정하지 못한다.

이 파일은 `test_work_engine_manual_judge.py` 였다. 옛 이행 판정 연결부(`manual_check_judge`)와
그것이 감싸던 사진 AI 판독 사슬(`evaluate_manual_check`)은 운영 호출자가 끝내 생기지 않아
PLAN_70 Phase 3 D-23 에서 지웠다. 그 파일의 시험 5개 중 연결부 자체를 확인하던 셋
(`ManualCheckEvalResult` 투사 키, 비결과 판정 거절, `finalize_projection` 의 dict 거절)은
함께 지웠다. 엔진 불변식을 확인하던 나머지 둘(M1 비단정, 생성자 거절)은 판정자를
`test_work_engine_three_patterns._judge`(성숙도를 그대로 싣는 판정)로 바꿔 여기에 남겼고,
확인된 기준(M2)이 단정하는 쪽의 양성 대조를 하나 더했다.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.maturity import Maturity
from src.infrastructure.agents.work_engine import Verdict

from test.e2e.test_work_engine_three_patterns import _item, _plan, _run

pytestmark = pytest.mark.e2e_loop


def _provisional_plan():
    """업종 기본값으로 채운 기준(확인받지 않음) - 성숙도 M1."""
    return _plan(items=(replace(_item(), provisional=True, default_source="industry:cafe"),))


def test_a_confirmed_standard_asserts_inside_the_engine() -> None:
    """🥇 양성 대조 - 사람이 쓴 기준(M2)은 단정한다.

    없으면 아래 M1 시험이 '엔진이 아예 안 돈다'는 경우에도 통과한다.
    """
    state = _run(_plan())

    verdict = state["verdicts"][0]
    assert verdict["status"] == "PASS"
    assert verdict["asserted"] is True, "사람이 쓴 기준(M2)은 단정한다"


def test_provisional_standard_does_not_assert_and_goes_to_a_human() -> None:
    """🔴 업종 기본값(M1)은 **단정하지 않는다** - 그리고 사람에게 간다(Q4·Q5)."""
    state = _run(_provisional_plan())

    verdict = state["verdicts"][0]
    assert verdict["maturity"] == int(Maturity.M1)
    assert verdict["asserted"] is False
    assert state["route"] == "human", "확인받지 않은 기준이 자동 조치를 내면 안 된다"
    # 🔴 "할 일 없음" 과 "사람이 봐야 함" 을 같은 값으로 적으면 기다리는 run 이 완료로 보인다.
    assert state["decision"] == "NEEDS_HUMAN"
    assert state["effects"] == []


def test_asserting_below_m2_is_refused_by_the_constructor() -> None:
    """🔒 불변식이지 지침이 아니다 - 판정자를 하나 더 만드는 사람은 주석을 안 읽는다."""
    with pytest.raises(InvalidValue):
        Verdict(item_id="i1", status="PASS", maturity=Maturity.M1, asserted=True, projection={})
