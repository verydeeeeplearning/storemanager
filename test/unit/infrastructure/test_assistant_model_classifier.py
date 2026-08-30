"""모델 분류기 — **권한의 상한과 대역** (PLAN_58 Phase 3).

이 파일이 지키는 것은 분류 정확도가 아니다(그건 모델의 일이고 여기서 못 잰다). 지키는 것은
**모델이 틀렸을 때 무슨 일이 일어나는가**다:

| 모델이 | 일어나야 하는 일 |
|---|---|
| 없는 intent 를 낸다 | 버리고 규칙으로 — `UNCLEAR` 로 **바꿔치지 않는다** |
| 매장 이름을 지어낸다 | 아무것과도 안 맞아 사라진다 |
| JSON 이 아닌 것을 낸다 | 규칙으로 |
| 게이트웨이가 BLOCK 한다 | 규칙으로 |
| 호출이 터진다 | 규칙으로 |

🔒 **마지막 넷이 전부 "규칙으로" 인 것이 요점이다.** 표면이 500 으로 죽으면 점주는
   *"AI 가 고장났다"* 를 보고, 그것은 시연에서 가장 나쁜 화면이다.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest
from src.domain.entities.assistant import QueryScope
from src.domain.interfaces.ports import (
    ModelDecision,
    ModelResult,
    QueryIntent,
    StoreRef,
)
from src.infrastructure.assistant.keyword_classifier import KeywordIntentClassifier
from src.infrastructure.assistant.model_classifier import (
    ModelCallContext,
    ModelIntentClassifier,
)
from test.builders import make_identity, make_policy

_TENANT = "11111111-1111-1111-1111-111111111111"
_CHILGOK = "22222222-2222-4222-8222-222222222222"
_SUSEONG = "33333333-3333-4333-8333-333333333333"

_STORES = (
    StoreRef(store_id=_CHILGOK, name="칠곡점"),
    StoreRef(store_id=_SUSEONG, name="수성점"),
)
_SCOPE = QueryScope(tenant_id=_TENANT, store_ids=(_CHILGOK, _SUSEONG))


class _Gateway:
    """`classify` 한 번에 정해진 결과를 돌려주는 대역.

    🔒 **실물과 같은 봉쇄 의미를 갖는다** — BLOCK 이면 `output_ref` 가 없다. 그냥 값을
       돌려주는 대역을 쓰면 테스트가 실물보다 관대해진다
       ([[narrow-test-runs-hide-broken-doubles]]).
    """

    def __init__(self, result: ModelResult | Exception) -> None:
        self._result = result
        self.calls: list[Any] = []

    def classify(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        self.calls.append(request)
        if isinstance(self._result, Exception):
            raise self._result
        return self._result

    def complete(self, request: Any, policy: Any, budget: Any) -> ModelResult:  # pragma: no cover
        raise AssertionError("대화 분류기는 complete 를 쓰지 않는다")

    def embed(self, request: Any, policy: Any, budget: Any) -> Any:  # pragma: no cover
        raise AssertionError("대화 분류기는 embed 를 쓰지 않는다")


def _ok(payload: str) -> ModelResult:
    return ModelResult(
        request_id="asst:test",
        decision=ModelDecision.EXECUTE,
        output_ref=payload,
        usage={"estimated_cost_krw": 1, "model_name": "deepseek-v4-flash"},
        reason=None,
    )


def _classifier(result: ModelResult | Exception) -> tuple[ModelIntentClassifier, _Gateway]:
    gateway = _Gateway(result)
    policy = replace(make_policy(), tenant_id=_TENANT)
    context = ModelCallContext(
        gateway=gateway,  # type: ignore[arg-type]
        policy=policy,
        budget=_budget(),
        identity=replace(make_identity(), tenant_id=_TENANT),
    )
    return ModelIntentClassifier(context, fallback=KeywordIntentClassifier()), gateway


def _budget() -> Any:
    from src.domain.interfaces.ports import TokenBudget

    return TokenBudget(max_input_tokens=8000, max_output_tokens=512, max_cost_krw=1000)


def test_a_well_formed_answer_becomes_the_intent() -> None:
    classifier, gateway = _classifier(
        _ok(json.dumps({"intent": "store_margin", "stores": ["칠곡점"]}))
    )
    result = classifier.classify("칠곡점 남는 게 얼마나 되나요", _SCOPE, _STORES)

    assert result.intent is QueryIntent.STORE_MARGIN
    assert result.store_ids == (_CHILGOK,)
    # 🔒 **규칙 분류기였다면 못 맞혔을 문장이다** — `_MARGIN` 의 여섯 낱말이 하나도 없다.
    #    이 대조가 없으면 모델을 붙인 이유 자체가 증명되지 않는다.
    assert (
        KeywordIntentClassifier().classify("칠곡점 남는 게 얼마나 되나요", _SCOPE, _STORES).intent
        is QueryIntent.UNCLEAR
    )


def test_the_model_never_supplies_a_store_id() -> None:
    """🔒 지어낸 uuid 가 조회 범위가 되는 통로를 만들지 않는다."""
    outsider = "99999999-9999-4999-8999-999999999999"
    classifier, _ = _classifier(
        _ok(json.dumps({"intent": "store_margin", "stores": [outsider, "없는점"]}))
    )
    result = classifier.classify("어디 마진", _SCOPE, _STORES)
    assert result.store_ids == (), "모델이 말한 id/이름이 그대로 범위가 됐다"


def test_a_bare_stem_still_resolves() -> None:
    """점주는 접미사를 자주 뗀다 — *"칠곡"*."""
    classifier, _ = _classifier(_ok(json.dumps({"intent": "store_margin", "stores": ["칠곡"]})))
    assert classifier.classify("칠곡 마진", _SCOPE, _STORES).store_ids == (_CHILGOK,)


def test_a_fenced_json_is_still_read() -> None:
    """⚠️ 울타리를 못 벗기면 **모델이 옳게 답했는데 규칙으로 되돌아간다.**"""
    classifier, _ = _classifier(_ok('```json\n{"intent": "store_list", "stores": []}\n```'))
    assert classifier.classify("매장 몇 개", _SCOPE, _STORES).intent is QueryIntent.STORE_LIST


@pytest.mark.parametrize(
    ("label", "result"),
    [
        ("없는 intent", _ok(json.dumps({"intent": "make_me_a_sandwich", "stores": []}))),
        ("JSON 아님", _ok("칠곡점 마진은 63.1% 입니다")),
        ("빈 출력", _ok("")),
        (
            "게이트웨이 BLOCK",
            ModelResult(
                request_id="asst:test",
                decision=ModelDecision.BLOCK,
                output_ref=None,
                usage={"estimated_cost_krw": 0, "model_name": "deepseek-v4-flash"},
                reason="budget exhausted",
            ),
        ),
        ("호출 예외", RuntimeError("connection reset")),
    ],
)
def test_every_model_failure_falls_back_to_rules(label: str, result: Any) -> None:
    """🔒 다섯 갈래가 전부 **답을 한다.** 어느 하나라도 예외가 새면 표면이 500 이 된다."""
    classifier, _ = _classifier(result)
    # 규칙 분류기가 확실히 잡는 문장을 쓴다 — 대역이 동작했는지 **양성으로** 확인한다.
    answer = classifier.classify("매장 몇 개예요?", _SCOPE, _STORES)
    assert answer.intent is QueryIntent.STORE_LIST, f"{label}: 규칙 대역이 답하지 않았다"


def test_an_unknown_intent_is_not_quietly_turned_into_unclear() -> None:
    """🔒 *"모델이 모르겠다고 했다"* 와 *"모델이 규격을 어겼다"* 를 가른다.

    후자를 `UNCLEAR` 로 바꿔치면 프롬프트가 망가진 것을 영영 모른다 — 화면은 똑같이
    *"무엇을 물으시는지 잘 모르겠어요"* 를 띄운다.
    """
    classifier, _ = _classifier(_ok(json.dumps({"intent": "nonsense", "stores": ["칠곡점"]})))
    # 규칙이 마진으로 잡는 문장을 준다. 바꿔치기했다면 UNCLEAR 가 나왔을 것이다.
    answer = classifier.classify("칠곡점 마진 얼마?", _SCOPE, _STORES)
    assert answer.intent is QueryIntent.STORE_MARGIN


def test_the_request_carries_the_assistant_purpose_and_no_tools() -> None:
    """🔒 목적을 빌리지 않는다 — 감사가 마진 설명의 것이 되면 안 된다(§`model.py`)."""
    classifier, gateway = _classifier(_ok(json.dumps({"intent": "store_list", "stores": []})))
    classifier.classify("매장 몇 개", _SCOPE, _STORES)

    request = gateway.calls[0]
    assert request.purpose == "assistant_query"
    # 🔒 이 표면은 도구를 갖지 않는다. 스키마가 실리면 모델이 도구를 부를 수 있게 된다.
    assert request.tool_schemas == ()
    assert request.temperature == 0.0, "분류가 실행마다 흔들리면 같은 질문이 다른 화면을 연다"


def test_the_store_catalog_is_sent_so_names_can_be_grounded() -> None:
    """없으면 모델이 *"칠곡"* 이 매장인지 지역인지 모른다."""
    classifier, gateway = _classifier(_ok(json.dumps({"intent": "store_list", "stores": []})))
    classifier.classify("매장 몇 개", _SCOPE, _STORES)

    sent = json.dumps(gateway.calls[0].raw_payload, ensure_ascii=False)
    assert "칠곡점" in sent and "수성점" in sent
