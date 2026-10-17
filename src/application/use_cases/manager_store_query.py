"""매니저의 매장 조회: 질문 패널과 같은 계산을 열거된 조회 종류로 부른다 (P71-Q87).

계산, 근거 표, 계산식, 거절 규칙은 `AnswerStoreQueryUseCase`가 하나뿐이다. 이 모듈은 모델이 고른
조회 종류를 고정된 분류 결과로 바꿔 그 use case에 넘길 뿐이며, 계산을 새로 쓰지 않는다.

범위는 `scope` 공급 함수에서만 온다. 모델 인자인 `store_ids`는 그 범위를 좁히는 용도가 아니라 대상
지정이며, 범위 밖 매장이 하나라도 있으면 use case가 축소하지 않고 거절한다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Final

from src.application.use_cases.answer_store_query import AnswerStoreQueryUseCase
from src.domain.entities.assistant import AnswerKind, ObservationStatus, QueryAnswer, QueryScope
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    CaseRef,
    ClassifiedIntent,
    MenuCostLine,
    QueryIntent,
    ReadResult,
    StoreMarginRate,
    StoreQueryReaderPort,
    StoreRef,
)

#: 모델이 고를 수 있는 조회 종류. 질문 패널의 열거된 조회 다섯 가지와 같다.
STORE_QUERY_KINDS: Final = MappingProxyType(
    {
        "store_list": QueryIntent.STORE_LIST,
        "store_margin": QueryIntent.STORE_MARGIN,
        "margin_ranking": QueryIntent.MARGIN_RANKING,
        "margin_cause": QueryIntent.MARGIN_CAUSE,
        "open_cases": QueryIntent.OPEN_CASES,
    }
)
#: 영업일이 계산 입력인 조회. 날짜가 없으면 오늘로 추정하지 않고 확인 불가로 답한다.
DATE_REQUIRED_KINDS: Final = frozenset({"store_margin", "margin_ranking", "margin_cause"})
MAX_STORE_IDS: Final = 20
MAX_STORE_ID_CHARS: Final = 64
#: 영업일을 쓰지 않는 조회(매장 목록, 미해결 업무)에 넘기는 자리 채움 값이다. 읽히지 않는다.
_UNUSED_DAY: Final = date.min
_DATE_NEEDED: Final = (
    "이 조회는 영업일이 필요합니다. business_date(YYYY-MM-DD)를 명시해 다시 요청해야 합니다."
)


@dataclass(frozen=True, slots=True)
class StoreQueryOutcome:
    answer: QueryAnswer
    #: `store_list`에서만 채운다. 이후 호출에서 매장을 지정할 때 쓰는 id를 모델에 알려 준다.
    stores: tuple[StoreRef, ...] = ()


@dataclass(frozen=True, slots=True)
class _FixedIntent:
    """모델 분류기를 거치지 않고 이미 정해진 조회 종류를 돌려주는 분류기."""

    intent: QueryIntent
    store_ids: tuple[str, ...]

    def classify(
        self, question: str, scope: QueryScope, stores: tuple[StoreRef, ...]
    ) -> ClassifiedIntent:
        return ClassifiedIntent(self.intent, self.store_ids)


class _ListingRecorder:
    """읽기 포트를 그대로 위임하면서 매장 목록 결과만 기억한다. 같은 조회를 두 번 읽지 않는다."""

    def __init__(self, reader: StoreQueryReaderPort) -> None:
        self._reader = reader
        self.stores: ReadResult[StoreRef] | None = None

    def list_stores(self, scope: QueryScope) -> ReadResult[StoreRef]:
        self.stores = self._reader.list_stores(scope)
        return self.stores

    def margin_rates(
        self, scope: QueryScope, store_ids: tuple[str, ...], business_date: date
    ) -> ReadResult[StoreMarginRate]:
        return self._reader.margin_rates(scope, store_ids, business_date)

    def menu_costs(
        self, scope: QueryScope, store_id: str, business_date: date
    ) -> ReadResult[MenuCostLine]:
        return self._reader.menu_costs(scope, store_id, business_date)

    def open_cases(self, scope: QueryScope, store_ids: tuple[str, ...]) -> ReadResult[CaseRef]:
        return self._reader.open_cases(scope, store_ids)


def _checked_store_ids(store_ids: Sequence[str]) -> tuple[str, ...]:
    ids = tuple(store_ids)
    if (
        len(ids) > MAX_STORE_IDS
        or len(set(ids)) != len(ids)
        or any(
            not isinstance(item, str) or not item.strip() or len(item) > MAX_STORE_ID_CHARS
            for item in ids
        )
    ):
        raise InvalidValue(f"store_ids must be at most {MAX_STORE_IDS} unique store ids")
    return ids


@dataclass(frozen=True)
class ManagerStoreQuery:
    """한 번의 매니저 run이 쥔 접수자에 결속한 매장 조회.

    `scope`는 호출마다 현재 멤버십으로 범위를 다시 정한다. 권한이 철회되면 그 함수가 예외를 올리고,
    이 use case는 빈 결과로 바꾸지 않는다.
    """

    reader: StoreQueryReaderPort
    scope: Callable[[], QueryScope]
    #: 계산을 맡는 use case 의 생성자. 조립(`build_manager_store_query`)이 명시해 넘긴다.
    answer_factory: Callable[..., AnswerStoreQueryUseCase] = AnswerStoreQueryUseCase

    def run(
        self,
        *,
        kind: str,
        store_ids: Sequence[str] = (),
        business_date: date | None = None,
    ) -> StoreQueryOutcome:
        intent = STORE_QUERY_KINDS.get(kind)
        if intent is None:
            raise InvalidValue("store query kind is not one of the listed reads")
        targets = _checked_store_ids(store_ids)
        scope = self.scope()
        if kind in DATE_REQUIRED_KINDS and business_date is None:
            return StoreQueryOutcome(QueryAnswer(kind=AnswerKind.UNKNOWN, text=_DATE_NEEDED))
        recorder = _ListingRecorder(self.reader)
        answer = self.answer_factory(
            reader=recorder, classifier=_FixedIntent(intent, targets)
        ).execute(question=kind, scope=scope, business_date=business_date or _UNUSED_DAY)
        listed = recorder.stores
        if (
            intent is QueryIntent.STORE_LIST
            and answer.kind is AnswerKind.ANSWER
            and listed is not None
            and listed.status is ObservationStatus.FOUND
        ):
            return StoreQueryOutcome(answer, listed.rows)
        return StoreQueryOutcome(answer)
