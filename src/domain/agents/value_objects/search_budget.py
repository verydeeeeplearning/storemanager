"""검색 예산 정책 — 상한 초과 판정의 순수 규칙.

설계서 §5: 상한에 닿으면 억지로 답을 만들지 않고 `미확인`을 반환한다. 여기서는
호출 수·토큰 두 축의 판정과 토큰 추정만 담는다. 시간 축은 실행 경계가 필요하므로
바깥 계층(Searcher 결선)이 처리한다.

판단은 **보수적**이다 — 상한을 넘기느니 일찍 멈추는 편이 비용·환각 위험 모두에서 안전하다.
"""

from __future__ import annotations

_CHARS_PER_TOKEN = 4

REASON_MAX_CALLS = "max_calls"
REASON_MAX_TOKENS = "max_tokens"


def estimate_tokens(text: str) -> int:
    """대략적 토큰 수. 4자당 1토큰으로 보수적으로 올림한다.

    실제 토크나이저를 부르지 않는 이유: 예산은 안전 상한이지 정밀 회계가 아니다.
    올림 추정이면 실제보다 일찍 멈추므로 상한을 넘길 위험이 없다.
    """
    if not text:
        return 0
    return (len(text) + _CHARS_PER_TOKEN - 1) // _CHARS_PER_TOKEN


def budget_verdict(*, calls: int, tokens: int, max_calls: int, max_tokens: int) -> str | None:
    """상한 초과면 그 사유를, 여유가 있으면 None.

    호출 수를 먼저 본다 — 이미 너무 많이 불렀다면 토큰과 무관하게 멈춰야 한다.
    """
    if calls >= max_calls:
        return REASON_MAX_CALLS
    if tokens >= max_tokens:
        return REASON_MAX_TOKENS
    return None
