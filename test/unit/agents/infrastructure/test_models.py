"""DeepSeek 모델 레지스트리.

핵심: review 슬롯이 analyst 슬롯과 다름을 런타임에서도 한 번 더 확인한다(설계서 7.1).
설정 로딩이 이미 막지만, 조립 실수를 belt-and-suspenders로 잡는다.
"""

import pytest
from src.infrastructure.agents.config.settings import Settings
from src.infrastructure.agents.external import models

from test.support.models import ScriptedChatModel


class TestResolveChatModel:
    def test_delegates_to_init_chat_model(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: list[str] = []
        sentinel = ScriptedChatModel(responses=[], calls=[])

        def fake_init(model_string: str) -> ScriptedChatModel:
            seen.append(model_string)
            return sentinel

        monkeypatch.setattr(models, "init_chat_model", fake_init)
        result = models.resolve_chat_model("deepseek:deepseek-reasoner")
        assert result is sentinel
        assert seen == ["deepseek:deepseek-reasoner"]


class TestReviewModelIsIndependent:
    def test_equal_slots_raise_at_build_time(self) -> None:
        # Settings 검증을 우회해 조립 실수를 흉내낸다 — 런타임 assert가 그래도 막아야 한다.
        settings = Settings.model_construct(
            analyst_model="deepseek:same",
            review_model="deepseek:same",
        )

        def factory(_s: str) -> ScriptedChatModel:
            return ScriptedChatModel(responses=[], calls=[])

        with pytest.raises(ValueError, match="7.1"):
            models.build_review_model(settings, factory=factory)
