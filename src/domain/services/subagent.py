"""Subagent 메모리 유출 경로 — 순수 도메인 (PLAN_01 Phase 4 · PLAN_27 Task 7 · PLAN_31 T0-4).

VFS scratch는 직접 쓰되, OKF/State 영속은 propose→approval로만(또는
`memory_write_policy='never'`면 거부)한다. 프롬프트가 아니라 코드 강제.

leaf 권한 상한(`authorize_subagent_tool`)과 부모 예산 차감(`debit_parent_ledger`·`BudgetLedger`)은
어디서도 호출하지 않아 2026-10-07 PLAN_70 에서 지웠다. 실제 하위 작업(MON-03 dossier)은 부모
run 의 identity·정책·예산에 `RunContextResolver` 와 `FrozenPinDossierGraphs` 로 묶이고,
그 불변식은 `test/security/test_run_context_authority.py` 가 지킨다.
"""

from __future__ import annotations

from typing import Literal

from src.domain.interfaces.ports import SubagentRuntimeManifest

MemoryDestination = Literal["vfs", "okf", "state"]
MemoryEgress = Literal["direct", "propose", "deny"]


def plan_memory_egress(
    manifest: SubagentRuntimeManifest, destination: MemoryDestination
) -> MemoryEgress:
    """subagent 메모리 유출 경로 결정. VFS는 직접, OKF/State는 propose만(또는 never면 deny).

    런타임 VFS/메모리는 OKF/State로 직접 영속될 수 없다 — propose→approval 경로만(PLAN_31 T0-4).
    """
    if destination == "vfs":
        return "direct"
    if manifest.memory_write_policy == "never":
        return "deny"
    return "propose"
