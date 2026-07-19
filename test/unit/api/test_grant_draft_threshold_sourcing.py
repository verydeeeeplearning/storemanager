"""draft confidence 임계의 단일 정본 센서 (진단 #21 위생 항목).

같은 임계 0.6이 `grants.py` 세 곳에 하드코딩돼 있었다. 네 값이 우연히 일치해 오작동은
없었지만, 도메인 임계를 조정해도 infra 세 곳은 따라오지 않는 구조였다 — "읽기에선 준비
가능인데 쓰기에서 거부"가 조용히 생기는 씨앗이다(승인 timeout 4중 구현과 같은 형태).

게다가 도메인 헬퍼를 부르는 유일한 사이트는 **반환값을 판정에 쓰지 않아** 공회전했다:

    if not can_generate_draft(confidence=..., stale=stale):
        if grant.confidence < 0.6:          # stale은 이미 위에서 사유로 잡혔다
            draft_reasons.append(...)       # → 안쪽 한 줄과 완전히 동치

이 센서는 리터럴이 다시 스며드는 것을 막는다.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.value_objects.grant_source import (
    DRAFT_CONFIDENCE_THRESHOLD,
    can_generate_draft,
)

_GRANTS_API = Path("src/infrastructure/api/grants.py")

#: 신뢰도 임계로 읽힐 수 있는 부동소수 리터럴. 0.5(저신뢰 배수)·0.8(vision)은 다른 축이라
#: 여기서 다루지 않는다 — 오직 draft 임계값 자체의 재등장만 잡는다.
_THRESHOLD_LITERAL = re.compile(r"confidence\s*[<>=]+\s*0\.\d+")


class TestSingleSourceOfTruth:
    def test_the_api_never_hardcodes_a_confidence_threshold(self) -> None:
        """회귀 고정: 0.6이 세 곳에 흩어져 있던 상태로 되돌아가지 않게 한다."""
        source = _GRANTS_API.read_text(encoding="utf-8")
        hits = _THRESHOLD_LITERAL.findall(source)
        assert not hits, (
            f"{_GRANTS_API}에 신뢰도 임계 리터럴이 남아 있다: {hits} — "
            "DRAFT_CONFIDENCE_THRESHOLD를 import해 쓸 것"
        )

    def test_the_api_imports_the_domain_constant(self) -> None:
        source = _GRANTS_API.read_text(encoding="utf-8")
        assert "DRAFT_CONFIDENCE_THRESHOLD" in source


class TestThresholdSemantics:
    """정본 상수와 헬퍼가 같은 경계를 말하는지 — 둘이 갈라지면 통일의 의미가 없다."""

    def test_the_threshold_itself_is_allowed(self) -> None:
        assert can_generate_draft(confidence=DRAFT_CONFIDENCE_THRESHOLD, stale=False)

    def test_just_below_the_threshold_is_blocked(self) -> None:
        assert not can_generate_draft(confidence=DRAFT_CONFIDENCE_THRESHOLD - 0.01, stale=False)

    def test_stale_blocks_regardless_of_confidence(self) -> None:
        """api가 stale을 별도 사유로 잡는 전제 — 헬퍼도 stale을 독립 차단 사유로 본다."""
        assert not can_generate_draft(confidence=1.0, stale=True)
