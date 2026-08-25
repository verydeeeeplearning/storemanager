"""질문 → 열거된 조회, 모델 없이 (PLAN_55 Phase 5.B · SPEC v2 §8).

🔴 **왜 규칙 기반이 먼저인가.** 모델 분류기가 옳은 최종 형태지만, 이것이 **없으면**
   게이트웨이가 안 붙은 환경(로컬·데모·키 미설정)에서 대화 표면이 통째로 죽는다.
   그리고 이 표면의 하중은 분류가 아니라 **숫자의 출처**에 있다 — 숫자와 문장은 어느
   분류기를 쓰든 조회 결과에서만 나온다(`AnswerStoreQueryUseCase`).

🔒 **못 알아들으면 UNCLEAR 다.** 가장 그럴듯한 것으로 떨어뜨리지 않는다 — 잘못 분류된
   질문은 *"틀린 답"* 이 아니라 *"다른 질문에 대한 맞는 답"* 이라 점주가 알아채기 어렵다.

⚠️ 이것이 **유일한** 분류기로 남으면 안 된다. `test_assistant_classifier.py` 가 모델
   분류기의 부재를 센서로 등재하고 있다(`register-gaps-as-sensors`).
"""

from __future__ import annotations

import re

from src.domain.entities.assistant import QueryScope
from src.domain.interfaces.ports import ClassifiedIntent, QueryIntent, StoreRef

#: 🔒 이 표면이 답하지 않기로 한 영역. 도구가 없어서가 아니라 **권한**이다 —
#:    노무(LAB-01)는 독립 노무사 검수 게이트 뒤에 있다.
_OUT_OF_SCOPE = (
    "급여",
    "월급",
    "임금",
    "수당",
    "퇴직금",
    "연차",
    "주휴",
    "4대보험",
    "노무",
    "세무",
    "부가세",
)

_MARGIN = ("마진", "이익", "수익", "원가", "공헌", "손익")
_CAUSE = ("왜", "이유", "원인", "때문")
_COMPARE = ("비교", "순위", "제일", "가장", "어디가", "어느 매장", "중에", "평균", "표준")
# 🔴 **`"오늘"` 을 넣지 않는다** (실측 2026-08-25). 넣었더니 *"오늘 날씨 어때요?"* ·
#    *"오늘 몇 시에 문 닫아요?"* 가 전부 `OPEN_CASES` 로 떨어져 *"지금 볼 일이 3건
#    있어요"* 라고 답했다. 이것이 이 모듈 머리말이 금지한 바로 그 실패다 — 틀린 답이
#    아니라 **다른 질문에 대한 맞는 답**이라 점주가 알아채지 못한다.
#    시각 부사는 의도를 가르지 못한다. 제안 칩 셋은 `뭐부터`·`처리`·`이슈`·`볼 일` 로
#    이미 걸리므로 `"오늘"` 은 아무 일도 하지 않으면서 오탐만 만들고 있었다.
_CASES = ("할 일", "볼 일", "뭐부터", "먼저", "이슈", "문제", "케이스", "처리")
_STORES = ("매장", "지점", "몇 개", "몇곳", "몇 곳", "목록")

#: *"…점"* 은 한국어 매장 이름의 관습적 접미사다. 앞에 한글 2자 이상이 붙은 것만 센다 —
#: `"이 지점"` 처럼 일반명사에 붙는 경우를 걸러 낸다.
_STORE_NAME_RE = re.compile(r"[가-힣]{2,}점(?![주포])")


def _hits(text: str, needles: tuple[str, ...]) -> bool:
    return any(n in text for n in needles)


class KeywordIntentClassifier:
    """`QueryIntentClassifierPort` 의 규칙 구현."""

    def classify(
        self, question: str, scope: QueryScope, stores: tuple[StoreRef, ...]
    ) -> ClassifiedIntent:
        text = question.strip()
        named = self._named_stores(text, stores)

        if _hits(text, _OUT_OF_SCOPE):
            return ClassifiedIntent(QueryIntent.OUT_OF_SCOPE)

        # 🔴 매장 이름처럼 생겼는데 하나도 안 맞으면 **거기서 멈춘다.** 넘어가면
        #    *"강남점 마진"* 이 전 매장 순위가 되고, 점주는 그 답을 강남점 것으로 읽는다.
        if not named and _STORE_NAME_RE.search(text):
            return ClassifiedIntent(QueryIntent.UNKNOWN_STORE)

        margin = _hits(text, _MARGIN)
        if margin and _hits(text, _CAUSE):
            return ClassifiedIntent(QueryIntent.MARGIN_CAUSE, named)
        if margin and _hits(text, _COMPARE):
            return ClassifiedIntent(QueryIntent.MARGIN_RANKING, named)
        if margin:
            # 매장을 찍었으면 그 매장, 아니면 전체 비교 — 되묻는 것보다 낫다.
            intent = QueryIntent.STORE_MARGIN if len(named) == 1 else QueryIntent.MARGIN_RANKING
            return ClassifiedIntent(intent, named)

        # 🔒 마진 어휘 없이 "왜 낮아요?" 만 온다 — 앞 질문이 마진이었을 때다. 그 문맥은
        #    아직 없으므로(대화 이력 미구현) 못 알아들었다고 말한다. 추측하지 않는다.
        if _hits(text, _CASES):
            return ClassifiedIntent(QueryIntent.OPEN_CASES, named)
        if _hits(text, _STORES):
            return ClassifiedIntent(QueryIntent.STORE_LIST)
        return ClassifiedIntent(QueryIntent.UNCLEAR)

    @staticmethod
    def _named_stores(text: str, stores: tuple[StoreRef, ...]) -> tuple[str, ...]:
        """질문에 이름이 나온 매장. 🔒 **id 는 찾지 않는다** — 점주는 uuid 를 말하지 않고,
        받아들이면 범위 밖 id 를 문장에 실어 보내는 통로가 된다."""
        found: list[str] = []
        for store in stores:
            name = store.name.strip()
            if not name:
                continue
            # "칠곡점" 도 "칠곡" 도 잡는다 — 점주는 접미사를 자주 뗀다.
            stem = re.sub(r"(점|지점)$", "", name)
            if name in text or (len(stem) >= 2 and stem in text):
                found.append(store.store_id)
        return tuple(found)
