"""무진전/오실레이션 감지 — 순수 도메인 (PLAN_33 P2 · Loop Engineering 정지 3중).

budget.py는 turn/step/token/cost/wall-clock(예산축)만 강제한다. 이 모듈은 정지 3중의 빠진 축인
**무진전(no-progress)·오실레이션(oscillation)**을 보완한다. 종료는 프롬프트가 아니라 이 판정으로
외부 강제한다(SPEC §5.1). 상태머신 CAS 전이 배선은 PLAN_27이 소유 — 여기는 순수 판정만 한다.

fingerprint는 run state/decision의 해시여야 한다(raw model text 아님). LangSmith 시간여행 replay가
캐시가 아니라 재실행이라 raw text는 매번 달라질 수 있으므로, state/decision 카테고리로 비교한다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.interfaces.ports import TerminationReason

DEFAULT_MAX_REPEATS = 3
DEFAULT_OSCILLATION_WINDOW = 4


@dataclass(frozen=True)
class ProgressSignal:
    """한 스텝의 진전 신호 — state/decision fingerprint + 스텝 인덱스 (불변)."""

    state_fingerprint: str  # run state/decision 해시 (raw model text 아님)
    step_index: int


def detect_no_progress(
    history: tuple[ProgressSignal, ...],
    *,
    max_repeats: int = DEFAULT_MAX_REPEATS,
    oscillation_window: int = DEFAULT_OSCILLATION_WINDOW,
) -> TerminationReason | None:
    """무진전/오실레이션이면 종료 사유, 아니면 None.

    - NO_PROGRESS: 최근 `max_repeats`개 fingerprint가 모두 동일(진전 0).
    - STALLED: 최근 `oscillation_window` 안에서 2개 fingerprint가 교대(A-B-A-B 순환).
    NO_PROGRESS를 먼저 판정한다(전부 동일은 순환이 아니라 무진전).
    """
    fingerprints = [s.state_fingerprint for s in history]
    n = len(fingerprints)

    if n >= max_repeats:
        recent = fingerprints[-max_repeats:]
        if len(set(recent)) == 1:
            return TerminationReason.NO_PROGRESS

    if n >= oscillation_window:
        window = fingerprints[-oscillation_window:]
        if len(set(window)) == 2:
            adjacent_differ = all(window[i] != window[i + 1] for i in range(len(window) - 1))
            two_step_repeat = all(window[i] == window[i + 2] for i in range(len(window) - 2))
            if adjacent_differ and two_step_repeat:
                return TerminationReason.STALLED

    return None
