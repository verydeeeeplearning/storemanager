"""Subagent 격리 계약 강제 — 순수 도메인 (PLAN_01 Phase 4 · PLAN_27 Task 7 · PLAN_31 T0-4).

leaf subagent는 기본 max R1을 넘을 수 없고(명시 parent 승인 시에만 상향), write tool
(propose/commit)은 명시 승인 + allowlist 등재가 필요하다. child의 model/tool 사용량은 부모
BudgetLedger를 debit하며 부모 한도를 넘을 수 없다. VFS scratch는 직접 쓰되, OKF/State 영속은
propose→approval로만(또는 memory_write_policy='never'면 거부). 모두 프롬프트가 아니라 코드 강제.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Literal

from src.domain.errors import BudgetExhausted, SubagentPolicyError
from src.domain.interfaces.ports import (
    ActionRiskTier,
    BudgetLedger,
    SubagentRuntimeManifest,
)
from src.domain.services.budget import BudgetUsage

# propose/commit = write 계열 — leaf에는 명시 승인 없이 노출 금지.
_WRITE_CATEGORIES = frozenset({"propose", "commit"})
# leaf subagent 기본 권한 상한(SPEC §3 subagent isolation).
_LEAF_MAX_TIER = ActionRiskTier.R1

MemoryDestination = Literal["vfs", "okf", "state"]
MemoryEgress = Literal["direct", "propose", "deny"]


def _rank(tier: ActionRiskTier | str) -> int:
    """'R0'..'R4' → 0..4."""
    value = tier.value if isinstance(tier, ActionRiskTier) else str(tier)
    return int(value[1:])


def authorize_subagent_tool(
    manifest: SubagentRuntimeManifest,
    *,
    tool_name: str,
    tool_category: str,
    tool_tier: ActionRiskTier | str,
    parent_approved: bool = False,
) -> None:
    """subagent에 tool을 노출해도 되는지 강제. 위반 시 SubagentPolicyError.

    규칙: ① allowlist 등재 필수 ② cap이 R1을 넘으면 명시 parent 승인 필요 ③ tool tier ≤ cap
    ④ write 계열(propose/commit)은 명시 parent 승인 필요.
    """
    if tool_name not in manifest.allowed_tools:
        raise SubagentPolicyError(f"tool {tool_name!r}는 subagent allowlist 밖 (우회 차단)")
    cap = manifest.max_action_risk_tier
    if _rank(cap) > _rank(_LEAF_MAX_TIER) and not parent_approved:
        raise SubagentPolicyError(
            f"leaf subagent cap {cap}는 R1 초과 — 명시 parent 승인 필요"
        )
    if _rank(tool_tier) > _rank(cap):
        raise SubagentPolicyError(f"tool tier {tool_tier} > subagent cap {cap}")
    if tool_category in _WRITE_CATEGORIES and not parent_approved:
        raise SubagentPolicyError(
            f"write tool {tool_name!r}({tool_category})은 명시 parent 승인 필요"
        )


def debit_parent_ledger(ledger: BudgetLedger, usage: BudgetUsage) -> BudgetLedger:
    """child subagent 사용량을 차감한 **새 BudgetLedger를 반환**. 초과 시 BudgetExhausted.

    순수 함수(in-place 변형 없음, PLAN_38 domain-3) — 호출자는 반환 ledger를 다시 스레드한다.
    부모 한도를 넘는 자식은 거부(child가 parent budget을 우회 확장할 수 없다). 동시 subagent
    간 진짜 원자성은 영속 CAS 계층(RunStateStore 패턴)이 담당하며 도메인은 lost-update를 막는
    불변 값객체만 제공한다(seam).
    """
    new_turns = ledger.max_turns - usage.turns
    new_steps = ledger.step_budget - usage.steps
    new_tokens = ledger.token_budget - (usage.input_tokens + usage.output_tokens)
    if new_turns < 0 or new_steps < 0 or new_tokens < 0:
        raise BudgetExhausted(
            f"child 사용량이 부모 잔여 budget 초과 (turns={new_turns}, "
            f"steps={new_steps}, tokens={new_tokens})"
        )
    return replace(
        ledger, max_turns=new_turns, step_budget=new_steps, token_budget=new_tokens
    )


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
