"""점주가 "절대 금지" 로 적은 것이 **실행을 막는가** (PLAN_54 C3 Phase 2).

🔴 2026-08-22 실측: 막지 않았다. 위임 정책 화면은 `forbidden_actions` 를 받아 저장하고,
   도메인은 그것을 deny-wins 로 컴파일하고, 정책 provider 는 그 컴파일 결과를 손에 들고
   있었는데 — **`PolicySnapshot` 에 싣지 않았다.** 그래서 실행 게이트웨이는 그 목록을
   본 적이 없다. 소비자를 세어 보면 `allowed_a0_actions`·`forbidden_actions` 를 읽는 곳은
   `manager.py` 의 hq_admin 자기활성화 가드 **한 곳뿐**이었다.

   점주 입장에서 이 결함은 조용하다: 금지 목록을 적으면 화면이 저장했다고 말하고,
   `compiled_diff` 에 "절대 금지" 로 표시까지 되며, 그 뒤로도 그 도구는 계속 실행된다.

🔒 **가드는 `raise` 앞이다.** 이 레포는 *"빨간 게이트가 결함을 가린다"* 를 네 번 겪었다 —
   검사 순서가 뒤면 뒤의 코드는 *실패하는 게 아니라 실행되지 않고*, 잡 결과에서 그 둘이
   구별되지 않는다. 그래서 아래에 **순서 자체를 재는 테스트**를 둔다.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from src.infrastructure.kernel.policy_hook import (
    TOOL_SPECS,
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)
from src.infrastructure.kernel.run_state_store import _decode_policy
from test.builders import make_policy, make_tool_call

_TOOL = "notify_in_app"
_NOTIFY_ARGS = {"target_id": "staff-1", "channel": "in_app", "message_type": "reminder"}


def _call(tool_name: str = _TOOL, **overrides: object):
    spec = TOOL_SPECS[tool_name]
    call = make_tool_call(
        tool_name,
        category=spec.category,
        tier=spec.action_risk_tier,
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
        arguments=dict(_NOTIFY_ARGS),
    )
    return replace(call, **overrides) if overrides else call


def _policy(**overrides: object):
    spec = TOOL_SPECS[_TOOL]
    return make_policy(
        allowed_tools={_TOOL: spec.action_risk_tier.value},
        **overrides,
    )


def test_a_tool_the_owner_did_not_forbid_still_runs() -> None:
    """🔒 양성 대조 — 이것이 없으면 아래 금지 단언은 "원래 안 되던 것" 을 재는 셈이다."""

    decision = StaticToolPolicyGateway().authorize(_call(), _policy())

    assert decision.kind != "DENY", decision.reason


def test_a_forbidden_action_is_denied() -> None:
    decision = StaticToolPolicyGateway().authorize(_call(), _policy(forbidden_actions=(_TOOL,)))

    assert decision.kind == "DENY"
    assert "forbidden by the tenant delegation policy" in decision.reason


def test_the_forbidden_check_runs_before_argument_validation() -> None:
    """🔒 **순서가 곧 보증이다.** 스키마 검사가 먼저면 인자가 멀쩡한 금지 호출은
    검사만 통과해 실행 판정까지 간다. 인자를 일부러 망가뜨려 두 사유 중 **어느 것이
    돌아오는지**로 순서를 잰다 — 뮤테이션 없이도 배치가 고정된다."""

    broken = _call(arguments={"nope": "not-in-schema"})

    decision = StaticToolPolicyGateway().authorize(broken, _policy(forbidden_actions=(_TOOL,)))

    assert decision.kind == "DENY"
    assert "forbidden by the tenant delegation policy" in decision.reason
    assert "schema/sanitizer" not in decision.reason


def test_a_forbidden_call_cannot_be_replayed_with_a_stale_receipt() -> None:
    """🔴 승인 영수증을 들고 다시 오는 경로도 같은 문으로 막힌다.

    `verify_authorization` 은 승인 뒤 재개(resume)가 지나는 자리다. 여기가 열려 있으면
    금지는 *첫 호출만* 막고, 승인 대기열을 거친 호출은 그대로 통과한다.
    """

    gateway = StaticToolPolicyGateway()
    call = _call()
    allowed = _policy()
    decision = gateway.authorize(call, allowed)

    with pytest.raises(ToolPolicyViolation, match="forbidden by the tenant delegation policy"):
        gateway.verify_authorization(call, decision, _policy(forbidden_actions=(_TOOL,)))


def test_the_forbidden_list_survives_a_resume() -> None:
    """🔴 **경로가 둘이다.** 새 run 은 provider 가 만든 스냅샷을 쓰고, 재개는 저장된
    JSON 을 되읽는다. 되읽기가 목록을 잃으면 *"승인 뒤에는 금지가 풀린다"* 가 된다 —
    그리고 그 둘은 필드명이 같아 확신이 똑같이 든다.

    ⚠️ JSON 은 튜플을 모른다. list 로 돌아온 값을 그대로 두면 타입 선언이 거짓말이 되고,
       frozen dataclass 의 해시·동등성이 조용히 달라진다.
    """

    original = _policy(forbidden_actions=(_TOOL,), allowed_a0_actions=("draft_dossier",))
    raw = {
        **original.__dict__,
        "allowed_models": list(original.allowed_models),
        "provider_allowlist": list(original.provider_allowlist),
        "forbidden_actions": list(original.forbidden_actions),
        "allowed_a0_actions": list(original.allowed_a0_actions),
        "allowed_tools": dict(original.allowed_tools),
        "approval_thresholds": dict(original.approval_thresholds),
        "autonomy_limits": dict(original.autonomy_limits),
        "budget_caps": dict(original.budget_caps),
        "trace_retention_policy": dict(original.trace_retention_policy),
    }

    restored = _decode_policy(raw)

    assert restored.forbidden_actions == (_TOOL,)
    assert restored.allowed_a0_actions == ("draft_dossier",)
    assert StaticToolPolicyGateway().authorize(_call(), restored).kind == "DENY"


def test_the_a0_allowlist_is_carried_but_does_not_loosen_the_gate() -> None:
    """🔒 **등재된 공백이다** — `allowed_a0_actions` 는 스냅샷에 실리지만 아직 아무것도
    **열지 않는다.**

    열어 주는 방향은 위험하다: R3 알림을 "점주가 A0 로 허용했다" 는 이유로 동기 실행에
    태우면, 승인 대기열을 우회하는 길이 정책 텍스트 한 줄로 생긴다. 그 판단은 승인
    대기열 생산자(Phase 3·4)가 실물이 된 뒤에 해야 한다.

    ⚠️ 이 테스트가 빨개지면 그때가 그 결정을 내리는 시점이다 — 조용히 통과시키지 마라.
    """

    spec = TOOL_SPECS["notify_send_staff"]
    call = make_tool_call(
        "notify_send_staff",
        category=spec.category,
        tier=spec.action_risk_tier,
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
        arguments=dict(_NOTIFY_ARGS),
    )
    policy = make_policy(
        allowed_tools={"notify_send_staff": spec.action_risk_tier.value},
        allowed_a0_actions=("notify_send_staff",),
    )

    decision = StaticToolPolicyGateway().authorize(call, policy)

    # 승인을 요구하는 판정 그대로다 — A0 목록이 그것을 동기 실행으로 바꾸지 않는다.
    assert decision.kind != "EXECUTE_SYNC", (
        "A0 허용 목록이 승인 게이트를 열었다 — 그 결정은 Phase 3·4 소유다"
    )
