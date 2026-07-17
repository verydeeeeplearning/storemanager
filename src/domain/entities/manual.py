"""EXE-01 매뉴얼 도메인 — Manual(공간×시간×체크리스트) (PLAN_03 Phase 1 · SPEC §12.2).

외부 무의존(Clean Arch). 매뉴얼 정의는 테넌트 OKF에서 오지만, 도메인 엔티티는 순수 값이다.
이행판정 규칙은 결정적(룰)이며 Vision 결과(confidence)와는 분리된다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True)
class ChecklistItem:
    """체크리스트 항목. required=False는 선택 항목(미완료여도 FAIL 아님)."""

    id: str
    description: str
    required: bool = True


@dataclass(frozen=True)
class Manual:
    """공간(space)×시간대(slot)별 체크리스트 정의 (테넌트 OKF Manual concept)."""

    id: str
    tenant_id: str
    space: str
    slot: str
    items: tuple[ChecklistItem, ...]
    version: int = 1

    def required_item_ids(self) -> frozenset[str]:
        return frozenset(item.id for item in self.items if item.required)


class CheckStatus(StrEnum):
    """이행판정 결과 (구조화 출력 계약의 status Literal과 정합)."""

    PASS = "PASS"
    FAIL = "FAIL"
    INVALID = "INVALID"
