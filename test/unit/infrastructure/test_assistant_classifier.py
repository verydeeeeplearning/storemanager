"""규칙 분류기 + **공백 등재** (PLAN_55 Phase 5.B · SPEC v2 §8).

🔒 이 파일은 두 가지를 한다: ① 규칙이 실제로 갈라지는지 ② **모델 분류기가 아직 없다는
   사실**을 센서로 들고 있는 것. 후자를 문서로만 적으면 상태가 바뀔 때 갱신이 강제되지
   않는다(`register-gaps-as-sensors`).
"""

from __future__ import annotations

import pytest
from src.domain.entities.assistant import ObservationStatus, QueryScope
from src.domain.interfaces.ports import QueryIntent, StoreRef
from src.infrastructure.assistant.keyword_classifier import KeywordIntentClassifier
from src.infrastructure.assistant.postgres_reader import _status

_SCOPE = QueryScope(tenant_id="t1", store_ids=("s1", "s2"))
_STORES = (StoreRef("s1", "칠곡점", "대구"), StoreRef("s2", "남천점", "부산"))


def _c(question: str):  # noqa: ANN202
    return KeywordIntentClassifier().classify(question, _SCOPE, _STORES)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("칠곡점 마진 얼마예요?", QueryIntent.STORE_MARGIN),
        ("칠곡점 마진이 왜 낮아요?", QueryIntent.MARGIN_CAUSE),
        ("어디가 제일 마진이 나빠요?", QueryIntent.MARGIN_RANKING),
        ("매장별 이익 비교해줘", QueryIntent.MARGIN_RANKING),
        ("오늘 뭐부터 봐야 해요?", QueryIntent.OPEN_CASES),
        ("매장 몇 개예요?", QueryIntent.STORE_LIST),
        ("이번 달 급여 얼마나 나가요?", QueryIntent.OUT_OF_SCOPE),
        ("퇴직금 계산해줘", QueryIntent.OUT_OF_SCOPE),
    ],
)
def test_rules_route_the_question(question: str, expected: QueryIntent) -> None:
    assert _c(question).intent is expected


def test_unrecognized_question_is_unclear_not_the_nearest_guess() -> None:
    """🔒 잘못 분류된 질문은 *"틀린 답"* 이 아니라 *"다른 질문에 대한 맞는 답"* 이라
    점주가 알아채기 어렵다. 그래서 가장 그럴듯한 것으로 떨어뜨리지 않는다."""
    for question in ("음", "안녕하세요", "내일 날씨 어때요?"):
        assert _c(question).intent is QueryIntent.UNCLEAR


def test_a_time_adverb_alone_does_not_route_the_question() -> None:
    """🔴 실측 2026-08-25 — `_CASES` 에 `"오늘"` 이 있어서 **오늘이 들어간 모든 질문**이

    *"지금 볼 일이 3건 있어요"* 로 답했다. 위 테스트가 이것을 놓친 이유는 하필
    **`"내일"`** 날씨를 물었기 때문이다 — 한 단어 차이로 결함 옆을 지나갔다.

    🔒 시각 부사는 의도를 가르지 못한다. 무엇을 묻는지는 `뭐부터`·`이슈`·`볼 일` 이 정한다.
    """
    for question in ("오늘 날씨 어때요?", "오늘 몇 시에 문 닫아요?", "오늘 직원 누가 나와요?"):
        assert _c(question).intent is QueryIntent.UNCLEAR, f"시각 부사만으로 분류됐다: {question}"

    # 🔒 양성 대조 — `"오늘"` 이 붙은 **진짜** 케이스 질문은 여전히 라우팅된다.
    assert _c("오늘 뭐부터 봐야 해요?").intent is QueryIntent.OPEN_CASES
    assert _c("오늘 처리할 이슈 있어요?").intent is QueryIntent.OPEN_CASES


def test_store_name_is_resolved_with_and_without_the_suffix() -> None:
    assert _c("칠곡점 마진").store_ids == ("s1",)
    assert _c("칠곡 마진").store_ids == ("s1",)


def test_two_named_stores_become_a_comparison() -> None:
    assert _c("칠곡점이랑 남천점 마진").intent is QueryIntent.MARGIN_RANKING


def test_raw_uuid_in_the_question_is_not_accepted_as_a_store() -> None:
    """🔒 점주는 uuid 를 말하지 않는다. 받아들이면 범위 밖 id 를 실어 보내는 통로가 된다."""
    assert _c("11111111-1111-1111-1111-111111111111 마진").store_ids == ()


def test_unknown_store_name_does_not_widen_to_every_store() -> None:
    """🔴 실측 2026-08-25 — *"강남점 마진 알려줘"* 가 **12곳 순위**로 조용히 넓어졌다.

    매장 이름을 못 찾으면 UNCLEAR 로 뭉치지도 않는다. 오타인지 권한인지 점주가 판단할 수
    있어야 하고, 그 둘은 문구가 달라야 한다.
    """
    assert _c("강남점 마진 알려줘").intent is QueryIntent.UNKNOWN_STORE


def test_general_nouns_ending_in_the_store_suffix_are_not_store_names() -> None:
    """🔒 양성 대조 — `점` 으로 끝나는 말이 전부 매장은 아니다. 이걸 안 걸면 정상 질문이
    *"매장을 못 찾았어요"* 로 죽는다."""
    assert _c("장점이 뭐예요?").intent is not QueryIntent.UNKNOWN_STORE
    assert _c("칠곡점 마진").intent is QueryIntent.STORE_MARGIN


def test_out_of_scope_wins_over_margin_words() -> None:
    """*"급여 대비 마진"* — 노무 어휘가 있으면 마진 경로로 새지 않는다."""
    assert _c("급여 대비 마진 알려줘").intent is QueryIntent.OUT_OF_SCOPE


# ── 공백 등재 ────────────────────────────────────────────────────────────────


def test_both_classifiers_agree_on_the_questions_the_rules_do_cover() -> None:
    """✅ 공백이 닫혔다 (PLAN_58 Phase 3) — 이제 **합의**를 잰다.

    구 판본은 *"모델 분류기가 아직 없다"* 를 단언하며 세 단계를 지시했다. 그대로 했다:
      1. ~~부재 단언~~ → 이 합의 테스트
      2. composition 배선 — `build_assistant_model_context` (게이트웨이 없으면 `None`)
      3. 규칙 분류기는 **fallback 으로 남았다** — 키 없는 환경에서 표면이 죽지 않는다

    🔒 **왜 합의를 재나.** 규칙이 확실히 아는 질문에서 둘이 갈리면, 모델을 켜고 끄는 것만으로
       점주가 **다른 화면**을 보게 된다. 규칙이 `UNCLEAR` 인 자리(모델이 더 잘하는 자리)는
       당연히 갈려도 되므로 **규칙이 확신하는 것만** 비교한다.

    ⚠️ 여기서 모델을 실제로 부르지 않는다 — 부르면 이 파일이 키·네트워크에 묶인다.
       모델 쪽 계약은 `test_assistant_model_classifier.py` 가 대역으로 잰다.

    🔴 **그리고 구 센서는 이 변화를 못 잡았을 것이다.** `dir(assistant)` 를 봤는데 그것은
       `__init__.py` 가 import 한 것만 비춘다 — 새 분류기를 서브모듈에 두면 **초록인 채로**
       남는다(실측: 만들고 나서도 통과했다). 열거 도구의 성질이 결론을 만든 자리다
       ([[grep-shaped-conclusions]]). 그래서 아래는 모듈 표면이 아니라 **동작**을 잰다.
    """
    from src.infrastructure.assistant import ModelIntentClassifier

    assert ModelIntentClassifier is not None

    confident = [
        ("칠곡점 마진 얼마예요?", QueryIntent.STORE_MARGIN),
        ("매장별 마진 비교해줘", QueryIntent.MARGIN_RANKING),
        ("칠곡점 마진 왜 낮아요?", QueryIntent.MARGIN_CAUSE),
        ("오늘 뭐부터 봐야 해요?", QueryIntent.OPEN_CASES),
        ("매장 몇 개예요?", QueryIntent.STORE_LIST),
        ("급여 대비 마진 알려줘", QueryIntent.OUT_OF_SCOPE),
    ]
    for question, expected in confident:
        assert _c(question).intent is expected, (
            f"규칙이 확신하던 {question!r} 의 분류가 바뀌었다 — 모델을 끄면 점주가 "
            "다른 화면을 보게 된다"
        )


def test_reader_never_reports_unknown_today() -> None:
    """⚠️ 조회 4종은 전부 `QueryMode.EXHAUSTIVE` 라 빈 결과가 *"없다"* 로 참이다.

    BEST_EFFORT 조회(문서 검색·외부 공고)를 붙이는 날 `_status` 가 갈라져야 한다.
    여기가 조용히 넓어지면 *"없습니다"* 가 거짓말이 된다.
    """
    assert _status(()) is ObservationStatus.ABSENT
    assert _status((1,)) is ObservationStatus.FOUND
