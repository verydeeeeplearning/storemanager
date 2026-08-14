"""설정 검증.

설계서 7.1: Analyst의 판정을 같은 모델이 검토하면 통과율만 올라간다.
근거 대조는 반드시 다른 모델이어야 하므로, 조립 시점에 막는다.
"""

import pytest
from pydantic import ValidationError
from src.infrastructure.agents.config.settings import Settings

_DISTINCT_MODELS = {
    "analyst_model": "deepseek:model-a",
    "review_model": "deepseek:model-b",
    "concierge_model": "deepseek:model-a",
    "searcher_model": "deepseek:model-a",
}


class TestModelSlots:
    def test_accepts_distinct_analyst_and_review_models(self) -> None:
        settings = Settings(**_DISTINCT_MODELS)  # type: ignore[arg-type]
        assert settings.analyst_model != settings.review_model

    def test_rejects_identical_analyst_and_review_models(self) -> None:
        with pytest.raises(ValidationError, match="analyst_model"):
            Settings(**{**_DISTINCT_MODELS, "review_model": "deepseek:model-a"})  # type: ignore[arg-type]

    def test_concierge_and_searcher_may_reuse_the_analyst_model(self) -> None:
        # 자기 평가 문제는 근거 대조 축에만 해당한다. 나머지는 재사용해도 된다.
        settings = Settings(**_DISTINCT_MODELS)  # type: ignore[arg-type]
        assert settings.concierge_model == settings.analyst_model
        assert settings.searcher_model == settings.analyst_model

    def test_reads_model_slots_from_environment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("STORE_OS_ANALYST_MODEL", "deepseek:from-env-analyst")
        monkeypatch.setenv("STORE_OS_REVIEW_MODEL", "deepseek:from-env-review")
        settings = Settings()
        assert settings.analyst_model == "deepseek:from-env-analyst"
        assert settings.review_model == "deepseek:from-env-review"

    def test_default_slots_already_satisfy_the_distinctness_rule(self) -> None:
        # .env 없이 import만 해도 설정이 터지지 않아야 Phase 1~4를 키 없이 진행할 수 있다.
        settings = Settings()
        assert settings.analyst_model != settings.review_model
