"""서버가 얼려 둔 결정을 **모델 없이** 승인 대기열에 올리는 접합부.

PLAN: PLAN_54 C6 Phase 6 · PLAN_45 Phase 3.5 · PLAN_27 Approval·Outbox Atomicity

## 무엇이 끊겨 있었나 (실측 2026-08-23)

F03 확정 집행의 사슬은 셋인데 가운데가 없었다:

    ① `POST /v1/schedules/drafts/{id}/approval-request`
       → 불변 preparation + `graph_runs` 의 peo01 run                     ✅
    ② `/tick` 이 그 run 을 claim → **결정론 결정** → `approval_requests` 1행  ❌ 여기
    ③ 점주가 승인 → aggregate saga 가 shift 커밋 + 직원 알림               ✅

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

🔒 **권위 경계는 넓어지지 않는다.** resolver 는 run 의 authority 가 `product_preparation`
   이 아니면 `None` 을 돌려준다 — 다른 capability 의 run 은 이 갈래를 아예 지나지 않고,
   그 성질을 `test/unit/agents/test_prepared_decision_seam.py` 의 첫 테스트가 고정한다.

## 효과는 0이다

이 접합부는 밖으로 아무것도 내보내지 않는다. 승인 행을 만들고 `approval:{id}` 를
`payload_ref` 에 실어 돌려줄 뿐이다. 실제 커밋·알림은 점주가 승인한 트랜잭션이 만든
outbox job 을 워커가 처리할 때 일어난다(`PostgresApprovalProcessor._decide`).

🔒 **결속 6종은 다시 만들지 않고 그대로 넘긴다** — `aggregate_steps`·`execute_before`·
   `job_type`·`outbox_idempotency_key`·`payload_ref`·`preview_ref`. 하나라도 여기서
   재계산하면 preparation 이 얼려 둔 것과 갈라지고, 그 어긋남은 승인 시점에야 드러난다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.services.approval_proposal_identity import approval_proposal_identity
from src.infrastructure.runtime.tick import DriveOutcome

_log = logging.getLogger(__name__)

PreparedDecision = Callable[[Any, Any], tuple[Any, dict[str, Any]] | None]
"""`PostgresSchedulePreparedDecisionResolver.__call__`.

(ctx, scope) -> (DecideResult, outbox 결속) 또는 해당 없으면 `None`.
"""

StageApproval = Callable[[str, Any, dict[str, Any]], str]
"""`PostgresApprovalStager.__call__` — (run_id, scope, tool_intent) -> approval_request_id."""

APPROVAL_RECEIPT_PREFIX = "approval:"

#: stager 로 **그대로** 흘려보내는 outbox 결속. 이름을 여기서 바꾸지 않는다.
_BINDING_KEYS = (
    "aggregate_steps",
    "execute_before",
    "job_type",
    "outbox_idempotency_key",
    "payload_ref",
    "preview_ref",
)


@dataclass(frozen=True)
class PreparedDecisionDriver:
    """얼려 둔 결정 하나를 승인 행 하나로 바꾼다. 해당 없으면 `None`."""

    resolve: PreparedDecision
    stage_approval: StageApproval
    #: 매장 단위 집행이 기본이다. 테넌트 전체를 흔드는 행동은 별도 판단이 필요하므로
    #: 기본값을 넓히지 않는다(`build_run_executor` 와 같은 규약).
    required_approval_role: str = "store_mgr"

    def __call__(self, ctx: Any, scope: Any) -> DriveOutcome | None:
        prepared = self.resolve(ctx, scope)
        if prepared is None:
            return None
        decision, binding = prepared
        if decision.blocked:
            # 🔒 정책이 막은 결정은 검토함에 올리지 않는다. 올리면 점주는 이미 거절된 것을
            #    승인 대기로 보고, 누른 뒤에야 실패한다 — 그때 거절 사유는 사라져 있다.
            # 🔴 **사유는 남긴다.** 남기지 않으면 "정책이 막았다" 와 "배선이 안 됐다" 가
            #    바깥에서 똑같이 *"검토함이 비어 있다"* 로 보인다.
            _log.warning(
                "prepared decision denied by tool policy: run=%s reason=%s",
                ctx.identity.run_id,
                getattr(decision.tool_decision, "reason", ""),
            )
            return DriveOutcome(
                done=True,
                event_name="agent.prepared_denied",
                termination_reason="policy_denied",
            )
        call = decision.tool_call
        if call is None:
            raise InvalidValue("prepared decision carries no tool call to stage")
        intent = self._intent(ctx, call, binding, decision.tool_decision)
        approval_id = self.stage_approval(str(ctx.identity.run_id), scope, intent)
        # 🔒 **기다림**이지 완료가 아니다. `done=True` 로 접으면 tick 이 run 을 닫고,
        #    점주가 승인해도 재개할 run 이 남지 않는다.
        return DriveOutcome(
            done=False,
            event_name="agent.prepared_staged",
            payload_ref=f"{APPROVAL_RECEIPT_PREFIX}{approval_id}",
            termination_reason="waiting_approval",
        )

    def _intent(self, ctx: Any, call: Any, binding: dict[str, Any], gate: Any) -> dict[str, Any]:
        preview = binding.get("action_preview")
        if not isinstance(preview, str) or not preview.strip():
            # ⚠️ 요약 없는 승인은 형식이다 — 점주는 도구 이름과 64자리 해시를 보고 누른다.
            #    조용히 비운 채 통과시키면 화면에서 "설명이 없다" 와 구별되지 않는다.
            raise InvalidValue("prepared decision must say what goes out (action_preview)")
        identity = ctx.identity
        intent: dict[str, Any] = {key: binding[key] for key in _BINDING_KEYS}
        contact_keys = ("manager_contact_preview", "manager_contact_semantic_hash")
        if any(key in binding for key in contact_keys):
            if not all(key in binding for key in contact_keys):
                raise InvalidValue(
                    "prepared contact requires both typed public payload and semantic hash"
                )
            # Exact transport only. The real stager still verifies scope/hash and
            # its configured same-transaction current source guard before insert.
            intent.update({key: binding[key] for key in contact_keys})
        intent.update(
            {
                "tool_name": call.tool_name,
                "action_preview": preview,
                "category": call.category,
                "tier": str(call.action_risk_tier),
                # 🔒 승인 역할은 **게이트웨이가 정한 것**을 쓴다. 여기서 다시 정하면 같은
                #    판단이 두 곳에 생기고, 한쪽만 바뀌면 검토 권한이 조용히 갈린다.
                "required_approval_role": (
                    getattr(gate, "required_approval_role", None) or self.required_approval_role
                ),
                "store_id": identity.store_id or "",
                **approval_proposal_identity(
                    actor_id=identity.actor_id,
                    actor_role=identity.actor_role,
                    auth_type=identity.auth_type,
                    caller_actor_id=identity.caller_actor_id,
                ),
                "tool_call_id": call.tool_call_id,
                "idempotency_key": call.idempotency_key,
            }
        )
        return intent
