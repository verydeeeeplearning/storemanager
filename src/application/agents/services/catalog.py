"""판정 카탈로그.

설계서 6장: 매장 스코프를 코드로 주입하려면 LLM이 질의를 지어내면 안 된다.
그래서 정기 판정 경로는 **각 판정 유형이 필요한 데이터를 미리 선언**하는 방식을 쓴다.
조회 가능한 것은 이 카탈로그에 있는 것뿐이고, 툴도 여기서 생성된다.

`QueryMode`가 빈 결과의 해석을 결정한다 — 이 구분이 Searcher 비용을 좌우한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class QueryMode(StrEnum):
    """빈 결과를 어떻게 해석할지."""

    EXHAUSTIVE = "exhaustive"
    """전수 확인이 가능하다(DB 조회, 스키마 확정). 비면 `absent`."""

    BEST_EFFORT = "best_effort"
    """top-k 문서 검색. 비어도 없다고 단정할 수 없으므로 `unknown`."""


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    """조회 가능한 관측 한 종류."""

    key: str
    mode: QueryMode
    description: str


#: 관측 1-B는 사장님 행동(`owner_operations`)과 에이전트 행동(`case_history`)으로
#: 나뉜다. 전자는 `/store/operations/`, 후자는 `/ledger/`에 있고, 조회 카탈로그에는
#: 둘 다 들어가되 쓰기 주체가 다르다.
JUDGMENT_CATALOG: Mapping[str, CatalogEntry] = {
    entry.key: entry
    for entry in (
        CatalogEntry(
            key="store_profile",
            mode=QueryMode.EXHAUSTIVE,
            description="매장 정합정보 — 업종·면적·인허가·영업시간. 적격 판정의 입력.",
        ),
        CatalogEntry(
            key="criteria",
            mode=QueryMode.EXHAUSTIVE,
            description="이 매장에 적용되는 기준집합. 법정·계약·사용자 명시·벤치마크.",
        ),
        CatalogEntry(
            key="owner_operations",
            mode=QueryMode.EXHAUSTIVE,
            description="사장님 운영 기록 — 발주·정산·인사 등 사장님이 실제로 한 일.",
        ),
        CatalogEntry(
            key="case_history",
            mode=QueryMode.EXHAUSTIVE,
            description="케이스 원장 — 에이전트가 내린 처분 이력. 읽기 전용.",
        ),
        CatalogEntry(
            key="external_notice",
            mode=QueryMode.BEST_EFFORT,
            description="수집된 공고·법령 문서 검색. 비어도 없다고 단정하지 않는다.",
        ),
    )
}
