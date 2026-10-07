"""근거 대조 구현.

설계서 7장의 4축 중 유일하게 모델을 부르는 축. `ModelGrounding`이 review 슬롯
모델로 claim과 원문 발췌를 대조한다. `AlwaysGrounded`는 조립을 키 없이 유지하기
위한 스텁으로 남겨둔다 — 실모델은 composition root에서 명시적으로 꽂는다.
"""

from __future__ import annotations

from collections.abc import Callable

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage

from src.infrastructure.agents.external.grounding_prompt import (
    build_grounding_messages,
    parse_grounding_verdict,
)

PromptBuilder = Callable[[str, tuple[str, ...]], list[BaseMessage]]
VerdictParser = Callable[[str], bool]


class AlwaysGrounded:
    """근거 대조를 하지 않는 스텁. 조립을 키 없이 유지할 때 쓴다.

    이것이 켜져 있는 동안 근거 축은 "evidence가 비었는가"만 본다.
    claim이 원문에서 따라오는지는 검사되지 않는다.
    """

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        return True


class ModelGrounding:
    """review 슬롯 모델로 근거를 대조한다.

    모델은 주입받는다 — 반드시 review 슬롯이어야 하며(analyst 아님), 그 배선은 composition
    root 의 `build_agent_grounding`이 담당한다(옛 도너 빌더 `models.build_model_grounding`은
    2026-10-07 PLAN_70 B6c 에서 지웠다). 여기서는 claim과 quote만 프롬프트로
    옮겨 모델에 넘긴다. 추론 과정은 애초에 인자로 받지 않는다.
    """

    def __init__(
        self,
        model: BaseChatModel,
        *,
        prompt: PromptBuilder = build_grounding_messages,
        parse: VerdictParser = parse_grounding_verdict,
    ) -> None:
        self._model = model
        self._prompt = prompt
        self._parse = parse

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        response = self._model.invoke(self._prompt(claim, quotes))
        return self._parse(_text_of(response.content))


def _text_of(content: object) -> str:
    # AIMessage.content는 str이거나 파트 리스트다. 리스트면 이어붙인다.
    if isinstance(content, list):
        return " ".join(str(part) for part in content)
    return str(content)
