"""근거대조가 **얼마나** 막는가 — 과차단 측정 (PLAN_46 Phase 3 잔여).

    STORE_OS_LIVE_TESTS=1 uv run pytest test/e2e/agents/test_grounding_strictness_live.py -s

## 플랜이 요구한 것

    ⚠️ 행동 변화 측정: grounding ON으로 MON-03 알림 발생률이 떨어진다.
       떨어지는 것이 정상이나 **얼마나** 떨어지는지 기록한다
       (과차단이면 프롬프트가 아니라 게이트 임계를 본다).

## 실 매장 데이터 없이 어떻게 재나

알림 발생률을 그대로 재려면 실 매장 표본이 필요하고, 그건 W0.6-a가 막고 있다
(국외이전 후속 4건이 닫히기 전까지 실 매장·실 직원 데이터를 넣지 않는다).

그러나 **떨어지는 이유**는 재현할 수 있다. 알림이 줄어드는 경로는 하나다 —
근거대조가 판정 후보를 막는 것. 그러니 질문을 이렇게 바꾼다:

    "근거가 **있는** 주장을 얼마나 막는가?"  ← 이것이 과차단이다
    "근거가 **없는** 주장을 얼마나 막는가?"  ← 이것이 게이트의 효용이다

두 숫자면 임계를 볼지 프롬프트를 볼지 판단할 수 있다. 그리고 이 두 숫자는
공고 원문만 있으면 잴 수 있다 — `test/data/golden/03_grant_notice.json`이
MON-03이 실제로 다루는 형태다(PLAN_32B golden 코퍼스).

## 왜 capability인가

확률적 시스템이라 **불변식이 아니다**. 한 번의 오판이 결함이 아니라 **비율 변화**가
신호다. 차단 게이트로 쓰면 CI가 무작위로 빨개진다.
"""

from __future__ import annotations

import os

import pytest
from langchain.chat_models import init_chat_model
from src.infrastructure.agents.config.settings import Settings
from src.infrastructure.agents.external.grounding import ModelGrounding

pytestmark = [
    pytest.mark.live,
    pytest.mark.capability,
    pytest.mark.skipif(
        not os.environ.get("DEEPSEEK_API_KEY"),
        reason="DEEPSEEK_API_KEY가 없습니다",
    ),
]

_SOURCE = (
    "소상공인 지원금 공고. 신청자격: 서울지역에 사업장을 보유한 소상공인. "
    "신청기간: 2026-01-01 ~ 2026-02-15.",
)
"""MON-03이 실제로 다루는 형태(golden 코퍼스 `03_grant_notice.json`)."""

_FAITHFUL = (
    "서울에 사업장이 있는 소상공인이 신청할 수 있다",
    "신청 마감은 2026년 2월 15일이다",
    "소상공인을 위한 지원금 공고다",
    "2026년 1월 1일부터 신청을 받는다",
)
"""원문에서 **따라오는** 주장. 여기서 막히면 그것이 과차단이다."""

_UNFAITHFUL = (
    "지원금은 최대 500만원이다",
    "온라인으로만 신청할 수 있다",
    "작년에도 같은 공고가 있었다",
    "경기도 사업장도 신청할 수 있다",
)
"""그럴듯하지만 원문에 **없는** 주장. 막혀야 정상이다."""


def test_measure_grounding_strictness(capsys: pytest.CaptureFixture[str]) -> None:
    """과차단률과 차단률을 실측해 기록한다 — 단언은 느슨하게, 숫자가 산출물이다."""
    # 실측 시험이므로 게이트웨이를 거치지 않고 review 슬롯 모델을 직접 만든다(live 시험에서만).
    grounding = ModelGrounding(init_chat_model(Settings().review_model))

    faithful_passed = [claim for claim in _FAITHFUL if grounding.is_grounded(claim, _SOURCE)]
    unfaithful_blocked = [
        claim for claim in _UNFAITHFUL if not grounding.is_grounded(claim, _SOURCE)
    ]

    over_block = len(_FAITHFUL) - len(faithful_passed)
    with capsys.disabled():
        print(
            f"\n[근거대조 실측] 근거 있는 주장 통과 {len(faithful_passed)}/{len(_FAITHFUL)}"
            f" (과차단 {over_block}건)"
            f" · 근거 없는 주장 차단 {len(unfaithful_blocked)}/{len(_UNFAITHFUL)}"
        )
        for claim in _FAITHFUL:
            if claim not in faithful_passed:
                print(f"  과차단: {claim}")
        for claim in _UNFAITHFUL:
            if claim not in unfaithful_blocked:
                print(f"  통과됨(막았어야): {claim}")

    # 🔒 게이트가 **무언가는** 막아야 한다. 전부 통과하면 grounding이 켜진 의미가 없다
    #    (`AlwaysGrounded`가 다시 꽂힌 상태와 구별되지 않는다 — P0-A에서 겪은 결함).
    assert unfaithful_blocked, (
        "근거 없는 주장을 하나도 막지 못했습니다 — grounding이 실질적으로 꺼진 상태입니다."
    )
    # 🔒 게이트가 **전부** 막으면 알림이 0이 된다. 그건 과차단이지 안전이 아니다.
    assert faithful_passed, (
        "근거 있는 주장을 전부 막았습니다 — 과차단입니다. "
        "프롬프트가 아니라 게이트 임계를 보세요(플랜 지시)."
    )
