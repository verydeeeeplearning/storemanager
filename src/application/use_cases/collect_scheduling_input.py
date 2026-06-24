"""스케줄 입력 수집 use case — 가용시간·가중치/선호도·수요·피크·매장규칙 (Phase 2).

PLAN_05 PEO-01 Phase 2 · SPEC §8.2 · §14.2.
USER-INPUT(가용시간·수요), POS/입력(피크), OKF(매장규칙)를 한 입력 DTO로 모은다.
결측 시 graceful degrade — 크래시하지 않고 `missing`/`quality_score`로 강등 표시한다
(룰엔진 자체는 결측을 추정으로 메우지 않는다 — 생성 단계에서 사람 입력을 요청).
도메인·포트에만 의존(Clean Arch).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from src.domain.entities.shift import Availability, StaffingDemand, StaffPreference

# 입력 완성도 산정에 쓰는 필수 카테고리(결측 시 강등 사유).
_REQUIRED = ("availability", "demand", "store_rules")
_PRECISION = 6


@dataclass(frozen=True)
class SchedulingInput:
    """스케줄 생성 단계로 넘기는 통합 입력. 결측은 missing/quality_score로 표시."""

    availabilities: tuple[Availability, ...] = ()
    preferences: tuple[StaffPreference, ...] = ()
    demands: tuple[StaffingDemand, ...] = ()
    peak_from_pos: bool = False
    store_rules_loaded: bool = False
    quality_score: float = 0.0
    missing: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_degraded(self) -> bool:
        return bool(self.missing) or not self.peak_from_pos


def _quality_score(present_required: int, *, peak_from_pos: bool) -> float:
    """필수 카테고리 완성도 × POS 피크 신뢰계수(USER-INPUT 피크는 0.8배)."""
    completeness = present_required / len(_REQUIRED)
    pos_factor = 1.0 if peak_from_pos else 0.8
    return round(completeness * pos_factor, _PRECISION)


def collect_scheduling_input(
    *,
    availabilities: Sequence[Availability] = (),
    preferences: Sequence[StaffPreference] = (),
    demands: Sequence[StaffingDemand] = (),
    peak_from_pos: bool = False,
    store_rules_loaded: bool = False,
) -> SchedulingInput:
    """입력 소스를 모아 통합 DTO 생성. 필수 결측은 missing에 누적(degrade)."""
    missing: list[str] = []
    if not availabilities:
        missing.append("availability")
    if not demands:
        missing.append("demand")
    if not store_rules_loaded:
        missing.append("store_rules")
    if not peak_from_pos:
        missing.append("pos_peak")  # USER-INPUT 피크로 대체(강등 표시)

    present_required = sum(1 for cat in _REQUIRED if cat not in missing)
    return SchedulingInput(
        availabilities=tuple(availabilities),
        preferences=tuple(preferences),
        demands=tuple(demands),
        peak_from_pos=peak_from_pos,
        store_rules_loaded=store_rules_loaded,
        quality_score=_quality_score(present_required, peak_from_pos=peak_from_pos),
        missing=tuple(missing),
    )
