"""모델이 쓴 문장의 숫자는 **전부 계산된 것**이어야 한다 (PLAN_60 P5.1 · PLAN_58 3.5).

## 🔴 이 파일이 대신하는 것

봉인을 열기 전에는 답변 문장이 계산된 값 위의 f-string 이었다 — *"근거 없는 숫자"* 가
구조적으로 불가능했다. 모델이 문장을 쓰기 시작하면 그 보장이 사라지고, **여기가 그
자리를 대신한다.** 그래서 이 파일이 무력해지면 환각 방어가 통째로 사라진다.

🔒 그래서 단언의 방향이 한쪽으로 쏠려 있다: *"통과시켜야 하는 것"* 보다 **"막아야 하는
   것"** 을 훨씬 촘촘히 센다. 잘못 통과시키면 점주가 지어낸 숫자를 우리 계산으로 읽고,
   잘못 막으면 문장이 딱딱해질 뿐이다.
"""

from __future__ import annotations

from src.domain.entities.assistant import (
    AnswerKind,
    Evidence,
    EvidenceColumn,
    EvidenceKind,
    EvidenceLink,
    EvidenceTable,
    QueryAnswer,
)
from src.domain.services.numeric_citation import cited_numbers, numbers_in, uncited_numbers


def _answer() -> QueryAnswer:
    """마진 답 하나 — 결정론적 문장 + 근거표."""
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
                    EvidenceColumn("직접원가", numeric=True),
                    EvidenceColumn("공헌이익률", numeric=True),
                ),
                rows=(
                    ("칠곡점", "1,200,000", "919,200", "23.4%"),
                    ("수성점", "900,000", "621,000", "31.0%"),
                    ("동성로점", "800,000", "520,000", "35.0%"),
                ),
                highlight_row=0,
            ),
            links=(EvidenceLink("마진 분석", "/store/margin"),),
        ),
    )


def test_thousands_separators_and_trailing_zeros_are_the_same_number() -> None:
    """표기는 지우고 **값은 지우지 않는다**.

    ⚠️ 이 정규화가 없으면 모델이 근거표의 `1,200,000` 을 문장에서 `1200000` 으로 써도
       *"지어낸 숫자"* 로 막힌다 — 그러면 검증기가 옳은 인용을 거절해 기능이 영영 안 뜬다.
    """
    assert numbers_in("1,200,000원") == ("1200000",)
    assert numbers_in("23.0%") == ("23",)
    assert numbers_in("23.40%") == ("23.4",)
    # 🔴 앞자리 0 — 근거 요약의 `2026-08-29` 와 문장의 `8월 29일` 이 같은 값이어야 한다.
    #    안 그러면 옳은 인용이 지어낸 숫자로 판정되고, 증상은 "모델이 답을 안 쓴다" 다.
    assert numbers_in("2026-08-29") == ("2026", "8", "29")


def test_every_number_in_the_evidence_table_counts_as_cited() -> None:
    """근거표의 값은 **이미 화면에 있다** — 그것을 문장으로 옮기는 것은 창작이 아니다."""
    allowed = cited_numbers(_answer())
    for number in ("1200000", "919200", "31", "35", "23.4", "2026", "8", "29"):
        assert number in allowed, f"{number} 가 인용 가능 집합에 없다"


def test_a_faithful_rephrase_passes() -> None:
    """계산된 숫자만 쓴 문장은 통과한다 — 막는 것이 목적이 아니다."""
    allowed = cited_numbers(_answer())
    rephrased = (
        "칠곡점은 공헌이익률이 23.4% 예요. 다른 두 곳 중앙값 31.0% 보다 7.6%p 낮습니다. "
        "매출 1,200,000원에 직접원가가 919,200원이었어요."
    )
    assert uncited_numbers(rephrased, allowed) == ()


def test_a_fabricated_number_is_caught() -> None:
    """🚨 **이 파일의 본문.** 계산하지 않은 숫자가 하나라도 있으면 잡는다."""
    allowed = cited_numbers(_answer())
    assert uncited_numbers("칠곡점 공헌이익률은 23.4% 이고 작년보다 12% 낮습니다.", allowed) == (
        "12",
    )


def test_rounding_is_not_citation() -> None:
    """⚠️ `23.4%` → `23%` 는 친절해 보이지만 **화면의 숫자와 갈린다**.

    점주가 대화와 마진 화면을 나란히 볼 때만 드러나는 종류의 불일치라 더 나쁘다.
    """
    allowed = cited_numbers(_answer())
    assert uncited_numbers("공헌이익률은 대략 23% 입니다.", allowed) == ("23",)


def test_a_plausible_neighbour_is_still_uncited() -> None:
    """🔒 그럴듯함은 근거가 아니다 — 표에 있는 `31.0` 옆의 `32.0` 은 그냥 지어낸 값이다."""
    allowed = cited_numbers(_answer())
    assert uncited_numbers("다른 곳 중앙값은 32.0% 입니다.", allowed) == ("32",)


def test_dates_are_numbers_too() -> None:
    """예외를 만들면 그 예외가 **지어내기 좋은 자리**가 된다.

    `8월 29일` 을 통과시키는 규칙은 `8월 30일` 도 통과시킨다. 대신 허용 집합에 근거의
    날짜가 들어 있어 옳은 인용은 지나간다.
    """
    allowed = cited_numbers(_answer())
    assert uncited_numbers("2026년 8월 29일 기준입니다.", allowed) == ()
    assert uncited_numbers("2026년 9월 1일 기준입니다.", allowed) == ("9", "1")


def test_repeated_fabrications_collapse_to_one() -> None:
    allowed = cited_numbers(_answer())
    assert uncited_numbers("12% 하락했고, 12% 는 큰 폭입니다.", allowed) == ("12",)


def test_an_answer_without_evidence_still_yields_its_own_numbers() -> None:
    """근거가 없는 답(UNKNOWN 등)도 자기 문장의 숫자는 인용 가능하다."""
    answer = QueryAnswer(
        kind=AnswerKind.UNKNOWN, text="비교할 매장이 1곳뿐이라 순위를 낼 수 없어요."
    )
    assert cited_numbers(answer) == frozenset({"1"})
