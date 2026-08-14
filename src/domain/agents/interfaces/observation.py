"""관측 조회 포트.

Retriever는 에이전트가 아니라 도구 집합이다(설계서 6장). 여기서는 그 도구들이
의존할 인터페이스만 정의하고, 실제 저장소 접근은 infrastructure가 구현한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.value_objects.ids import StoreId


@dataclass(frozen=True, slots=True)
class ObservationQuery:
    """스코프가 확정된 조회 요청.

    `store_id`는 미들웨어가 코드로 채운다. 모델이 정하는 값이 아니다.
    """

    store_id: StoreId
    catalog_key: str


class ObservationPort(Protocol):
    """관측 저장소 조회."""

    def fetch(self, query: ObservationQuery) -> Sequence[Evidence]:
        """질의에 해당하는 근거를 반환한다. 없으면 빈 시퀀스.

        빈 결과를 `absent`로 볼지 `unknown`으로 볼지는 이 포트가 아니라
        카탈로그의 `QueryMode`가 결정한다.
        """
        ...
