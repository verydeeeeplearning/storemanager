"""커널 도구 인가·실행 미들웨어 (PLAN_60 P2.5 · 진단 A5/A6).

모델이 커널 도구를 부르면 여기서 가로채 **봉투를 조립 → 게이트웨이 인가 → 레지스트리
실행** 순으로 처리하고, 결과를 `ToolMessage` 로 돌려준다. `handler` 는 부르지 않는다 —
부르면 스키마 스텁 본문(`RuntimeError`)이 실행된다.

## 🔒 권위는 모델에서 오지 않는다

봉투의 `identity` 와 `policy_version` 은 frozen `RunContext` 에서만 온다. 모델이 준 것은
**인자뿐**이고, 그 인자도 게이트웨이의 스키마·sanitizer 를 통과해야 한다. 도너
`TenantScopeMiddleware` 가 이미 매장을 덮어쓰지만 여기서 한 번 더 자른다 — 중첩 방어다
(`executor_seam` 과 같은 규칙).

## 🔒 결정 종류마다 다른 말을 한다

| 결정 | 무엇을 하나 | 모델에게 |
|---|---|---|
| `EXECUTE_SYNC` | 레지스트리 실행 | 결과 참조 |
| `STAGE_AND_INTERRUPT` | **아무것도 안 한다** | *"실행되지 않았다"* |
| `ENQUEUE_OUTBOX_AFTER_APPROVAL` | **아무것도 안 한다** | *"실행되지 않았다"* |
| `DENY` · `DEGRADE` | 아무것도 안 한다 | 사유 |

⚠️ 이 미들웨어는 승인 행을 만들지 않는다. 승인 행을 만드는 경로는 HITL 인터럽트와
`AgentGraphDriver._stage_pending`이고, 그 경로는 집행 도구(`agent_execute`) 하나에만 연결돼 있다
(PLAN_70 Phase 4.11). 그래서 승인 종류의 결정에 *"승인 요청이 검토함으로 갑니다"* 라고 답하면
**모델에게 거짓을 말하는 것**이다 — 승인 요청도 효과도 없는데 모델이 접수됐다고 믿는다.
사실대로 *"실행되지 않았다"* 고 답한다. `executor_seam` 이 `approval:{id}` 를 돌려주는 것도 같은
이유다. 그리고 사유 없이 침묵하면 모델이 같은 호출을 반복한다
([[permanent-block-vs-transient-failure]] 와 같은 모양이 도구 층에서 일어난다).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from src.domain.interfaces.ports import RunContext, ToolCallEnvelope

_APPROVAL_KINDS = frozenset({"STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL"})

_NOT_EXECUTED_MESSAGE = (
    "이 도구는 이 경로에서 실행되지 않았습니다. 승인 요청도 만들어지지 않았고 "
    "어떤 효과도 일어나지 않았습니다. 실행됐다고 말하거나 결과를 지어내지 마십시오."
)


def _idempotency_key(run_id: str, tool_name: str, arguments: Any) -> str:
    """같은 run 에서 같은 인자의 같은 도구는 한 번이다.

    🔒 `sort_keys` 로 정규화한다 — dict 순서가 달라졌다고 다른 호출이 되면 멱등이 아니다.
    """
    payload = json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)
    digest = hashlib.sha256(f"{run_id}\0{tool_name}\0{payload}".encode()).hexdigest()
    return f"kernel-tool:{digest}"


class KernelToolMiddleware(AgentMiddleware[Any, Any]):
    """커널 도구 호출을 게이트웨이·레지스트리로 돌린다."""

    def __init__(
        self,
        *,
        ctx: RunContext,
        scope: Any,
        registry: Any,
        gateway: Any,
        resolve_spec: Callable[[str], Any],
    ) -> None:
        super().__init__()
        self._ctx = ctx
        self._scope = scope
        self._registry = registry
        self._gateway = gateway
        # 🔒 스펙의 출처는 **registry** 다 — MCP 도구는 `TOOL_SPECS` 에 없다.
        self._resolve_spec = resolve_spec

    @property
    def tool_names(self) -> frozenset[str]:
        """이 미들웨어가 소유하는 도구. **레지스트리가 정본이다.**

        🔒 손으로 적은 목록을 두지 않는다 — MCP·샌드박스가 붙고 떨어지는 판정은
        `supported_tools` 가 이미 한다([[sync-list-cannot-count-itself]]).
        """
        return frozenset(self._registry.supported_tools)

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        owned = self._handle(request)
        return owned if owned is not None else handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        owned = self._handle(request)
        return owned if owned is not None else await handler(request)

    def _handle(self, request: ToolCallRequest) -> ToolMessage | None:
        """이 미들웨어의 도구면 직접 답하고, 아니면 `None` (호출자가 흘려보낸다)."""
        return self.invoke_call(request.tool_call)

    def invoke_call(
        self, call: Mapping[str, Any], *, record_result: bool = False
    ) -> ToolMessage | None:
        """서울 RPC도 동일한 봉투·정책·실행 경로를 사용합니다."""
        name = call.get("name")
        if name not in self.tool_names:
            return None

        envelope = self._envelope(name, call)
        decision = self._gateway.authorize(envelope, self._ctx.policy)

        if decision.kind in _APPROVAL_KINDS:
            return self._message(
                call, f"{_NOT_EXECUTED_MESSAGE} (사유: {decision.reason})", error=True
            )
        if decision.kind != "EXECUTE_SYNC":
            return self._message(call, f"이 호출은 거절됐습니다: {decision.reason}", error=True)

        result = self._registry.execute(envelope, self._scope, context=self._ctx, decision=decision)
        if record_result:
            self._gateway.record_result(envelope, decision, result)
        if not getattr(result, "success", False):
            error = getattr(result, "error", None) or "tool_execution_failed"
            return self._message(call, f"도구 실행이 실패했습니다: {error}", error=True)
        return self._message(call, str(getattr(result, "payload_ref", "") or "ok"))

    def _envelope(self, name: str, call: Mapping[str, Any]) -> ToolCallEnvelope:
        spec = self._resolve_spec(name)
        if spec is None:  # pragma: no cover - 호출자가 이미 걸렀다
            raise RuntimeError(f"kernel tool {name} has no registered spec")
        identity = self._ctx.identity
        arguments = dict(call.get("args") or {})
        return ToolCallEnvelope(
            tool_call_id=str(call.get("id") or "")
            or _idempotency_key(str(identity.run_id), name, arguments),
            identity=identity,
            tool_name=name,
            category=spec.category,
            action_risk_tier=spec.action_risk_tier,
            args_schema_ref=spec.args_schema_ref,
            arguments=arguments,
            idempotency_key=_idempotency_key(str(identity.run_id), name, arguments),
            policy_version=identity.policy_version,
            input_schema_hash=spec.input_schema_hash,
        )

    @staticmethod
    def _message(call: Mapping[str, Any], content: str, *, error: bool = False) -> ToolMessage:
        return ToolMessage(
            content=content,
            tool_call_id=str(call.get("id") or ""),
            name=str(call.get("name") or ""),
            status="error" if error else "success",
        )


def build_kernel_tool_middleware(
    *,
    ctx: RunContext,
    scope: Any,
    registry: Any,
    gateway: Any,
    resolve_spec: Callable[[str], Any],
) -> KernelToolMiddleware:
    """run 스코프 미들웨어를 만든다 — `ctx` 가 run 마다 다르므로 driver 안에서 만든다."""
    return KernelToolMiddleware(
        ctx=ctx, scope=scope, registry=registry, gateway=gateway, resolve_spec=resolve_spec
    )
