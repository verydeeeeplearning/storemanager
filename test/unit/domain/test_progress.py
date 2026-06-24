"""PLAN_33 P2 — 무진전/오실레이션 감지 순수 도메인 테스트 (non-awaiting, GREEN).

budget.py 테스트와 동급의 순수 결정 함수. 외부 강제 정지(SPEC §5.1)의 빠진 축.
"""
from src.domain.interfaces.ports import TerminationReason
from src.domain.services.progress import ProgressSignal, detect_no_progress


def _history(*fingerprints: str) -> tuple[ProgressSignal, ...]:
    return tuple(
        ProgressSignal(state_fingerprint=fp, step_index=i)
        for i, fp in enumerate(fingerprints)
    )


def test_identical_fingerprint_repeat_is_no_progress():
    # 동일 state/decision 3회 연속 → 무진전
    assert detect_no_progress(_history("A", "A", "A")) is TerminationReason.NO_PROGRESS


def test_oscillation_pattern_is_stalled():
    # A-B-A-B 교대 순환 → 오실레이션
    assert detect_no_progress(_history("A", "B", "A", "B")) is TerminationReason.STALLED


def test_progressing_history_returns_none():
    # 매 스텝 새 state → 진전 있음
    assert detect_no_progress(_history("A", "B", "C", "D")) is None


def test_short_history_returns_none():
    # max_repeats/window 미만이면 판정 보류
    assert detect_no_progress(_history("A", "A")) is None


def test_no_progress_checked_before_oscillation():
    # 전부 동일(A-A-A-A)은 순환이 아니라 무진전으로 분류
    assert detect_no_progress(_history("A", "A", "A", "A")) is TerminationReason.NO_PROGRESS


def test_recent_repeat_after_earlier_progress_is_no_progress():
    # 초반엔 진전했어도 최근 max_repeats가 정체면 무진전
    assert detect_no_progress(_history("A", "B", "C", "C", "C")) is TerminationReason.NO_PROGRESS


def test_partial_oscillation_below_window_is_none():
    # A-B-A (window=4 미만의 순환 일부)는 아직 정지 아님
    assert detect_no_progress(_history("A", "B", "A")) is None
