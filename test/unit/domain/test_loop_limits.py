"""P71 loop: 반복 상한을 작업 종류별로 한 곳에 두고, 진척 없는 후속 확인 고리를 판정한다.

사용자 결정 D2-4(2026-10-10): 예산은 작업마다 다르게 두되, 의미 없는 반복은 반드시 막는다.

- 작업 종류별 실행 상한(`RUN_LIMITS`)은 지금 코드 상수가 쓰던 값과 같아야 한다. 값을 모으는 것이
  동작을 바꾸면 안 된다.
- 후속 확인 고리 판정(`assess_followup_chain`)은 입력이 같은 후속 run 이 하루 안에 되풀이되거나
  하루에 후속 확인이 너무 많을 때만 막고, 하루 1번 같은 정상 주기는 막지 않는다.
- 테넌트 일일 run 정책 값이 0(미설정)이어도 시스템 천장이 있다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.loop_limits import (
    FOLLOWUP_LOOP_LIMITS,
    RUN_LIMITS,
    SYSTEM_TENANT_DAILY_RUN_CEILING,
    FollowupLoopLimits,
    FollowupRun,
    WorkKind,
    assess_followup_chain,
    effective_daily_run_cap,
    loop_guard_reason,
    run_limits,
)

NOW = datetime(2026, 10, 10, 12, 0, tzinfo=UTC)
SAME = ("read-a", "wait-b")


def _run(name: str, hours_ago: float, fingerprint=SAME, scheduled: bool = True) -> FollowupRun:
    return FollowupRun(
        run_id=name,
        started_at=NOW - timedelta(hours=hours_ago),
        fingerprint=tuple(fingerprint),
        scheduled=scheduled,
    )


def _assess(previous, current=None, *, checks: int = 0, limits=FOLLOWUP_LOOP_LIMITS):
    return assess_followup_chain(
        previous,
        current or _run("now", 0),
        scheduled_checks_in_window=checks,
        now=NOW,
        limits=limits,
    )


# ---------------------------------------------------------------------------
# 작업 종류별 실행 상한
# ---------------------------------------------------------------------------


def test_every_work_kind_declares_its_run_limits() -> None:
    assert set(RUN_LIMITS) == set(WorkKind)
    for kind in WorkKind:
        limits = run_limits(kind)
        assert limits.model_calls >= 1
        assert limits.subagent_model_calls >= 0
        assert limits.subagent_tasks >= 0


def test_the_registry_keeps_the_values_the_code_used_before() -> None:
    """모으기만 했고 값은 바꾸지 않았다. 값을 바꾸려면 이 표와 근거를 함께 고친다."""
    assert run_limits(WorkKind.ONLINE_AGENT).model_calls == 400
    assert run_limits(WorkKind.ONLINE_AGENT).subagent_model_calls == 20
    assert run_limits(WorkKind.MANAGER_CONVERSATION).model_calls == 400
    assert run_limits(WorkKind.MANAGER_OPERATIONAL).model_calls == 400
    assert run_limits(WorkKind.DOSSIER).model_calls == 40


def test_a_work_kind_that_may_use_subagents_caps_both_their_calls_and_their_tasks() -> None:
    for kind in (
        WorkKind.ONLINE_AGENT,
        WorkKind.MANAGER_CONVERSATION,
        WorkKind.MANAGER_OPERATIONAL,
    ):
        limits = run_limits(kind)
        assert limits.subagent_model_calls >= 1 and limits.subagent_tasks >= 1
        assert limits.subagent_model_calls <= limits.model_calls


def test_a_subagent_never_gets_more_model_calls_than_its_parent() -> None:
    for kind in WorkKind:
        assert run_limits(kind).subagent_model_calls <= run_limits(kind).model_calls


# ---------------------------------------------------------------------------
# 후속 확인 고리
# ---------------------------------------------------------------------------


def test_three_identical_followup_runs_within_a_day_are_a_loop() -> None:
    previous = [_run("p1", 9), _run("p2", 4)]
    assert _assess(previous) == "repeated_followup"


def test_the_order_of_the_history_does_not_matter() -> None:
    assert _assess([_run("p2", 4), _run("p1", 9)]) == "repeated_followup"


def test_one_identical_earlier_run_is_not_yet_a_loop() -> None:
    assert _assess([_run("p2", 4)]) is None


def test_a_different_input_in_either_earlier_run_breaks_the_streak() -> None:
    assert _assess([_run("p1", 9, ("read-x", "wait-b")), _run("p2", 4)]) is None
    assert _assess([_run("p1", 9), _run("p2", 4, ("read-a", "wait-x"))]) is None


def test_only_the_newest_earlier_runs_decide() -> None:
    older_different = _run("p0", 10, ("read-x", "wait-b"))
    assert _assess([older_different, _run("p1", 9), _run("p2", 4)]) == "repeated_followup"
    newer_different = _run("p3", 1, ("read-x", "wait-b"))
    assert _assess([_run("p1", 9), _run("p2", 4), newer_different]) is None


def test_a_daily_cadence_is_never_a_loop() -> None:
    assert _assess([_run("p1", 50), _run("p2", 26)]) is None


def test_the_streak_must_fit_inside_the_window() -> None:
    assert _assess([_run("p1", 24.5), _run("p2", 4)]) is None
    assert _assess([_run("p1", 23.5), _run("p2", 4)]) == "repeated_followup"


def test_an_earlier_run_that_did_not_reschedule_does_not_continue_the_chain() -> None:
    assert _assess([_run("p1", 9, scheduled=False), _run("p2", 4)]) is None


def test_a_current_run_without_recorded_choices_is_not_judged_by_equality() -> None:
    assert _assess([_run("p1", 9), _run("p2", 4)], _run("now", 0, fingerprint=())) is None


def test_the_current_run_is_never_compared_with_itself() -> None:
    current = _run("same", 0)
    assert _assess([_run("same", 0), _run("p2", 4)], current) is None


def test_more_than_the_daily_check_budget_is_a_rate_loop() -> None:
    limit = FOLLOWUP_LOOP_LIMITS.max_checks_per_window
    assert _assess([], checks=limit - 1) is None
    assert _assess([], checks=limit) == "followup_rate"


def test_the_identical_streak_is_reported_before_the_rate() -> None:
    previous = [_run("p1", 9), _run("p2", 4)]
    assert _assess(previous, checks=999) == "repeated_followup"


def test_the_default_limits_are_the_documented_ones() -> None:
    assert FOLLOWUP_LOOP_LIMITS.identical_runs == 3
    assert FOLLOWUP_LOOP_LIMITS.window == timedelta(hours=24)
    assert FOLLOWUP_LOOP_LIMITS.max_checks_per_window == 48


@pytest.mark.parametrize(
    "kwargs",
    [
        {"identical_runs": 1},
        {"identical_runs": True},
        {"window": timedelta(0)},
        {"max_checks_per_window": 0},
    ],
)
def test_invalid_limits_refuse_to_exist(kwargs) -> None:
    with pytest.raises(InvalidValue):
        FollowupLoopLimits(**kwargs)


# ---------------------------------------------------------------------------
# 테넌트 일일 run 천장
# ---------------------------------------------------------------------------


def test_an_unset_policy_cap_falls_back_to_the_system_ceiling() -> None:
    assert effective_daily_run_cap(0) == SYSTEM_TENANT_DAILY_RUN_CEILING
    assert SYSTEM_TENANT_DAILY_RUN_CEILING > 0


def test_an_explicit_policy_cap_is_kept_even_above_the_ceiling() -> None:
    assert effective_daily_run_cap(50) == 50
    assert effective_daily_run_cap(SYSTEM_TENANT_DAILY_RUN_CEILING + 1) == (
        SYSTEM_TENANT_DAILY_RUN_CEILING + 1
    )


def test_a_negative_policy_cap_is_refused() -> None:
    with pytest.raises(InvalidValue):
        effective_daily_run_cap(-1)


# ---------------------------------------------------------------------------
# 인계 영수증에서 이유를 읽는다
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("call_id", "reason"),
    [
        ("repeated-action:" + "a" * 64, "repeated_action"),
        ("repeated-followup:" + "a" * 64, "repeated_followup"),
        ("followup-rate:" + "a" * 64, "followup_rate"),
        ("framework-limit:model_calls", "model_calls"),
        ("framework-limit:subagent_calls", "subagent_calls"),
        ("framework-limit:no_progress_turns", "no_progress_turns"),
    ],
)
def test_a_loop_guard_handover_names_its_reason(call_id: str, reason: str) -> None:
    assert loop_guard_reason(call_id) == reason


@pytest.mark.parametrize("call_id", ["model-chosen-handover", "framework-limit:unknown", ""])
def test_an_ordinary_handover_has_no_loop_guard_reason(call_id: str) -> None:
    assert loop_guard_reason(call_id) is None
