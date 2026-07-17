"""BudgetLedger는 frozen이고 debit는 새 ledger를 반환한다 (PLAN_38 domain-3).

감사 domain-3: 가변 원장 + in-place read-modify-write는 동시 subagent lost-update로 부모 budget
우회 가능. frozen + 순수 debit(새 ledger 반환)으로 in-process lost-update 제거.
"""

import dataclasses
from datetime import datetime

import pytest
from src.domain.errors import BudgetExhausted
from src.domain.interfaces.ports import BudgetLedger
from src.domain.services.budget import BudgetUsage
from src.domain.services.subagent import debit_parent_ledger


def _ledger(**kw: object) -> BudgetLedger:
    base: dict[str, object] = dict(
        run_id="r",
        max_turns=5,
        step_budget=10,
        token_budget=1000,
        wall_clock_deadline=datetime(2026, 1, 1),
        per_tool_timeout_ms=3000,
    )
    base.update(kw)
    return BudgetLedger(**base)  # type: ignore[arg-type]


def test_ledger_is_frozen():
    ledger = _ledger()
    with pytest.raises(dataclasses.FrozenInstanceError):
        ledger.step_budget = 1  # type: ignore[misc]


def test_debit_returns_new_ledger_original_unchanged():
    ledger = _ledger(step_budget=10, token_budget=1000, max_turns=5)
    new = debit_parent_ledger(
        ledger, BudgetUsage(turns=1, steps=3, input_tokens=300, output_tokens=100)
    )
    assert (new.step_budget, new.token_budget, new.max_turns) == (7, 600, 4)
    # 원본 불변 — in-place 아님(lost-update 차단의 핵심)
    assert (ledger.step_budget, ledger.token_budget, ledger.max_turns) == (10, 1000, 5)


def test_sequential_debits_compose():
    l0 = _ledger(step_budget=10)
    l1 = debit_parent_ledger(l0, BudgetUsage(steps=3))
    l2 = debit_parent_ledger(l1, BudgetUsage(steps=3))
    assert l2.step_budget == 4


def test_debit_over_budget_raises():
    ledger = _ledger(step_budget=2)
    with pytest.raises(BudgetExhausted):
        debit_parent_ledger(ledger, BudgetUsage(steps=999))
