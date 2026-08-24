"""서버가 얼려 둔 결정이 **모델 없이** 승인 대기열에 오르는가 (PLAN_54 C6 Phase 6).

## 무엇이 끊겨 있었나 (실측 2026-08-23 · 배선 2026-08-24)

F03 확정 집행의 사슬은 셋인데 가운데가 없었다:

    ① `POST /v1/schedules/drafts/{id}/approval-request`
       → 불변 preparation + `graph_runs` 의 peo01 run                    ✅
    ② `/tick` 이 그 run 을 claim → **결정론 결정** → `approval_requests` 1행  ❌ 여기
    ③ 점주가 승인 → aggregate saga 가 shift 커밋 + 직원 알림              ✅

②를 만드는 코드(`PostgresSchedulePreparedDecisionResolver`)는 실재했지만 **부르는 곳이
production 에 0건**이었다. 소비자였던 `build_capability_driver` 의 `decide` 노드가
PLAN_44 Phase 3 에서 실행 층과 함께 사라졌고, PLAN_45 의 도너 그래프는 결정론 경로를
다시 붙이지 않았다. 증상은 조용했다 — run 은 만들어지고 `runtime_linkage_status` 는
`queued` 로 정직하게 남는데, 검토함은 비어 있고 그 0행은 *"승인할 것이 없다"* 와
구별되지 않는다.

## 왜 지시 매핑이 아니라 결정론인가 (결정 2026-08-24)

peo01 에 지시문을 매핑하면 자유 텍스트 ReAct 가 **확정 집행**을 판단하게 된다. 그 판단은
이미 preparation 에 얼려 `aggregate_payload_hash` 로 결속돼 있으므로 모델이 다시 판단할
대상이 아니고, 다시 판단하면 얼려 둔 것과 갈라질 수 있다.

🔒 이 선택은 **권위 경계를 넓히지 않는다** — resolver 가 `product_preparation` authority 가
   아닌 run 에는 `None` 을 돌려주므로 다른 capability 는 이 갈래를 아예 지나지 않는다.
   그 성질을 첫 테스트가 고정한다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    ActionRiskTier,
    DecideResult,
    TerminationReason,
    ToolCallEnvelope,
    ToolDecision,
)
from src.infrastructure.agents.prepared_decision_seam import PreparedDecisionDriver
from src.infrastructure.kernel.policy_hook import StaticToolRegistry

from test.builders import make_run_context
from test.fakes import FakeTenantScope

_PREPARATION = "6f1d0f4e-6f8c-4e2a-9a4a-4d3f9a1b2c3d"


def _call(ctx: Any) -> ToolCallEnvelope:
    spec = StaticToolRegistry().resolve("schedule_confirm", ctx.capability)
    assert spec is not None, "schedule_confirm 이 peo01 카탈로그에서 사라졌다"
    return ToolCallEnvelope(
        tool_call_id="0f9a2c31-6d4b-4c8e-8a1f-2b7c5d9e0a11",
        identity=ctx.identity,
        tool_name="schedule_confirm",
        category=spec.category,
        action_risk_tier=ActionRiskTier.R3,
        args_schema_ref=spec.args_schema_ref,
        arguments={"preparation_ref": f"schedule-approval:{_PREPARATION}"},
        idempotency_key=f"f03:schedule-confirm:{_PREPARATION}",
        policy_version=ctx.policy.policy_version,
        input_schema_hash=spec.input_schema_hash,
        evidence_refs=("schedule-draft:draft-1:v2",),
    )


def _binding(**overrides: Any) -> dict[str, Any]:
    binding = {
        "aggregate_steps": [{"step_index": 0, "tool_name": "schedule_shift_version_commit"}],
        "execute_before": "2026-07-15T00:00:00+00:00",
        "job_type": "aggregate_saga",
        "outbox_idempotency_key": f"f03:aggregate:{_PREPARATION}",
        "payload_ref": "aggregate-saga:sha256:" + "b" * 64,
        "preview_ref": f"schedule-approval:{_PREPARATION}:sha256:" + "b" * 64,
        "action_preview": "근무표 확정 — schedule-draft:draft-1:v2 · 나가는 것: 근무표 커밋 1건",
    }
    binding.update(overrides)
    return binding


def _decision(ctx: Any, *, blocked: bool = False) -> DecideResult:
    kind = "DENY" if blocked else "ENQUEUE_OUTBOX_AFTER_APPROVAL"
    return DecideResult(
        model_result=None,
        termination_reason=(
            TerminationReason.POLICY_DENIED if blocked else TerminationReason.COMPLETED
        ),
        blocked=blocked,
        tool_call=_call(ctx),
        tool_decision=ToolDecision(kind=kind, reason="test"),
    )


class _Stager:
    """`PostgresApprovalStager` 자리. 🔒 실물처럼 **id 를 돌려주고 부작용은 0** 이다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any, dict[str, Any]]] = []

    def __call__(self, run_id: str, scope: Any, intent: dict[str, Any]) -> str:
        self.calls.append((run_id, scope, intent))
        return "approval-1"


def _driver(resolve: Any, stager: _Stager) -> PreparedDecisionDriver:
    return PreparedDecisionDriver(resolve=resolve, stage_approval=stager)


def test_a_run_without_a_prepared_authority_is_left_to_the_agent_path() -> None:
    """🔒 **권위 경계가 넓어지지 않는다**는 것이 이 배선의 전제다.

    resolver 가 `None` 을 주면 seam 도 `None` 을 줘야 driver 가 원래 경로로 흘려보낸다.
    여기서 무언가를 돌려주면 preparation 이 없는 run 까지 이 갈래를 타게 된다.
    """

    stager = _Stager()
    ctx = make_run_context(capability="mon03")

    assert (
        _driver(lambda _c, _s: None, stager)(ctx, FakeTenantScope(ctx.identity.tenant_id)) is None
    )
    assert stager.calls == [], "preparation 이 없는 run 이 승인 행을 만들었다"


def test_a_prepared_decision_becomes_one_approval_row_and_no_effect() -> None:
    """②가 실제로 행을 만든다 — 그리고 **그것이 전부**다."""

    stager = _Stager()
    ctx = make_run_context(capability="peo01")
    scope = FakeTenantScope(ctx.identity.tenant_id)
    binding = _binding()

    outcome = _driver(lambda _c, _s: (_decision(ctx), binding), stager)(ctx, scope)

    assert len(stager.calls) == 1, "결정론 결정 하나가 승인 행 하나를 만들어야 한다"
    run_id, staged_scope, intent = stager.calls[0]
    assert run_id == str(ctx.identity.run_id)
    assert staged_scope is scope
    # 🔒 outbox 결속 6종을 **그대로** 넘긴다. 하나라도 다시 만들면 얼려 둔 것과 갈라진다.
    for key in (
        "aggregate_steps",
        "execute_before",
        "job_type",
        "outbox_idempotency_key",
        "payload_ref",
        "preview_ref",
    ):
        assert intent[key] == binding[key], f"{key} 가 stager 로 그대로 가지 않았다"
    assert intent["action_preview"] == binding["action_preview"], (
        "무엇이 나가는지가 승인 행에 실리지 않았다 — 검토함이 도구 이름만 보여 준다"
    )
    assert intent["tool_name"] == "schedule_confirm"
    assert intent["required_approval_role"] == "store_mgr"

    # 🔒 결과는 **기다림**이지 완료가 아니다. done=True 로 접으면 tick 이 run 을 닫고
    #    점주가 승인해도 재개할 run 이 없다.
    assert outcome.done is False
    assert outcome.termination_reason == "waiting_approval"
    assert outcome.payload_ref == "approval:approval-1"


def test_a_denied_prepared_decision_never_reaches_the_queue() -> None:
    """🔒 정책이 막은 결정은 승인 행을 만들지 않는다.

    만들면 점주 검토함에 **정책이 이미 거절한 것**이 승인 대기로 뜨고, 점주가 누르면
    그때서야 실패한다 — 거절 사유는 그 시점에 이미 사라져 있다.
    """

    stager = _Stager()
    ctx = make_run_context(capability="peo01")

    outcome = _driver(lambda _c, _s: (_decision(ctx, blocked=True), _binding()), stager)(
        ctx, FakeTenantScope(ctx.identity.tenant_id)
    )

    assert stager.calls == [], "정책이 거절한 결정이 승인 대기열에 올라갔다"
    assert outcome.done is True
    assert outcome.termination_reason == "policy_denied"


def test_a_prepared_decision_that_cannot_say_what_goes_out_is_refused() -> None:
    """⚠️ 요약 없는 승인은 **형식**이다 — 점주는 도구 이름과 64자리 해시를 보고 누른다.

    조용히 비운 채 통과시키면 그 상태가 화면에서 *"설명이 없다"* 와 구별되지 않는다.
    """

    stager = _Stager()
    ctx = make_run_context(capability="peo01")
    binding = _binding()
    binding.pop("action_preview")

    with pytest.raises(InvalidValue):
        _driver(lambda _c, _s: (_decision(ctx), binding), stager)(
            ctx, FakeTenantScope(ctx.identity.tenant_id)
        )

    assert stager.calls == []
