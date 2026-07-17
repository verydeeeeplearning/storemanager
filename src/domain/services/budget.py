"""Run budget/termination 규칙 — 순수 도메인 (PLAN_01 P4 · PLAN_26 runtime control knobs).

agent loop의 종료는 프롬프트가 아니라 이 규칙으로 강제한다(SPEC §5.1). 누적 사용량을
`RuntimeControlKnobs`와 비교해 `TerminationReason`을 산출한다. wall-clock 초과는 TIMED_OUT,
turn/step/token/cost 소진은 BUDGET_EXHAUSTED로 구분한다. per-tool timeout은 degradable이면
DEGRADE(루프 지속), 아니면 fail-closed(TIMED_OUT)로 분류한다(부분/미상 결과로 진행 금지).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from src.domain.interfaces.ports import (
    ModelUsage,
    RuntimeControlKnobs,
    TerminationReason,
    TimeoutPolicy,
)

ToolTimeoutOutcome = Literal["ok", "degrade", "fail"]


@dataclass(frozen=True)
class BudgetUsage:
    """run 누적 사용량 — 불변. 턴/스텝/토큰/비용/경과시간."""

    turns: int = 0
    steps: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_krw: int = 0
    elapsed_ms: int = 0

    def plus(self, other: BudgetUsage) -> BudgetUsage:
        return BudgetUsage(
            turns=self.turns + other.turns,
            steps=self.steps + other.steps,
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cost_krw=self.cost_krw + other.cost_krw,
            elapsed_ms=self.elapsed_ms + other.elapsed_ms,
        )


def evaluate_budget(knobs: RuntimeControlKnobs, usage: BudgetUsage) -> TerminationReason | None:
    """예산 초과 시 종료 사유, 아니면 None. 0/None은 '해당 한도 미설정(무제한)'."""
    tp = knobs.timeout_policy
    if tp and tp.wall_clock_timeout_ms and usage.elapsed_ms >= tp.wall_clock_timeout_ms:
        return TerminationReason.TIMED_OUT
    if knobs.max_turns and usage.turns >= knobs.max_turns:
        return TerminationReason.BUDGET_EXHAUSTED
    if knobs.step_budget and usage.steps >= knobs.step_budget:
        return TerminationReason.BUDGET_EXHAUSTED
    tb = knobs.token_budget
    if tb is not None:
        if tb.max_input_tokens and usage.input_tokens >= tb.max_input_tokens:
            return TerminationReason.BUDGET_EXHAUSTED
        if tb.max_output_tokens and usage.output_tokens >= tb.max_output_tokens:
            return TerminationReason.BUDGET_EXHAUSTED
        if tb.max_cost_krw and usage.cost_krw >= tb.max_cost_krw:
            return TerminationReason.BUDGET_EXHAUSTED
    return None


def model_usage_to_budget_usage(usage: ModelUsage) -> BudgetUsage:
    """Map measured model usage into the shared budget evaluator shape."""
    return BudgetUsage(
        input_tokens=int(usage.get("input_tokens", 0) or 0),
        output_tokens=int(usage.get("output_tokens", 0) or 0),
        cost_krw=int(usage.get("estimated_cost_krw", 0) or 0),
        elapsed_ms=int(usage.get("latency_ms", 0) or 0),
    )


def classify_tool_timeout(
    timeout_policy: TimeoutPolicy | None, elapsed_ms: int, *, degradable: bool
) -> tuple[ToolTimeoutOutcome, TerminationReason | None]:
    """per-tool timeout 분류. 초과 시 degradable=DEGRADE(계속), 아니면 fail-closed(TIMED_OUT)."""
    if not timeout_policy or not timeout_policy.per_tool_timeout_ms:
        return ("ok", None)
    if elapsed_ms >= timeout_policy.per_tool_timeout_ms:
        if degradable:
            return ("degrade", None)
        return ("fail", TerminationReason.TIMED_OUT)
    return ("ok", None)
