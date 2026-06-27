"""Runtime budget and termination controls.

PLAN: PLAN_01 P3/P4 · PLAN_26 runtime control knobs
GREEN: 도메인 budget 규칙(`evaluate_budget`/`classify_tool_timeout`) + application
`run_agent_loop`이 max_turns/step_budget/token/wall-clock/per-tool timeout을 강제하고
`TerminationReason`을 기록한다(프롬프트가 아니라 코드).
"""

from src.application.kernel import PlannedStep, run_agent_loop
from src.domain.interfaces.ports import (
    RuntimeControlKnobs,
    TerminationReason,
    TimeoutPolicy,
    TokenBudget,
)
from src.domain.services.budget import BudgetUsage, classify_tool_timeout


def test_max_turns_and_step_budget_stop_agent_loop():
    # max_turns=3: agent가 매 턴 또 model_turn을 원해도 3턴에서 종료(budget_exhausted).
    knobs = RuntimeControlKnobs(max_turns=3)
    result = run_agent_loop(knobs, agent=lambda turn: PlannedStep(kind="model_turn"))
    assert result.termination_reason is TerminationReason.BUDGET_EXHAUSTED
    assert result.usage.turns == 3

    # step_budget는 max_turns와 독립축 — step 2에서 종료.
    knobs2 = RuntimeControlKnobs(step_budget=2)
    r2 = run_agent_loop(knobs2, agent=lambda turn: PlannedStep(kind="model_turn"))
    assert r2.termination_reason is TerminationReason.BUDGET_EXHAUSTED
    assert r2.usage.steps == 2


def test_repeated_step_fingerprint_stops_as_no_progress():
    result = run_agent_loop(
        RuntimeControlKnobs(max_no_progress_turns=3),
        agent=lambda turn: PlannedStep(kind="model_turn", progress_fingerprint="same"),
    )
    assert result.termination_reason is TerminationReason.NO_PROGRESS
    assert result.turns == 3


def test_alternating_step_fingerprint_stops_as_stalled():
    result = run_agent_loop(
        RuntimeControlKnobs(max_repeated_tool_calls=4),
        agent=lambda turn: PlannedStep(
            kind="model_turn",
            progress_fingerprint="A" if turn % 2 == 0 else "B",
        ),
    )
    assert result.termination_reason is TerminationReason.STALLED
    assert result.turns == 4


def test_default_progress_detection_is_disabled_without_knobs():
    def agent(turn: int) -> PlannedStep:
        if turn == 4:
            return PlannedStep(kind="finish")
        return PlannedStep(kind="model_turn", progress_fingerprint="same")

    result = run_agent_loop(RuntimeControlKnobs(), agent=agent)
    assert result.termination_reason is TerminationReason.COMPLETED
    assert result.turns == 4


def test_progress_fingerprint_allows_eventual_completion():
    def agent(turn: int) -> PlannedStep:
        if turn == 4:
            return PlannedStep(kind="finish")
        return PlannedStep(kind="model_turn", progress_fingerprint=f"step:{turn}")

    result = run_agent_loop(RuntimeControlKnobs(), agent=agent)
    assert result.termination_reason is TerminationReason.COMPLETED
    assert result.turns == 4


def test_token_budget_and_wall_clock_timeout_record_termination_reason():
    # 토큰 예산 소진 → BUDGET_EXHAUSTED, 소비량 기록.
    knobs = RuntimeControlKnobs(
        token_budget=TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=0)
    )
    r = run_agent_loop(
        knobs, agent=lambda turn: PlannedStep(kind="model_turn", cost=BudgetUsage(input_tokens=40))
    )
    assert r.termination_reason is TerminationReason.BUDGET_EXHAUSTED
    assert r.usage.input_tokens >= 100

    # wall-clock 초과 → TIMED_OUT(budget_exhausted와 구분), 경과 기록.
    knobs2 = RuntimeControlKnobs(timeout_policy=TimeoutPolicy(wall_clock_timeout_ms=100))
    r2 = run_agent_loop(
        knobs2, agent=lambda turn: PlannedStep(kind="model_turn", cost=BudgetUsage(elapsed_ms=40))
    )
    assert r2.termination_reason is TerminationReason.TIMED_OUT
    assert r2.usage.elapsed_ms >= 100


def test_per_tool_timeout_degrades_or_fails_closed():
    tp = TimeoutPolicy(per_tool_timeout_ms=50)
    # degradable tool: timeout 초과 시 DEGRADE(루프 계속, 종료 아님).
    outcome, reason = classify_tool_timeout(tp, elapsed_ms=80, degradable=True)
    assert outcome == "degrade"
    assert reason is None
    # non-degradable tool: fail-closed → TIMED_OUT 기록(부분/미상 결과로 진행 금지).
    outcome2, reason2 = classify_tool_timeout(tp, elapsed_ms=80, degradable=False)
    assert outcome2 == "fail"
    assert reason2 is TerminationReason.TIMED_OUT
    # timeout 미초과 → ok.
    assert classify_tool_timeout(tp, elapsed_ms=10, degradable=False)[0] == "ok"
    # per_tool_timeout 미설정(0) → 항상 ok(정책 없음).
    assert classify_tool_timeout(None, elapsed_ms=10_000, degradable=False)[0] == "ok"
