"""in-process 도구 실행은 게이트웨이 인가에 결속된다 — 존치 경계 센서.

PLAN: PLAN_27 Tool Gateway syscall 경계 · PLAN_44 Phase 3.2a

**왜 이 파일이 있나.** "outbox 범주(notify·commit·propose)는 in-process로 직접 실행되지
않는다"는 불변식의 가드와 유일한 센서가 둘 다 `infrastructure/runtime/graph_driver.py`
안에만 있었다(`_OUTBOX_DISPATCH_CATEGORIES`·`_supports_direct_execution`).
Phase 1 A6에서 뮤테이션으로 실증했다 — 범주 거부를 제거하고 `unit`+`security`+
`integration` 전체를 돌려도 실패는 그 경계 테스트 1건뿐이었다.

그 파일은 에이전트 층과 함께 제거되므로, 강제를 **존치** `ToolExecutionRegistry`로 옮기고
범주 휴리스틱이 아니라 **게이트웨이 결정**에 결속했다. 어떤 런타임이 오든 인가 없이는
실행되지 않는다.
"""

from __future__ import annotations

import pytest
from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry
from test.builders import make_policy, make_sync_decision, make_tool_call
from test.fakes import FakeTenantScope

_SCOPE = FakeTenantScope("11111111-1111-1111-1111-111111111111")


def _registry() -> ToolExecutionRegistry:
    return ToolExecutionRegistry(None)


@pytest.mark.parametrize(
    "kind",
    ["DENY", "STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL", "DEGRADE"],
)
def test_only_execute_sync_may_reach_an_in_process_adapter(kind: str) -> None:
    """EXECUTE_SYNC이 아닌 모든 결정은 어댑터에 닿기 전에 거부된다."""
    call = make_tool_call("state_query", category="read", tier=ActionRiskTier.R0)

    result = _registry().execute(call, _SCOPE, decision=make_sync_decision(kind=kind))

    assert result.success is False
    assert result.error == "execution_not_authorized"


@pytest.mark.security
def test_enqueue_decision_without_a_receipt_is_not_an_execution() -> None:
    """승인 대기 결정은 실행 인가가 아니다 — receipt 없는 enqueue는 통과 못 한다.

    "enqueue를 실행 성공으로 착각"하는 구멍을 막는 지점이다. 승인 후 집행은
    **서명된 receipt**를 동반해야 하고, 그것을 검증하는 executor가 있는
    `sandbox_execute`로 한정된다.
    """
    enqueue = make_sync_decision(kind="ENQUEUE_OUTBOX_AFTER_APPROVAL", audit_ref=None)

    # receipt 없는 승인 대기 결정 — 어떤 도구도 실행할 수 없다.
    for tool, category, tier in (
        ("state_query", "read", ActionRiskTier.R0),
        ("sandbox_execute", "commit", ActionRiskTier.R3),
    ):
        call = make_tool_call(tool, category=category, tier=tier)
        assert _registry().execute(call, _SCOPE, decision=enqueue).error == (
            "execution_not_authorized"
        )

    # receipt가 있어도 sandbox가 아닌 도구는 여전히 거부된다(위조 검증자가 없다).
    receipted = make_sync_decision(
        kind="ENQUEUE_OUTBOX_AFTER_APPROVAL", audit_ref="tool-auth:v1:signed"
    )
    other = make_tool_call("notify_send", category="notify", tier=ActionRiskTier.R3)
    assert _registry().execute(other, _SCOPE, decision=receipted).error == (
        "execution_not_authorized"
    )


def test_missing_decision_fails_closed() -> None:
    """결정을 넘기지 않은 호출은 실행되지 않는다 — 인가 부재는 허용이 아니다."""
    call = make_tool_call("state_query", category="read", tier=ActionRiskTier.R0)

    result = _registry().execute(call, _SCOPE, decision=None)

    assert result.success is False
    assert result.error == "execution_not_authorized"


@pytest.mark.security
@pytest.mark.parametrize(
    ("tool_name", "category", "tier"),
    [
        ("notify_send", "notify", ActionRiskTier.R3),
        ("schedule_confirm", "commit", ActionRiskTier.R3),
        ("propose_schedule", "propose", ActionRiskTier.R2),
    ],
)
def test_outbox_categories_cannot_be_executed_in_process(
    tool_name: str, category: str, tier: ActionRiskTier
) -> None:
    """게이트웨이가 outbox/interrupt로 보낸 호출은 in-process 실행에 도달할 수 없다.

    범주를 직접 검사하지 않는다. 게이트웨이의 canonical 매핑
    (`propose→STAGE_AND_INTERRUPT`, `commit`·고위험 `notify`→`ENQUEUE_OUTBOX_AFTER_APPROVAL`)이
    EXECUTE_SYNC을 내주지 않으므로 실행이 막힌다 — **인가가 곧 방어선**이다.
    """
    call = make_tool_call(tool_name, category=category, tier=tier)
    decision = StaticToolPolicyGateway().authorize(
        call, make_policy(allowed_tools={tool_name: tier.value})
    )

    assert decision.kind != "EXECUTE_SYNC"

    result = _registry().execute(call, _SCOPE, decision=decision)

    assert result.success is False
    assert result.error == "execution_not_authorized"


def test_authorized_sync_tool_still_reaches_its_handler() -> None:
    """인가된 동기 도구는 정상 통과한다 — 가드가 정상 경로를 막지 않는다."""
    call = make_tool_call("state_query", category="read", tier=ActionRiskTier.R0)

    result = _registry().execute(call, _SCOPE, decision=make_sync_decision())

    # 핸들러에 도달했다는 증거: 인가 거부가 아니라 도구 자체의 판정이 돌아온다.
    assert result.error != "execution_not_authorized"


def test_tenant_scope_is_checked_before_authorization() -> None:
    """교차 테넌트는 인가 여부와 무관하게 먼저 막힌다."""
    call = make_tool_call("state_query", category="read", tier=ActionRiskTier.R0)

    result = _registry().execute(
        call, FakeTenantScope("22222222-2222-2222-2222-222222222222"), decision=make_sync_decision()
    )

    assert result.error == "tenant_scope_mismatch"
