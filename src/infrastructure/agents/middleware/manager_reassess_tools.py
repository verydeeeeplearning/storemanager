"""PLAN68 K08-A: 재판단 run 의 도구 호출 미들웨어.

`KernelToolMiddleware` 와 같은 순서(봉투 조립 → 게이트웨이 인가 → 레지스트리 실행)로 도구를
실행한다. 다른 점은 두 가지다. 먼저 실행 결과의 sanitized 투영을 모델에 돌려준다. 재판단은
바뀐 원천을 도구로 읽고 판단해야 하므로, 참조만 돌려주면 모델이 새 사실을 볼 수 없다. 다음으로
모든 호출의 결과(실행, 거절, 실패, 카탈로그 밖)를 기록해 같은 run 의 결과와 함께 저장한다.

🔒 도구는 재판단 입력의 선택지로 제한한다(`limit_to`). 레지스트리가 지원하는 도구라도 선택지에
   없으면 카탈로그 밖 호출로 기록하고 실행하지 않는다. 또한 기록은 결과 행의 상한
   (`MAX_RECORDED_TOOL_CALLS`)에서 멈추고, 그 뒤의 호출은 실행하지 않는다.

🔒 투영은 `ToolExecutionRegistry` 가 `sanitize_model_data` 로 만든 `trusted_projection` 뿐이다.
   원천 행이나 식별자를 새로 읽어 붙이지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage

from src.domain.interfaces.ports.manager_reassessment import (
    MAX_RECORDED_TOOL_CALLS,
    ReassessmentToolCall,
)
from src.infrastructure.agents.middleware.kernel_tools import KernelToolMiddleware


class ManagerReassessToolMiddleware(KernelToolMiddleware):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.calls: list[ReassessmentToolCall] = []
        self._offered: frozenset[str] | None = None

    def limit_to(self, names: Iterable[str]) -> None:
        self._offered = frozenset(names)

    @property
    def tool_names(self) -> frozenset[str]:
        owned = super().tool_names
        return owned if self._offered is None else owned & self._offered

    def _handle(self, request: ToolCallRequest) -> ToolMessage | None:
        call = request.tool_call
        if len(self.calls) >= MAX_RECORDED_TOOL_CALLS:
            return self._message(call, "이 판단의 도구 호출 한도를 넘었습니다.")
        name = str(call.get("name") or "")
        if name not in self.tool_names:
            # 카탈로그 밖 도구는 프레임워크가 오류 ToolMessage 로 거절한다. 여기서는 기록만 한다.
            self.calls.append(ReassessmentToolCall.rejected(name))
            if name in super().tool_names:
                # 선택지에 없는 레지스트리 도구는 프레임워크로 넘기지 않고 여기서 거절한다.
                return self._message(call, "이 판단에서 쓸 수 없는 도구입니다.")
            return None
        envelope = self._envelope(name, call)
        decision = self._gateway.authorize(envelope, self._ctx.policy)
        if decision.kind != "EXECUTE_SYNC":
            self.calls.append(ReassessmentToolCall(name, "denied", None))
            return self._message(call, f"이 호출은 거절됐습니다: {decision.reason}")
        result = self._registry.execute(envelope, self._scope, context=self._ctx, decision=decision)
        reference = getattr(result, "payload_ref", None)
        if not getattr(result, "success", False) or not reference:
            self.calls.append(ReassessmentToolCall(name, "failed", None))
            error = getattr(result, "error", None) or "tool_execution_failed"
            return self._message(call, f"도구 실행이 실패했습니다: {error}")
        self.calls.append(ReassessmentToolCall(name, "executed", str(reference)))
        return self._message(
            call,
            json.dumps(
                {"result_ref": reference, "projection": result.trusted_projection or {}},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
        )


def build_manager_reassess_tool_middleware(**kwargs: Any) -> ManagerReassessToolMiddleware:
    """`build_agent_kernel_tools` 의 middleware_builder 로 주입한다."""
    return ManagerReassessToolMiddleware(**kwargs)
