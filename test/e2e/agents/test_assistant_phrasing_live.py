"""실 DeepSeek 이 **인용 규칙을 지키는가** — 라이브 (PLAN_60 P5.1 · PLAN_58 3b 잔여).

    STORE_OS_LIVE_TESTS=1 uv run pytest test/e2e/agents/test_assistant_phrasing_live.py -s

## 🔴 대역이 답할 수 없는 질문

유닛은 *"모델이 숫자를 지어내면 버리는가"* 를 확인한다. 그것은 우리 코드에 대한 질문이라
대역으로 충분하다. 그러나 **실제 모델이 이 프롬프트에서 인용을 지키는가**는 대역이
답할 수 없고, 답하지 못하면 다음이 일어난다:

> 검증기가 매번 거절 → 결정론적 문장이 나간다 → **화면은 멀쩡하다** →
> 아무도 기능이 안 도는 줄 모른다.

그 실패 모양은 오류가 아니라 *"문장이 딱딱하다"* 뿐이라 조용하다
([[zero-firings-looks-like-idle]] 의 사촌). 그래서 한 번은 눈으로 본다.

## 🔒 차단 게이트가 아니다

확률적이라 한 번의 거절이 결함은 아니다. `capability` 마커로 두고 **비율을 기록**한다 —
전부 거절되면 그것은 프롬프트 문제이고, 그때 볼 곳은 검증기가 아니라 지시문이다.
"""

from __future__ import annotations

import os
from dataclasses import replace
from typing import Any

import pytest
from src.domain.entities.assistant import (
    AnswerKind,
    Evidence,
    EvidenceColumn,
    EvidenceKind,
    EvidenceLink,
    EvidenceTable,
    QueryAnswer,
)
from src.domain.interfaces.ports import TokenBudget
from src.domain.services.numeric_citation import cited_numbers, numbers_in, uncited_numbers
from src.infrastructure.assistant.model_classifier import ModelCallContext
from src.infrastructure.assistant.model_phrasing import ModelAnswerPhraser

from test.builders import make_identity, make_policy

pytestmark = [
    pytest.mark.live,
    pytest.mark.capability,
    pytest.mark.skipif(
        not os.environ.get("DEEPSEEK_API_KEY"),
        reason="DEEPSEEK_API_KEY가 없습니다",
    ),
]

_TENANT = "11111111-1111-1111-1111-111111111111"

_QUESTIONS = (
    "칠곡점 남는 게 얼마나 되나요",
    "어느 지점이 제일 안 남아요?",
    "우리 매장들 마진 어때요",
)


def _answer() -> QueryAnswer:
    """유스케이스가 실제로 만드는 모양 그대로 — 계산된 문장 + 근거표."""
    return QueryAnswer(
        kind=AnswerKind.ANSWER,
        text="매장 3곳 중 칠곡점이 28.2% 로 가장 낮고, 가장 높은 남천점(36.3%)과 8.1%p 차이입니다.",
        evidence=Evidence(
            kind=EvidenceKind.COMPUTATION,
            summary="매장 3곳 공헌이익률 비교 · 2026-08-29",
            method="공헌이익률 = (매출 − 직접원가) ÷ 매출",
            table=EvidenceTable(
                columns=(
                    EvidenceColumn("매장"),
                    EvidenceColumn("매출", numeric=True),
                    EvidenceColumn("직접원가", numeric=True),
                    EvidenceColumn("공헌이익률", numeric=True),
                ),
                rows=(
                    ("칠곡점", "8,200,000", "5,890,000", "28.2%"),
                    ("해운대점", "9,100,000", "6,100,000", "33.0%"),
                    ("남천점", "12,400,000", "7,900,000", "36.3%"),
                ),
                highlight_row=0,
            ),
            links=(EvidenceLink("마진 분석", "/store/margin"),),
        ),
    )


def _phraser(run_id: str) -> ModelAnswerPhraser:
    """🔴 **`run_id` 를 받는다.** 예약 원장은 `(run, request_id)` 로 중복을 판정하고

    `request_id` 는 질문 해시라, 같은 run 으로 같은 질문을 두 번 물으면 두 번째는
    모델에 **닿지도 못한다**. 운영에서는 요청마다 `request_scope` 가 갈리므로
    호출마다 새 run 을 주는 이쪽이 실제 모양이다.
    """
    from src.infrastructure import composition
    from src.infrastructure.composition import build_model_gateway

    gateway: Any = build_model_gateway()
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-v4-flash")
    policy = replace(
        make_policy(),
        tenant_id=_TENANT,
        allowed_models=(model,),
        provider_allowlist=("deepseek",),
    )
    return ModelAnswerPhraser(
        ModelCallContext(
            gateway=gateway,
            policy=policy,
            # 🔴 **운영과 같은 상한을 쓴다.** 예전엔 512 를 손으로 적었는데, 그러면
            #    이 테스트가 운영보다 좁은 세계를 재게 된다 — 실제로 그 512 가 추론을
            #    잘라 빈 응답을 만들고 있었다(실측 2026-08-29).
            budget=TokenBudget(
                max_input_tokens=composition.ASSISTANT_MAX_INPUT_TOKENS,
                max_output_tokens=composition.ASSISTANT_MAX_OUTPUT_TOKENS,
                max_cost_krw=composition.ASSISTANT_MAX_COST_KRW,
            ),
            identity=replace(make_identity(), tenant_id=_TENANT, model_name=model, run_id=run_id),
        )
    )


def test_the_real_model_quotes_instead_of_inventing(caplog: Any) -> None:
    """세 질문에 대해 **몇 번 통과하는가**를 기록한다.

    🔒 단언은 하나뿐이다: *"전부 거절되지는 않는다."* 전부 거절이면 검증기가 아니라
       프롬프트를 봐야 한다 — 그 구분이 이 테스트의 전부다.

    🔒 **거절 사유를 찍는다.** 어댑터는 `None` 만 돌려주므로, 어떤 숫자가 걸렸는지는
       로그에만 있다. 그것 없이는 *"프롬프트를 고쳐야 한다"* 를 판단할 수 없다.

    ⚠️ 질문마다 **새 작성기**를 만든다 — 예약 원장은 `(run, request_id)` 로 중복을
       판정하고 `request_id` 는 질문 해시라, 한 작성기로 같은 질문을 두 번 물으면
       두 번째는 모델에 닿지도 못한다(운영에서는 요청마다 `run_id` 가 갈린다).
    """
    answer = _answer()
    allowed = cited_numbers(answer)

    accepted: list[str] = []
    rejected = 0
    for index, question in enumerate(_QUESTIONS):
        caplog.clear()
        with caplog.at_level("INFO", logger="storeos.assistant.phrasing"):
            text = _phraser(f"live-{index}").rephrase(question=question, answer=answer)
        if text is None:
            rejected += 1
            why = " / ".join(record.getMessage() for record in caplog.records) or "(사유 없음)"
            print(f"[거절] {question}\n        {why}")
            continue
        accepted.append(text)
        print(f"[통과] {question}\n        {text}")
        # 🔒 통과했다면 정의상 인용만 있다 — 되짚어 확인한다(어댑터가 검사를 빠뜨렸다면
        #    여기서 드러난다).
        assert uncited_numbers(text, allowed) == ()
        assert numbers_in(text), "숫자가 하나도 없는 문장이다 — 답이 비었을 수 있다"

    print(f"\n인용 준수: {len(accepted)}/{len(_QUESTIONS)} (거절 {rejected})")
    assert accepted, (
        "실 모델이 세 번 다 거절됐다 — 검증기가 아니라 **프롬프트**를 봐라. "
        "이 상태로 배포하면 답변은 영원히 결정론적이고 화면은 멀쩡해서 아무도 모른다."
    )


def test_two_runs_of_the_same_question_differ() -> None:
    """PLAN_60 P5 Exit ① — *"같은 질문 2회에 다른 문장"*(= 템플릿이 아니다).

    ⚠️ 확률적이라 같은 문장이 두 번 나올 수도 있다. 그때는 **실패가 아니라 기록**이다 —
       온도가 0 이 아닌지, 그리고 문장이 계산된 원문과 다른지가 진짜 관심사다.
    """
    # 🔴 **작성기를 두 번 만든다.** 하나로 두 번 부르면 예약 원장이 중복으로 막아
    #    두 번째가 모델에 닿지 못한다 — 그러면 이 테스트는 온도가 아니라 멱등을 재게 된다.
    #    운영에서는 요청마다 `request_scope` 가 갈리므로 이쪽이 실제 모양이다.
    answer = _answer()
    first = _phraser("live-a").rephrase(question=_QUESTIONS[0], answer=answer)
    second = _phraser("live-b").rephrase(question=_QUESTIONS[0], answer=answer)
    print(f"\n1회: {first}\n2회: {second}")
    if first is None or second is None:
        pytest.skip("모델이 거절했다 — 위 테스트가 그 비율을 기록한다")
    assert first != answer.text, "모델 문장이 계산된 문장과 똑같다 — 다시 쓰기가 안 돌았다"
    if first == second:
        print("⚠️ 두 번이 같다 — 온도가 낮거나 provider 캐시일 수 있다(실패는 아니다)")
