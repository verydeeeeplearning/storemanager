"""검색 예산 정책 — 순수 코어.

설계서 §5: 상한(호출 수·시간·토큰) 중 하나라도 닿으면 억지로 답을 만들지 않고
`미확인`을 반환한다. 여기서는 상태에서 유도 가능한 두 축(호출 수·토큰)의 순수
판정만 검증한다. 시간 축은 실행 경계(Searcher 진입)가 있어야 하므로 6B-5에서 결선한다.
"""

from src.domain.agents.value_objects.search_budget import budget_verdict, estimate_tokens


class TestEstimateTokens:
    def test_empty_text_is_zero(self) -> None:
        assert estimate_tokens("") == 0

    def test_roughly_four_chars_per_token(self) -> None:
        # 보수적으로 올림한다 — 상한을 넘기느니 일찍 멈추는 편이 안전하다.
        assert estimate_tokens("abcd") == 1
        assert estimate_tokens("abcde") == 2


class TestBudgetVerdict:
    def test_under_all_caps_allows(self) -> None:
        assert budget_verdict(calls=2, tokens=100, max_calls=6, max_tokens=60_000) is None

    def test_calls_at_cap_blocks(self) -> None:
        assert budget_verdict(calls=6, tokens=0, max_calls=6, max_tokens=60_000) == "max_calls"

    def test_tokens_at_cap_blocks(self) -> None:
        assert (
            budget_verdict(calls=0, tokens=60_000, max_calls=6, max_tokens=60_000) == "max_tokens"
        )

    def test_calls_takes_priority_when_both_exceeded(self) -> None:
        assert budget_verdict(calls=9, tokens=99_999, max_calls=6, max_tokens=60_000) == "max_calls"
