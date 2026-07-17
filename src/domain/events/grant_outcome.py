"""telemetry 이벤트 — grant.outcome (PLAN_04 Phase 5 · SPEC §6.3 · PLAN_31 T12-F9).

매칭→초안 후 실제 '수령 성공/실패'를 업종(biz_type)별로 집계하기 위한 이벤트. 매칭 정확도
(matched 중 awarded 비율) 산출의 입력이다. Literal/타입 위반은 런타임 검증으로 거부한다
(dataclass만으로 Literal 강제 불가 → __post_init__).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

_EVENT_NAME = "grant.outcome"


@dataclass(frozen=True)
class GrantOutcomeEvent:
    event: Literal["grant.outcome"]
    tenant_id: str
    biz_type: str
    grant_id: str
    matched: bool  # 매칭되어 초안/추천이 갔는가
    awarded: bool  # 실제 수령 성공(사장 보고/확인 기반)

    def __post_init__(self) -> None:
        if self.event != _EVENT_NAME:
            raise ValueError(f"event는 {_EVENT_NAME!r}여야 함 (받음: {self.event!r})")
        if not isinstance(self.matched, bool):
            raise TypeError("matched는 bool여야 함")
        if not isinstance(self.awarded, bool):
            raise TypeError("awarded는 bool여야 함")
        if not self.biz_type:
            raise ValueError("biz_type는 비어 있을 수 없음")
