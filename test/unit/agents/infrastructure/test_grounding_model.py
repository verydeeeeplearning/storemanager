"""ModelGrounding — review 슬롯 모델로 근거를 대조한다.

Test 5.1: 프롬프트에 claim과 quote만 들어간다.
Test 5.3: 근거 대조는 주입된 모델을 쓴다.

2026-10-07 PLAN_70 B6c: 도너 빌더 `build_model_grounding` 과 그 review 슬롯 배선 시험
(`TestReviewSlotWiring`)은 지웠다. 운영은 composition root 의 `build_agent_grounding` 이
`GatewayBoundModelFactory(model_route="review")` 로 조립하고, review 슬롯 ≠ analyst 슬롯은
`Settings` 검증이 따로 시험된다.
"""

from collections.abc import Sequence

from langchain_core.messages import AIMessage
from src.infrastructure.agents.external.grounding import ModelGrounding
from src.infrastructure.agents.external.grounding_prompt import (
    build_grounding_messages,
    parse_grounding_verdict,
)

from test.support.models import ScriptedChatModel

CLAIM = "영업시간 게시 의무 대상이다"
QUOTES = ("영업소 내부에 영업시간을 게시하여야 한다",)
REASONING_LEAK = "분석가 판단: 이 매장은 카페이므로 대상일 가능성이 높다"


class TestPromptCarriesOnlyClaimAndQuotes:
    def test_prompt_contains_the_claim(self) -> None:
        blob = _flatten(build_grounding_messages(CLAIM, QUOTES))
        assert CLAIM in blob

    def test_prompt_contains_the_quote(self) -> None:
        blob = _flatten(build_grounding_messages(CLAIM, QUOTES))
        assert QUOTES[0] in blob

    def test_prompt_leaks_no_reasoning(self) -> None:
        # 시그니처가 claim, quotes만 받으므로 추론이 프롬프트에 들어갈 자리가 없다.
        blob = _flatten(build_grounding_messages(CLAIM, QUOTES))
        assert REASONING_LEAK not in blob


class TestVerdictParsing:
    def test_grounded_is_true(self) -> None:
        assert parse_grounding_verdict("GROUNDED") is True

    def test_ungrounded_is_false(self) -> None:
        assert parse_grounding_verdict("UNGROUNDED") is False

    def test_ambiguous_answer_is_conservatively_false(self) -> None:
        # 판정 불명은 기각으로 기운다 — 재확인 비용이 오판 비용보다 싸다.
        assert parse_grounding_verdict("잘 모르겠습니다") is False


class TestModelGrounding:
    def test_uses_the_injected_model(self) -> None:
        model = ScriptedChatModel(responses=[AIMessage(content="GROUNDED")], calls=[])
        assert ModelGrounding(model).is_grounded(CLAIM, QUOTES) is True

    def test_ungrounded_verdict_rejects(self) -> None:
        model = ScriptedChatModel(responses=[AIMessage(content="UNGROUNDED")], calls=[])
        assert ModelGrounding(model).is_grounded(CLAIM, QUOTES) is False

    def test_handles_list_shaped_message_content(self) -> None:
        # 일부 모델은 content를 파트 리스트로 돌려준다. 이어붙여 파싱한다.
        model = ScriptedChatModel(responses=[AIMessage(content=["GROUNDED"])], calls=[])
        assert ModelGrounding(model).is_grounded(CLAIM, QUOTES) is True

    def test_only_claim_and_quotes_reach_the_model(self) -> None:
        model = ScriptedChatModel(responses=[AIMessage(content="GROUNDED")], calls=[])
        ModelGrounding(model).is_grounded(CLAIM, QUOTES)
        sent = _flatten_messages(model.calls[0])
        assert CLAIM in sent
        assert QUOTES[0] in sent
        assert REASONING_LEAK not in sent


def _flatten(messages: Sequence[object]) -> str:
    return _flatten_messages(messages)


def _flatten_messages(messages: Sequence[object]) -> str:
    parts: list[str] = []
    for message in messages:
        content = getattr(message, "content", message)
        parts.append(str(content))
    return "\n".join(parts)
