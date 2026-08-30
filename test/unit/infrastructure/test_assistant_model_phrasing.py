"""모델 문장 작성기 — **권한의 상한과 대역** (PLAN_60 P5.1 · PLAN_58 3.5).

이 파일이 지키는 것은 문장의 품질이 아니다(그건 모델의 일이고 여기서 못 잰다). 지키는
것은 **모델이 틀렸을 때 무슨 일이 일어나는가**다:

| 모델이 | 일어나야 하는 일 |
|---|---|
| 숫자를 지어낸다 | **버린다** — 계산된 문장이 나간다 |
| 숫자를 반올림한다 | 버린다 — 화면과 대화가 갈리면 안 된다 |
| 빈 문자열을 낸다 | 버린다 |
| 소설을 쓴다(길이 초과) | 버린다 |
| 게이트웨이가 BLOCK 한다 | 버린다 |
| 호출이 터진다 | 버린다 |

🔒 **여섯이 전부 "버린다" 인 것이 요점이다.** 이 기능의 실패는 *"문장이 딱딱하다"* 여야
   하고, 절대 *"지어낸 숫자가 나간다"* 나 *"표면이 죽는다"* 여서는 안 된다.

⚠️ 여기서 돌려보내는 것은 **로그를 남기기 위해서**다. 막는 자리는 유스케이스다
   (`test/unit/application/...` · 어떤 어댑터를 꽂아도 보장이 유지되어야 한다).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from src.domain.entities.assistant import (
    AnswerKind,
    Evidence,
    EvidenceColumn,
    EvidenceKind,
    EvidenceLink,
    EvidenceTable,
    QueryAnswer,
)
from src.domain.interfaces.ports import ModelDecision, ModelResult, TokenBudget
from src.infrastructure.assistant.model_classifier import PROMPT_REF as CLASSIFY_PROMPT_REF
from src.infrastructure.assistant.model_classifier import ModelCallContext
from src.infrastructure.assistant.model_phrasing import ModelAnswerPhraser
from test.builders import make_identity, make_policy

_TENANT = "11111111-1111-1111-1111-111111111111"
_QUESTION = "칠곡점 남는 게 얼마나 되나요"


def _answer() -> QueryAnswer:
    return QueryAnswer(
        kind=AnswerKind.ANSWER,
        text="칠곡점 공헌이익률이 23.4% 로 다른 2곳 중앙값 31.0% 보다 7.6%p 낮습니다.",
        evidence=Evidence(
            kind=EvidenceKind.COMPUTATION,
            summary="매장 3곳 공헌이익률 비교 · 2026-08-29",
            method="공헌이익률 = (매출 − 직접원가) ÷ 매출",
            table=EvidenceTable(
                columns=(
                    EvidenceColumn("매장"),
                    EvidenceColumn("매출", numeric=True),
                    EvidenceColumn("공헌이익률", numeric=True),
                ),
                rows=(
                    ("칠곡점", "1,200,000", "23.4%"),
                    ("수성점", "900,000", "31.0%"),
                    ("동성로점", "800,000", "35.0%"),
                ),
                highlight_row=0,
            ),
            links=(EvidenceLink("마진 분석", "/store/margin"),),
        ),
    )


class _Gateway:
    """`complete` 한 번에 정해진 결과를 돌려주는 대역.

    🔒 실물과 같은 봉쇄 의미를 갖는다 — BLOCK 이면 `output_ref` 가 없다
       ([[narrow-test-runs-hide-broken-doubles]]).
    """

    def __init__(self, result: ModelResult | Exception) -> None:
        self._result = result
        self.calls: list[Any] = []

    def complete(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        self.calls.append(request)
        if isinstance(self._result, Exception):
            raise self._result
        return self._result

    def classify(self, request: Any, policy: Any, budget: Any) -> ModelResult:  # pragma: no cover
        raise AssertionError("문장 작성기는 classify 를 쓰지 않는다")

    def embed(self, request: Any, policy: Any, budget: Any) -> Any:  # pragma: no cover
        raise AssertionError("문장 작성기는 embed 를 쓰지 않는다")


def _ok(payload: str) -> ModelResult:
    return ModelResult(
        request_id="asst:phrase:test",
        decision=ModelDecision.EXECUTE,
        output_ref=payload,
        usage={"estimated_cost_krw": 1, "model_name": "deepseek-v4-flash"},
        reason=None,
    )


def _phraser(result: ModelResult | Exception) -> tuple[ModelAnswerPhraser, _Gateway]:
    gateway = _Gateway(result)
    context = ModelCallContext(
        gateway=gateway,  # type: ignore[arg-type]
        policy=replace(make_policy(), tenant_id=_TENANT),
        budget=TokenBudget(max_input_tokens=8000, max_output_tokens=512, max_cost_krw=1000),
        identity=replace(make_identity(), tenant_id=_TENANT),
    )
    return ModelAnswerPhraser(context), gateway


def test_a_faithful_rephrase_is_returned() -> None:
    """막는 것이 목적이 아니다 — 계산된 숫자만 쓴 문장은 그대로 나간다."""
    phraser, _ = _phraser(
        _ok("칠곡점은 지금 공헌이익률이 23.4% 예요. 다른 2곳 중앙값 31.0% 보다 7.6%p 낮습니다.")
    )
    result = phraser.rephrase(question=_QUESTION, answer=_answer())
    assert result is not None
    assert "23.4%" in result


def test_an_invented_number_is_discarded() -> None:
    """🚨 **이 파일의 본문.** 계산하지 않은 숫자가 있으면 문장을 통째로 버린다."""
    phraser, _ = _phraser(_ok("칠곡점 공헌이익률은 23.4% 로, 지난달보다 5%p 떨어졌어요."))
    assert phraser.rephrase(question=_QUESTION, answer=_answer()) is None


def test_rounding_is_discarded_too() -> None:
    """⚠️ 반올림은 친절해 보이지만 **화면의 숫자와 갈린다**."""
    phraser, _ = _phraser(_ok("칠곡점 공헌이익률은 약 23% 입니다."))
    assert phraser.rephrase(question=_QUESTION, answer=_answer()) is None


def test_an_empty_answer_is_discarded() -> None:
    phraser, _ = _phraser(_ok("   "))
    assert phraser.rephrase(question=_QUESTION, answer=_answer()) is None


def test_a_runaway_answer_is_discarded() -> None:
    """길어지면 점주가 안 읽고, 무엇보다 **덧붙일 자리**가 생긴다."""
    phraser, _ = _phraser(_ok("칠곡점은 좋은 매장입니다. " * 40))
    assert phraser.rephrase(question=_QUESTION, answer=_answer()) is None


def test_a_blocked_call_is_discarded() -> None:
    blocked = ModelResult(
        request_id="asst:phrase:test",
        decision=ModelDecision.BLOCK,
        output_ref=None,
        usage=None,
        reason="privacy decision missing",
    )
    phraser, _ = _phraser(blocked)
    assert phraser.rephrase(question=_QUESTION, answer=_answer()) is None


def test_a_raising_gateway_is_discarded() -> None:
    """🔒 표면이 죽는 것보다 딱딱한 문장이 낫다."""
    phraser, _ = _phraser(RuntimeError("provider exploded"))
    assert phraser.rephrase(question=_QUESTION, answer=_answer()) is None


def test_the_request_carries_a_privacy_decision() -> None:
    """🔴 없으면 게이트웨이가 **전 호출을 막는다**(*"PrivacyDecision missing"*).

    ⚠️ 그 실패는 조용하다 — 결정론적 문장이 나가므로 화면은 멀쩡하고 모델만 안 돈다.
    """
    phraser, gateway = _phraser(_ok("칠곡점 공헌이익률은 23.4% 입니다."))
    phraser.rephrase(question=_QUESTION, answer=_answer())
    assert gateway.calls[0].privacy_decision is not None
    assert gateway.calls[0].purpose == "assistant_query"


def test_the_request_id_does_not_collide_with_the_classifier() -> None:
    """🔴 **예약 원장은 `request_id` 로 중복을 판정한다.**

    분류기와 같은 id 를 쓰면 문장 생성이 전부 `model budget request already reserved` 로
    막히고, 그 증상은 조용하다(결정론적 문장이 나가므로 화면은 멀쩡하다).
    """
    phraser, gateway = _phraser(_ok("칠곡점 공헌이익률은 23.4% 입니다."))
    phraser.rephrase(question=_QUESTION, answer=_answer())
    request_id = gateway.calls[0].request_id
    assert request_id.startswith("asst:phrase:"), request_id
    # 분류기가 쓰는 모양(`asst:<run>:<digest>`)과 겹치지 않는다.
    assert gateway.calls[0].prompt_ref != CLASSIFY_PROMPT_REF


def test_the_same_question_reuses_its_request_id() -> None:
    """🔒 재시도는 **멱등**이어야 한다 — 난수를 쓰면 재시도가 두 번째 예약이 된다."""
    first, gateway_a = _phraser(_ok("칠곡점 공헌이익률은 23.4% 입니다."))
    second, gateway_b = _phraser(_ok("칠곡점 공헌이익률은 23.4% 입니다."))
    first.rephrase(question=_QUESTION, answer=_answer())
    second.rephrase(question=_QUESTION, answer=_answer())
    assert gateway_a.calls[0].request_id == gateway_b.calls[0].request_id


def test_phrasing_is_not_deterministic_by_design() -> None:
    """⚠️ 분류(`0.0`)와 다르다 — 매번 똑같으면 **템플릿과 구별되지 않는다**.

    🔒 숫자는 검증기가 잠그고 있으므로 흔들리는 것은 말투뿐이다.
    """
    phraser, gateway = _phraser(_ok("칠곡점 공헌이익률은 23.4% 입니다."))
    phraser.rephrase(question=_QUESTION, answer=_answer())
    assert gateway.calls[0].temperature > 0


def test_no_identifier_leaves_with_the_prompt() -> None:
    """🔒 나가는 것은 **이미 점주에게 보여 준 값**뿐이다 — 매장 이름과 계산된 숫자.

    ⚠️ 매장 uuid 가 실리면 그것은 화면에 없던 식별자가 provider 로 나가는 것이고,
       개인정보 영향평가의 전제(*"이 경로는 이름과 문장만 내보낸다"*)가 깨진다.
    """
    import re

    phraser, gateway = _phraser(_ok("칠곡점 공헌이익률은 23.4% 입니다."))
    phraser.rephrase(question=_QUESTION, answer=_answer())
    payload = str(gateway.calls[0].raw_payload)
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", payload), "uuid 가 프롬프트에 실렸다"


def test_the_evidence_table_is_handed_to_the_model() -> None:
    """모델이 인용할 수 있는 값을 주지 않으면 **인용할 수가 없다**.

    ⚠️ 이것이 빠지면 검증기가 옳게 동작하면서도 기능이 영영 안 뜬다 — 모델이 쓰는 모든
       숫자가 '지어낸 것'이 되기 때문이다. 증상은 *"모델이 답을 안 쓴다"* 뿐이다.
    """
    phraser, gateway = _phraser(_ok("칠곡점 공헌이익률은 23.4% 입니다."))
    phraser.rephrase(question=_QUESTION, answer=_answer())
    payload = gateway.calls[0].raw_payload["messages"][-1]["content"]
    assert "1,200,000" in payload, "근거표가 프롬프트에 실리지 않았다"
    assert "공헌이익률 = (매출 − 직접원가) ÷ 매출" in payload
