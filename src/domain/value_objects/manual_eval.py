"""이행판정 규칙 — 순수 도메인 결정 함수 (PLAN_03 Phase 1 · SPEC §12.2).

photo 무효(흐림/누락)면 INVALID, 필수 항목이 하나라도 미완료면 FAIL, 전부 완료면 PASS.
결정적 규칙 — Vision confidence와 분리(confidence 게이트는 grader/application 소관).
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.entities.manual import CheckStatus, Manual


@dataclass(frozen=True)
class ItemResult:
    item_id: str
    done: bool


def judge(
    manual: Manual, item_results: tuple[ItemResult, ...], *, photo_valid: bool
) -> CheckStatus:
    """체크리스트 대비 이행판정. photo_valid=False면 즉시 INVALID."""
    if not photo_valid:
        return CheckStatus.INVALID
    done_ids = {r.item_id for r in item_results if r.done}
    if manual.required_item_ids() <= done_ids:
        return CheckStatus.PASS
    return CheckStatus.FAIL
