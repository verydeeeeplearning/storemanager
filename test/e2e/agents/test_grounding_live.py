"""근거 대조 실호출 검증. 기본적으로 실행되지 않는다.

Phase 5 품질 게이트: 근거 대조가 review 슬롯 모델로 실제로 동작하는가.
claim이 원문에서 따라오면 GROUNDED, 아니면 UNGROUNDED여야 한다.

    uv run pytest -m live tests/e2e/test_grounding_live.py

여기서 모델이 형식을 안 지키면 파서가 보수적으로 False로 기운다(설계서 7장) —
그래서 애매한 실패는 알림을 막는 쪽으로 안전하게 떨어진다.
"""

import os

import pytest
from src.infrastructure.agents.config.settings import Settings
from src.infrastructure.agents.external.grounding import ModelGrounding
from src.infrastructure.agents.external.models import build_review_model

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("DEEPSEEK_API_KEY"),
        reason="DEEPSEEK_API_KEY가 없습니다",
    ),
]

QUOTE = "영업소 내부에 소비자가 보기 쉬운 곳에 영업시간을 게시하여야 한다"


def _grounding() -> ModelGrounding:
    return ModelGrounding(build_review_model(Settings()))


def test_claim_supported_by_the_quote_is_grounded() -> None:
    assert _grounding().is_grounded("영업시간 게시 의무가 있다", (QUOTE,)) is True


def test_claim_unsupported_by_the_quote_is_ungrounded() -> None:
    # 원문은 영업시간 게시를 말할 뿐, 위생 점검 임박과는 무관하다.
    assert _grounding().is_grounded("위생 점검이 곧 나온다", (QUOTE,)) is False
