"""대화 표면 read model 계약 (SPEC_에이전트_대화표면_v2 §8 · PLAN_55 Phase 5.B).

🔴 **기존 조회 툴 5종(`retrieve_*`)을 쓰지 않는다.** 그것들은 제품의 관계형 표가 아니라
   별도 문서 저장소(`agent_store`)를 읽는데 **그것이 0행**이고 채우는 production 코드가
   없다. 게다가 `store_id` 하나만 받아 기간·비교·순위를 넣을 수 없다.
   그래서 대화 표면은 **제품 read model 위의 자기 도구 세트**를 갖는다.

🔒 **전부 읽기 전용이다.** 쓰기 도구가 이 포트에 없는 것이 T1~T3 의 구조적 안전장치다 —
   프롬프트가 아니라 **타입이** 막는다(`pytest -m security` 가 부재를 단언한다).

🔒 **범위는 인자가 아니라 `QueryScope` 로 온다.** 모델이 `store_id` 를 지어내도 어댑터가
   `scope.narrow()` 밖으로 나갈 수 없다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:  # pragma: no cover - 타입 전용
    # 🔒 **런타임 import 를 하지 않는다.** `entities/write.py` 가 이미 `ports` 를
    #    import 하므로 여기서 되받으면 순환이다. 그 순환은 import **순서**에 따라만
    #    드러나서, 유닛 테스트가 `entities` 를 먼저 읽으면 조용히 통과한다
    #    ([[import-order-decides-the-cycle]] — 이 파일이 그 교훈의 출처다).
    from src.domain.entities.assistant import QueryAnswer


class ObservationStatus(StrEnum):
    """조회 하나의 결과 상태 — `QueryMode` 가 빈 결과를 어떻게 읽을지 정한 것의 귀결.

    (`src/application/agents/services/catalog.py` 의 EXHAUSTIVE/BEST_EFFORT 와 같은 어휘다.)

    🔒 **이 두 값객체가 `entities` 가 아니라 여기 사는 이유**: 포트 시그니처가 이것들을
       쓰는데, `ports` 가 `entities` 를 import 하면 순환이 생긴다(`entities/write.py` 가
       이미 `ports` 를 import 한다). 실측으로 잡았다 — 유닛 테스트는 `entities` 를 먼저
       import 해서 **통과했고**, `ports` 를 먼저 import 하는 실행 경로에서만 죽었다.
    """

    FOUND = "found"
    ABSENT = "absent"
    """전수 확인 가능한 조회가 비었다 — *"없습니다"* 가 참이다."""
    UNKNOWN = "unknown"
    """확인하지 못했다 — 없다고 **말할 수 없다**."""


@dataclass(frozen=True, slots=True)
class QueryScope:
    """이 대화가 볼 수 있는 범위. 🔒 **서버가 주입한다** — 모델이 넓힐 수 없다."""

    tenant_id: str
    store_ids: tuple[str, ...]

    def permits(self, store_id: str) -> bool:
        return store_id in self.store_ids

    def narrow(self, requested: Sequence[str]) -> tuple[str, ...]:
        """요청받은 매장을 범위 안으로 **축소**한다(거절이 아니다).

        모델이 매장 id 를 지어내도 범위 밖은 조용히 빠진다. 안 찍었으면 범위 전체가 대상이다
        (*"12개 매장 비교해줘"*).
        """
        if not requested:
            return self.store_ids
        return tuple(sid for sid in requested if sid in self.store_ids)


class QueryIntent(StrEnum):
    """질문 하나가 어떤 조회로 내려가는가.

    🔒 **열거다.** 모델이 자유 SQL 을 짓지 않는다 — 조회 가능한 것은 여기 있는 것뿐이고,
       그래서 범위·비용·형태를 서버가 전부 안다(`JUDGMENT_CATALOG` 와 같은 설계).
    """

    STORE_MARGIN = "store_margin"
    """T1 — *"칠곡점 마진 얼마예요?"*"""

    MARGIN_RANKING = "margin_ranking"
    """T2 — *"12곳 중 어디가 제일 나빠요?"* · *"비교해줘"*"""

    MARGIN_CAUSE = "margin_cause"
    """T2 — *"왜 낮아요?"* 메뉴별 원가로 분해한다."""

    OPEN_CASES = "open_cases"
    """T1 — *"오늘 뭐부터 봐야 해요?"*"""

    STORE_LIST = "store_list"
    """T1 — *"매장 몇 개예요?"*"""

    OUT_OF_SCOPE = "out_of_scope"
    """이 표면이 답하지 않기로 한 영역(노무 수당 계산 등). 대안 화면으로 보낸다."""

    UNKNOWN_STORE = "unknown_store"
    """매장 이름처럼 생긴 말이 있는데 **내 범위에 없다**.

    🔴 `UNCLEAR` 와 분리한다 — 이쪽은 무엇을 묻는지는 알지만 **대상을 못 찾은** 것이고,
       문구가 달라야 점주가 오타인지 권한인지 판단할 수 있다. 합치면 *"강남점 마진"* 이
       12곳 순위로 조용히 넓어진다(실측 2026-08-25).
    """

    UNCLEAR = "unclear"
    """무엇을 묻는지 못 알아들었다. 🔴 **추측해서 답하지 않는다.**"""


@dataclass(frozen=True, slots=True)
class ClassifiedIntent:
    """질문 → 조회. `store_ids` 는 아직 **검증 전**이다(범위 축소는 유스케이스가 한다)."""

    intent: QueryIntent
    store_ids: tuple[str, ...] = ()


@runtime_checkable
class QueryIntentClassifierPort(Protocol):
    """자연어 질문을 열거된 조회로 옮긴다.

    🔒 **숫자는 여전히 모델의 일이 아니다.** 수치는 조회 결과에서 결정론적으로 계산된다 —
       그래야 답에 들어간 수치가 *반드시* 계산된 것이 된다.

    ✅ **문장은 2026-08-29 에 열렸다** (PLAN_60 P5.1 · PLAN_58 3.5). 그전에는 이 자리가
       *"숫자와 문장은 결정론적으로 만든다"* 로 못박혀 있었고, 그 문장이 환각 방어의
       전부였다. 지금은 `AnswerPhrasingPort` 가 **계산이 끝난 뒤** 문장을 다시 쓴다.

    🔒 **보장은 프롬프트로 옮겨 가지 않았다.** 다시 쓴 문장은
       `src/domain/services/numeric_citation.py` 가 검사하고, **계산하지 않은 숫자가
       하나라도 있으면 그 문장을 버린다**(결정론적 문장으로 되돌아간다). 즉 순서가
       바뀌었을 뿐 여전히 구조가 막는다 — 모델은 숫자를 만들 기회 자체가 없고,
       만들어 봐야 나가지 못한다.
    """

    def classify(
        self, question: str, scope: QueryScope, stores: tuple[StoreRef, ...]
    ) -> ClassifiedIntent: ...


@runtime_checkable
class AnswerPhrasingPort(Protocol):
    """**계산이 끝난** 답을 사람의 말로 다시 쓴다 (PLAN_60 P5.1).

    🔒 **계산 뒤에 선다.** 숫자는 이미 정해져 있고 이 포트는 그것을 옮겨 적을 뿐이다.
       계산 앞에 모델을 두면 *"근거 없는 숫자"* 가 다시 가능해진다.

    🔒 **`None` 은 정상 응답이다.** 모델이 막히거나(BLOCK) 죽거나 **인용하지 않은 숫자를
       쓰면** `None` 이고, 그때 호출자는 결정론적 문장을 그대로 쓴다. 예외를 올리면
       대화 표면이 죽는데, 이 기능의 실패는 *"문장이 딱딱하다"* 여야 한다.

    ⚠️ 거절(REFUSAL)과 UNKNOWN 은 **넘기지 않는다.** 그것은 권한·부재에 대한 진술이라
       말투를 부드럽게 하면 뜻이 바뀐다 — *"권한이 없어요"* 가 *"곧 보여드릴게요"* 가 된다.
    """

    def rephrase(self, *, question: str, answer: QueryAnswer) -> str | None: ...


@dataclass(frozen=True, slots=True)
class StoreRef:
    store_id: str
    name: str
    region: str | None = None


@dataclass(frozen=True, slots=True)
class StoreMarginRate:
    """한 매장의 그날 공헌이익 — **계산된 값이지 저장된 행이 아니다**.

    그래서 근거가 링크가 아니라 **입력 + 계산식**이 된다(사용자 결정 2026-08-25).
    """

    store_id: str
    name: str
    revenue_krw: int
    direct_cost_krw: int
    margin_rate: float
    """0..1. `(매출 − 직접원가) ÷ 매출`."""


@dataclass(frozen=True, slots=True)
class MenuCostLine:
    """메뉴 1건의 원가 구성 — *"왜 낮아요?"* 의 분해 단위."""

    menu_id: str
    name: str
    unit_cost_krw: int
    sell_price_krw: int
    units_sold: int


@dataclass(frozen=True, slots=True)
class CaseRef:
    case_id: str
    store_id: str | None
    title: str
    severity: str
    lifecycle: str


@dataclass(frozen=True, slots=True)
class ReadResult[T]:
    """조회 하나의 결과.

    🔴 **`status` 가 본체다.** 빈 `rows` 만 보고는 *"없다"* 와 *"확인 못 했다"* 를
       구별할 수 없고, 그 구별이 응답 4유형의 갈림길이다.
    """

    status: ObservationStatus
    rows: tuple[T, ...] = ()


@runtime_checkable
class StoreQueryReaderPort(Protocol):
    """대화 표면이 볼 수 있는 전부. 🔒 **쓰기 메서드가 하나도 없다.**"""

    def list_stores(self, scope: QueryScope) -> ReadResult[StoreRef]: ...

    def margin_rates(
        self, scope: QueryScope, store_ids: tuple[str, ...], business_date: date
    ) -> ReadResult[StoreMarginRate]: ...

    def menu_costs(
        self, scope: QueryScope, store_id: str, business_date: date
    ) -> ReadResult[MenuCostLine]: ...

    def open_cases(self, scope: QueryScope, store_ids: tuple[str, ...]) -> ReadResult[CaseRef]: ...
