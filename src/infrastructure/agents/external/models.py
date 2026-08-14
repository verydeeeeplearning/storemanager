"""DeepSeek 모델 레지스트리.

모델 문자열을 실제 chat model로 resolve하는 유일한 장소. `init_chat_model`은
생성자에서 `DEEPSEEK_API_KEY`를 요구하므로(Phase 3 실측), 여기를 부르는 순간
키가 필요하다. 그래서 composition root는 문자열만 들고 있고, 실제 모델 생성은
근거 대조가 실제로 필요할 때(또는 에이전트 빌드 시점)로 미룬다.

설계서 7.1의 제약 — review 슬롯 ≠ analyst 슬롯 — 을 런타임에서도 한 번 더 확인한다.
설정 로딩(Settings)이 이미 검증하지만, 여기서 조립 실수를 belt-and-suspenders로 막는다.
"""

from __future__ import annotations

from collections.abc import Callable

from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel

from src.infrastructure.agents.config.settings import Settings
from src.infrastructure.agents.external.grounding import ModelGrounding

ModelFactory = Callable[[str], BaseChatModel]


def resolve_chat_model(model_string: str) -> BaseChatModel:
    """`"deepseek:deepseek-reasoner"` 같은 문자열을 chat model로 만든다."""
    return init_chat_model(model_string)


def build_review_model(
    settings: Settings, *, factory: ModelFactory = resolve_chat_model
) -> BaseChatModel:
    """근거 대조에 쓸 review 슬롯 모델. analyst 슬롯과 반드시 다르다."""
    if settings.review_model == settings.analyst_model:
        msg = (
            f"review_model이 analyst_model과 같습니다({settings.review_model!r}). "
            "자기 평가는 통과율만 올리므로 근거 대조는 다른 모델이어야 합니다(설계서 7.1)."
        )
        raise ValueError(msg)
    return factory(settings.review_model)


def build_model_grounding(
    settings: Settings, *, factory: ModelFactory = resolve_chat_model
) -> ModelGrounding:
    """review 슬롯 모델을 꽂은 근거 대조 어댑터."""
    return ModelGrounding(build_review_model(settings, factory=factory))
