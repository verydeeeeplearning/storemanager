"""Subagent 격리 계약 강제 — VFS→OKF 경계(메모리 유출 경로).

PLAN: PLAN_01 Phase 4 · PLAN_27 Task 7 · PLAN_31 T0-4 · PLAN_70 Phase 2 C7b
GREEN: 도메인 순수 함수(`src/domain/services/subagent.py`)의 `plan_memory_egress` 가
SubagentRuntimeManifest 의 `memory_write_policy` 불변식을 강제한다(프롬프트가 아니라 코드).

leaf 권한 상한(`authorize_subagent_tool`)과 부모 예산 차감(`debit_parent_ledger`·`BudgetLedger`)은
호출처가 없어 2026-10-07 PLAN_70 에서 지웠다. 하위 에이전트가 부모 identity·정책·예산에 묶이는
실경로 시험은 `test/security/test_run_context_authority.py` 다.
"""

from src.domain.interfaces.ports import SubagentRuntimeManifest
from src.domain.services.subagent import plan_memory_egress


def _manifest(*, allowed_tools, max_tier="R1", memory_policy="propose_only"):
    return SubagentRuntimeManifest(
        subagent_id="sa-1",
        parent_run_id="run-1",
        parent_step_id="step-1",
        identity=None,  # type: ignore[arg-type]  # 이 시험은 identity 를 읽지 않는다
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
