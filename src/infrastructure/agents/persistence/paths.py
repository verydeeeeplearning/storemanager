"""저장소 경로 레이아웃.

설계서 3장의 4계층. 경로는 물리적 배치이므로 도메인이 아니라 여기에 둔다.
도메인은 포트(LedgerPort 등)로만 저장소를 안다.

| 경로          | 내용                              | 격리     | 쓰기 주체            |
|---------------|-----------------------------------|----------|----------------------|
| /scratch/     | 한 런의 중간 산출                 | 스레드   | 에이전트             |
| /store/       | 매장 프로필·기준집합·운영 스냅샷  | 매장별   | Concierge(제한)      |
| /ledger/      | 케이스 원장·처분 기록             | 매장별   | 미들웨어만           |
| /shared/      | 검색 캐시·법령 원문               | 없음     | Searcher만           |
"""

from __future__ import annotations

from typing import Final

SCRATCH_PREFIX: Final = "/scratch/"
STORE_PREFIX: Final = "/store/"
LEDGER_PREFIX: Final = "/ledger/"
SHARED_PREFIX: Final = "/shared/"

# /store/ 하위 구획 -----------------------------------------------------------
CRITERIA_PREFIX: Final = "/store/criteria/"
"""기준집합. Concierge와 오프라인 Reviewer만 쓴다."""

OPERATIONS_PREFIX: Final = "/store/operations/"
"""관측 1-B 중 **사장님 행동 기록**. Retriever 조회 카탈로그에 포함된다.

에이전트 행동 기록은 여기가 아니라 /ledger/ 로 간다.
"""

PROFILE_PREFIX: Final = "/store/profile/"
"""매장 프로필. 적격 판정의 입력."""

# /shared/ 하위 구획 ----------------------------------------------------------
NOTICES_PREFIX: Final = "/shared/notices/"
"""수집된 공고·법령 문서. 매장 무관 공용 캐시."""

ROUTED_PREFIXES: Final = (STORE_PREFIX, LEDGER_PREFIX, SHARED_PREFIX)
"""CompositeBackend 라우트 키. /scratch/ 는 default 백엔드가 받는다."""


def split_route(path: str) -> tuple[str, str]:
    """전체 경로를 (라우트 접두사, 스토어 키)로 나눈다.

    CompositeBackend와 같은 규약이다 — 라우트 접두사는 제거되고 나머지가
    스토어 키가 된다. `/store/criteria/` → `("/store/", "/criteria/")`.

    Raises:
        ValueError: 어떤 라우트에도 속하지 않는 경로일 때.
    """
    for prefix in sorted(ROUTED_PREFIXES, key=len, reverse=True):
        if path.startswith(prefix):
            return prefix, path[len(prefix.rstrip("/")) :]
    msg = f"라우트에 속하지 않는 경로입니다: {path!r}. 가능한 접두사: {ROUTED_PREFIXES}"
    raise ValueError(msg)
