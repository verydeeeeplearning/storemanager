"""Subagent 격리 계약 강제 — leaf 권한 캡 · 부모 budget debit · VFS→OKF 경계.

PLAN: PLAN_01 Phase 4 · PLAN_27 Task 7 · PLAN_31 T0-4
GREEN: 도메인 순수 함수(`src/domain/services/subagent.py`)가 SubagentRuntimeManifest/
BudgetLedger 불변식을 강제한다(프롬프트가 아니라 코드).
"""

from datetime import datetime

import pytest
from src.domain.errors import BudgetExhausted, SubagentPolicyError
from src.domain.interfaces.ports import BudgetLedger, SubagentRuntimeManifest
from src.domain.services.budget import BudgetUsage
from src.domain.services.subagent import (
    authorize_subagent_tool,
    debit_parent_ledger,
    plan_memory_egress,
)


def _manifest(*, allowed_tools, max_tier="R1", memory_policy="propose_only"):
    return SubagentRuntimeManifest(
        subagent_id="sa-1",
        parent_run_id="run-1",
        parent_step_id="step-1",
        identity=None,  # type: ignore[arg-type]  # identity propagation은 context.py 소관
        allowed_tools=list(allowed_tools),
        max_action_risk_tier=max_tier,
        vfs_root="/vfs/sa-1",
        memory_write_policy=memory_policy,
        compaction_redaction_profile="default",
        budget_slice_ref="ledger-1",
        description="manual draft helper",
        input_schema_ref="schema:in",
        output_schema_ref="schema:out",
    )


def test_leaf_subagent_cannot_receive_write_tools():
    # leaf 기본 cap R1 — read tool(R1)은 허용.
    m = _manifest(allowed_tools=["okf_search", "propose_manual"])
    authorize_subagent_tool(
        m, tool_name="okf_search", tool_category="read", tool_tier="R1"
    )  # 통과(예외 없음)

    # write tool(propose, R2)은 명시 승인 없이는 거부.
    with pytest.raises(SubagentPolicyError):
        authorize_subagent_tool(
            m, tool_name="propose_manual", tool_category="propose", tool_tier="R2"
        )
    # 부모가 명시 승인하면 허용(cap도 R2로 상향된 manifest).
    m2 = _manifest(allowed_tools=["propose_manual"], max_tier="R2")
    authorize_subagent_tool(
        m2,
        tool_name="propose_manual",
        tool_category="propose",
        tool_tier="R2",
        parent_approved=True,
    )

    # allowlist 밖 tool은 무조건 거부(우회 차단).
    with pytest.raises(SubagentPolicyError):
        authorize_subagent_tool(
            m, tool_name="commit_secret", tool_category="commit", tool_tier="R3"
        )


def test_subagent_budget_debits_parent_ledger():
    ledger = BudgetLedger(
        run_id="run-1",
        max_turns=5,
        step_budget=10,
        token_budget=1000,
        wall_clock_deadline=datetime(2026, 1, 1),
        per_tool_timeout_ms=3000,
    )
    # 원자 API(PLAN_38 domain-3): 새 ledger 반환, 원본 불변(in-place 아님).
    l2 = debit_parent_ledger(
        ledger, BudgetUsage(turns=1, steps=3, input_tokens=300, output_tokens=100)
    )
    assert (l2.step_budget, l2.token_budget, l2.max_turns) == (7, 600, 4)
    assert ledger.step_budget == 10  # 원본 불변

    # 부모 잔여를 초과하는 child 사용량은 BudgetExhausted(자식이 부모 한도를 넘을 수 없음).
    with pytest.raises(BudgetExhausted):
        debit_parent_ledger(l2, BudgetUsage(steps=999))


def test_vfs_cannot_become_okf_without_proposal_approval():
    m = _manifest(allowed_tools=["okf_search"])
    # VFS scratch는 직접 쓰기 허용.
    assert plan_memory_egress(m, "vfs") == "direct"
    # OKF/State 영속은 절대 직접 불가 — propose→approval 경로만.
    assert plan_memory_egress(m, "okf") == "propose"
    assert plan_memory_egress(m, "state") == "propose"
    # memory_write_policy='never' subagent는 OKF/State 영속 자체를 거부.
    m_never = _manifest(allowed_tools=["okf_search"], memory_policy="never")
    assert plan_memory_egress(m_never, "okf") == "deny"
