"""Budget/timeout 종료 규칙 — 도메인 경계에서 직접 검증.

PLAN: PLAN_01 P3/P4 · PLAN_26 runtime control knobs · PLAN_44 Phase 1.2 (A5)

종전에 이 규칙은 `test/unit/kernel/test_run_budgets.py`가 `run_agent_loop`를 **구동해서만**
검증했다. 그런데 판정 로직 자체는 `src/domain/services/budget.py`(외부 의존 0)에 있고
루프는 호출자일 뿐이다. 에이전트 층이 교체돼도 이 규칙은 그대로 남아야 하므로
순수 도메인 함수에 직접 결속한다.

여기서 지키는 계약:
- `TIMED_OUT`(벽시계)과 `BUDGET_EXHAUSTED`(예산)은 **구분된다** — 운영 대응이 다르다.
- 한도 0/None은 "미설정=무제한"이지 "즉시 종료"가 아니다.
- 경계는 `>=` — 한도에 **도달**하면 종료한다.
- per-tool timeout은 degradable이면 계속, 아니면 fail-closed.
"""

from __future__ import annotations

import pytest
from src.domain.interfaces.ports import (
    RuntimeControlKnobs,
    TerminationReason,
    TimeoutPolicy,
    TokenBudget,
)
from src.domain.services.budget import (
    BudgetUsage,
    classify_tool_timeout,
    evaluate_budget,
    model_usage_to_budget_usage,
)

_EXHAUSTED = TerminationReason.BUDGET_EXHAUSTED


def test_unset_limits_never_terminate() -> None:
    """0/None은 무제한이다 — 미설정이 즉시 종료로 오작동하면 루프가 아예 못 돈다."""
    heavy = BudgetUsage(
        turns=10_000,
        steps=10_000,
        input_tokens=10_000,
        output_tokens=10_000,
        cost_krw=10_000,
        elapsed_ms=10_000,
    )
    assert evaluate_budget(RuntimeControlKnobs(), heavy) is None
    assert (
        evaluate_budget(
            RuntimeControlKnobs(
                token_budget=TokenBudget(max_input_tokens=0, max_output_tokens=0, max_cost_krw=0),
                timeout_policy=TimeoutPolicy(wall_clock_timeout_ms=0),
            ),
            heavy,
        )
        is None
    )


@pytest.mark.parametrize(
    ("knobs", "usage"),
    [
        (RuntimeControlKnobs(max_turns=3), BudgetUsage(turns=3)),
        (RuntimeControlKnobs(step_budget=2), BudgetUsage(steps=2)),
        (
            RuntimeControlKnobs(
                token_budget=TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=0)
            ),
            BudgetUsage(input_tokens=100),
        ),
        (
            RuntimeControlKnobs(
                token_budget=TokenBudget(max_input_tokens=0, max_output_tokens=50, max_cost_krw=0)
            ),
            BudgetUsage(output_tokens=50),
        ),
        (
            RuntimeControlKnobs(
                token_budget=TokenBudget(max_input_tokens=0, max_output_tokens=0, max_cost_krw=900)
            ),
            BudgetUsage(cost_krw=900),
        ),
    ],
    ids=["turns", "steps", "input_tokens", "output_tokens", "cost_krw"],
)
def test_each_budget_axis_terminates_independently_at_the_limit(
    knobs: RuntimeControlKnobs, usage: BudgetUsage
) -> None:
    """5축이 각각 독립적으로 종료를 유발하고, 경계는 초과가 아니라 도달(`>=`)이다."""
    assert evaluate_budget(knobs, usage) is _EXHAUSTED


@pytest.mark.parametrize(
    ("knobs", "usage"),
    [
        (RuntimeControlKnobs(max_turns=3), BudgetUsage(turns=2)),
        (RuntimeControlKnobs(step_budget=2), BudgetUsage(steps=1)),
        (
            RuntimeControlKnobs(
                token_budget=TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=0)
            ),
            BudgetUsage(input_tokens=99),
        ),
        (
            RuntimeControlKnobs(
                token_budget=TokenBudget(max_input_tokens=0, max_output_tokens=0, max_cost_krw=900)
            ),
            BudgetUsage(cost_krw=899),
        ),
    ],
    ids=["turns", "steps", "input_tokens", "cost_krw"],
)
def test_usage_below_the_limit_does_not_terminate(
    knobs: RuntimeControlKnobs, usage: BudgetUsage
) -> None:
    assert evaluate_budget(knobs, usage) is None


def test_wall_clock_is_timed_out_and_outranks_budget_exhaustion() -> None:
    """벽시계 초과는 TIMED_OUT이며, 예산까지 동시에 소진돼도 TIMED_OUT이 이긴다.

    두 사유는 운영 대응이 다르다(타임아웃=지연/hang 조사, 예산소진=한도 재조정).
    합쳐 버리면 원인 분류가 무너진다.
    """
    only_clock = RuntimeControlKnobs(timeout_policy=TimeoutPolicy(wall_clock_timeout_ms=100))
    assert evaluate_budget(only_clock, BudgetUsage(elapsed_ms=100)) is TerminationReason.TIMED_OUT
    assert evaluate_budget(only_clock, BudgetUsage(elapsed_ms=99)) is None

    both = RuntimeControlKnobs(
        max_turns=1,
        step_budget=1,
        token_budget=TokenBudget(max_input_tokens=1, max_output_tokens=1, max_cost_krw=1),
        timeout_policy=TimeoutPolicy(wall_clock_timeout_ms=100),
    )
    saturated = BudgetUsage(
        turns=9, steps=9, input_tokens=9, output_tokens=9, cost_krw=9, elapsed_ms=100
    )
    assert evaluate_budget(both, saturated) is TerminationReason.TIMED_OUT


def test_per_tool_timeout_degrades_or_fails_closed() -> None:
    """per-tool timeout: degradable이면 계속, 아니면 fail-closed(부분 결과로 진행 금지)."""
    tp = TimeoutPolicy(per_tool_timeout_ms=50)

    assert classify_tool_timeout(tp, elapsed_ms=80, degradable=True) == ("degrade", None)
    assert classify_tool_timeout(tp, elapsed_ms=80, degradable=False) == (
        "fail",
        TerminationReason.TIMED_OUT,
    )
    assert classify_tool_timeout(tp, elapsed_ms=50, degradable=False)[0] == "fail"
    assert classify_tool_timeout(tp, elapsed_ms=49, degradable=False) == ("ok", None)
    assert classify_tool_timeout(None, elapsed_ms=10_000, degradable=False) == ("ok", None)
    assert classify_tool_timeout(
        TimeoutPolicy(per_tool_timeout_ms=0), elapsed_ms=10_000, degradable=False
    ) == ("ok", None)


def test_model_usage_maps_onto_the_cost_and_clock_axes() -> None:
    """측정 usage → budget 축 매핑. 이 매핑이 어긋나면 비용/지연 예산이 조용히 무력화된다."""
    mapped = model_usage_to_budget_usage(
        {
            "input_tokens": 11,
            "output_tokens": 22,
            "estimated_cost_krw": 33,
            "latency_ms": 44,
        }
    )
    assert mapped == BudgetUsage(input_tokens=11, output_tokens=22, cost_krw=33, elapsed_ms=44)

    # 필드 누락·None은 0으로 떨어지되 turn/step 축을 오염시키지 않는다.
    empty = model_usage_to_budget_usage({"input_tokens": None})
    assert empty == BudgetUsage()

    # 매핑된 usage가 그대로 예산 판정에 쓰인다.
    knobs = RuntimeControlKnobs(
        token_budget=TokenBudget(max_input_tokens=0, max_output_tokens=0, max_cost_krw=33)
    )
    assert evaluate_budget(knobs, mapped) is _EXHAUSTED
