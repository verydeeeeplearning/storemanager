"""도너 `ExecutorPort`를 Store OS 승인 경계에 결속하는 접합부.

PLAN: PLAN_45 Phase 2 / C1 · PLAN_27 Approval·Outbox Atomicity

**왜 그대로 못 붙이나.** 도너 계약은 `execute(store_id, action, detail) -> 영수증`으로
**동기·직접 집행**이다. Store OS는 외부로 나가는 행동을 직접 하지 않는다 —
승인 기록을 만들고, 점주가 `/v1/approvals`에서 결정하면 그 결정이 run을 재개하고
(`approval_reader` INV-3), 승인↔outbox가 단일 트랜잭션으로 묶인 뒤 워커가 dispatch한다.

따라서 이 어댑터는 **효과를 일으키지 않는다.** 승인 요청을 stage하고 그 참조를 돌려준다.
영수증 자리에 "집행됐다"는 뜻의 값을 넣으면 **모델에게 거짓을 말하는 것**이라,
`approval:{id}` 형태로 *무엇을 기다리는지*를 그대로 돌려준다.

승인이 난 뒤 재개돼 다시 호출되면 outbox job **참조만 조회**한다. enqueue는 하지 않는다 —
점주가 승인한 그 트랜잭션에서 이미 끝났다(`PostgresApprovalProcessor._decide`).

**권위 불변식**: 도너가 넘긴 `store_id`는 **버린다**. 권위는 모델·툴 인자가 아니라 frozen
`RunContext.identity`에서 온다. 도너 `TenantScopeMiddleware`가 이미 컨텍스트로 덮어쓰지만,
여기서 한 번 더 잘라 **중첩 방어**를 만든다(도너 미들웨어가 빠져도 권위는 안 샌다).
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.domain.errors import DomainError, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext

StageApproval = Callable[[str, Any, dict[str, Any]], str]
"""`PostgresApprovalIntentStager.__call__` — (run_id, scope, tool_intent) -> approval_request_id."""

ApprovalStatusReader = Callable[[str, Any], str | None]
"""(approval_request_id, scope) -> approval_requests.status."""

OutboxRefReader = Callable[[str, Any], str | None]
"""`PostgresApprovalOutboxRef` 자리 — 승인에 결속된 outbox job id. **읽기 전용**."""

APPROVAL_RECEIPT_PREFIX = "approval:"
OUTBOX_RECEIPT_PREFIX = "outbox:"
"""승인 후 영수증. "집행됐다"가 아니라 **큐에 올랐다**를 뜻한다 — 실제 발송은 워커가 한다."""


class ApprovalSettlementBroken(DomainError):
    """승인은 났는데 결속된 outbox job이 없다 — 있을 수 없는 상태 (PLAN_45 Phase 3.4 C1).

    `_decide`가 승인 CAS와 outbox insert를 한 트랜잭션에서 하므로 approved면 job이 반드시
    있다. 없다면 그 불변식이 깨진 것이므로 **성공 영수증을 지어내지 않고** 실패시킨다 —
    여기서 대충 넘어가면 모델은 나가지 않은 행동을 나갔다고 믿는다.
    """


_MAX_ACTION_LEN = 200
_MAX_DETAIL_LEN = 4_000


def _bounded(value: object, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidValue(f"execute {name} must be a non-empty string")
    if len(value) > limit:
        raise InvalidValue(f"execute {name} exceeds its bounded input limit")
    return value


@dataclass(frozen=True)
class ApprovalBoundExecutor:
    """승인 없이는 어떤 외부 효과도 만들지 않는 집행 접합부.

    한 run에 하나씩 만든다 — `ctx`가 권위를 들고 있어야 도너 인자를 무시할 수 있다.
    """

    ctx: RunContext
    scope: Any
    stage_approval: StageApproval
    approval_status: ApprovalStatusReader | None = None
    outbox_ref: OutboxRefReader | None = None
    required_approval_role: str = "store_mgr"
    tier: str = "R3"

    def execute(self, store_id: object, action: str, detail: str) -> str:
        """도너 `ExecutorPort.execute` 시그니처. **직접 효과 0**.

        도너 HITL은 승인되면 이 tool을 **실제로 호출한다**(실측: executor 1회). 그때도
        `approval:{id}`만 돌려주면 모델은 아직 대기 중이라고 믿는다 — 실제로는 이미 나갔는데.

        ⚠️ 여기서 enqueue하지 **않는다**(2026-08-14 정정). enqueue는 점주가 `/v1/approvals`를
        누른 그 순간 `PostgresApprovalProcessor._decide`가 승인 CAS·outbox insert·`graph_runs`
        전이와 **같은 트랜잭션**에서 이미 끝냈다. 이 tool이 다시 enqueue하려 들면 승인자
        `Actor`를 들고 있어야 하고, 그게 곧 에이전트가 자기 행동을 승인하는 경로가 된다.

        - 미결 → stage (대기 영수증)
        - 승인 → 이미 결속된 outbox job을 **조회**해 그 참조를 돌려준다
        - 거부 → 거부

        stage는 멱등이다(`idempotency_key = approve:{run_id}`) — 재개 시 같은 action·detail로
        다시 부르면 같은 승인 행이 나온다. 내용이 달라지면 봉투 drift로 거부되므로 승인 후
        payload 바꿔치기는 여기서도 막힌다.

        `store_id` 인자는 시그니처 호환을 위해 받되 **사용하지 않는다**.
        """
        del store_id  # 권위는 frozen identity에서만 온다.
        receipt = self.stage(action=action, detail=detail)
        if self.approval_status is None or self.outbox_ref is None:
            # 정산 경로 미주입 — stage-only(승인 대기)로 남는다. 조립 배선이 갖춰야 한다.
            return receipt
        approval_id = receipt.removeprefix(APPROVAL_RECEIPT_PREFIX)
        status = self.approval_status(approval_id, self.scope)
        if status == "rejected":
            raise PermissionDenied(
                f"approval {approval_id} was rejected — 거부된 행동은 실행하지 않는다"
            )
        if status != "approved":
            return receipt
        outbox_id = self.outbox_ref(approval_id, self.scope)
        if outbox_id is None:
            raise ApprovalSettlementBroken(
                f"approval {approval_id} is approved but has no linked outbox job"
            )
        return f"{OUTBOX_RECEIPT_PREFIX}{outbox_id}"

    def stage(self, *, action: str, detail: str) -> str:
        """집행 의도를 frozen payload로 고정해 승인 요청을 만든다."""
        action = _bounded(action, "action", _MAX_ACTION_LEN)
        detail = _bounded(detail, "detail", _MAX_DETAIL_LEN)

        identity = self.ctx.identity
        run_id = str(identity.run_id)
        payload_hash = hashlib.sha256(f"{run_id}\0{action}\0{detail}".encode()).hexdigest()
        # payload_ref/idempotency_key를 **내용 해시**에 결속한다. action·detail이 한 글자만
        # 달라져도 다른 승인이 되므로, 승인 후 payload를 바꿔치기할 수 없다.
        payload_ref = f"agent-execute:sha256:{payload_hash}"

        intent: dict[str, Any] = {
            "tool_name": "agent_execute",
            # 🔴 **본문을 버리지 않는다** (PLAN_54 C3 Phase 6). 예전에는 action·detail 을
            #    payload_hash 로 접고 텍스트를 흘려보냈다. 그래서 검토함이 점주에게
            #    보여 줄 수 있는 것은 도구 이름(`agent_execute`)과 64자리 16진수뿐이었고,
            #    "무엇을 승인하는가" 에 답할 방법이 없었다.
            # 🔒 요약은 `preview_hash` 안으로 들어간다(stager 가 preview JSON 에 싣는다) —
            #    보여 준 문장과 승인된 payload 가 갈라질 수 없다.
            "action_preview": f"{action} — {detail}",
            "category": "commit",
            "tier": self.tier,
            "preview_ref": f"preview:agent-execute:{payload_hash}",
            "payload_ref": payload_ref,
            "job_type": "agent_execute",
            "outbox_idempotency_key": f"agent-execute:{run_id}:{payload_hash}",
            "required_approval_role": self.required_approval_role,
            "store_id": identity.store_id or "",
            "requester_actor_id": identity.actor_id,
            "auth_type": self._auth_type(),
            "caller_actor_id": identity.actor_id,
            "tool_call_id": self._tool_call_id(payload_hash),
            "idempotency_key": f"agent-execute:{payload_hash}",
        }
        approval_id = self.stage_approval(run_id, self.scope, intent)
        return f"{APPROVAL_RECEIPT_PREFIX}{approval_id}"

    def _auth_type(self) -> str:
        role = str(getattr(self.ctx.identity, "actor_role", "") or "")
        return "platform_service_account" if role == "platform_service_account" else "on_behalf_of"

    def _tool_call_id(self, payload_hash: str) -> str:
        """run + payload에서 결정론적으로 유도 — 같은 의도는 같은 tool_call_id."""
        return str(
            uuid.uuid5(
                uuid.NAMESPACE_URL, f"agent-execute:{self.ctx.identity.run_id}:{payload_hash}"
            )
        )
