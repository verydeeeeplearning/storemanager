"""도구 경계 관측 — 실행기를 감싸는 데코레이터 (PLAN_51 Phase 5b).

`PolicyBoundExecutor` 본문을 고치지 않는다. 그 클래스는 *"한 경계에서 정본 바이트를 만들고,
한 번 실행하고, 결과를 정확히 한 번 기록한다"* 는 계약을 지키는 곳이고, 거기에 관측을 섞으면
그 계약을 읽기 어려워진다.

## 거부와 실패를 구분한다

| 결과 | span | 왜 |
|---|---|---|
| 정책 거부 | `guardrail.block` **만** | 도구가 발화하지 않았다 — 내면 실행으로 읽힌다 |
| 실행 실패 | `tool.call` → `guardrail.block` | 발화는 있었다 |
| 성공 | `tool.call` | — |

`ACTIVE_TRACE_BASELINE` 이 `policy_deny` 와 `tool_failure` 를 **다른 경로**로 갖고 있으므로
이 구분이 곧 커버리지 판정의 입력이다.

## ref 만 싣는다 (D-7 전제)

`ToolResult.payload_ref` 는 드라이버가 채우고 **자유 문자열이 올 수 있다** — 예전에는
`notify_boundary.py:136`(2026-10-07 PLAN_70 에서 제거)이 `result.detail`(사람이 읽는 실패
문장)을 넣었다. 그래서 경계에서 해싱한다. 발화 쪽 `_safe_ref` 가 한 번 더 걸러 주지만,
D-7("ref 만 남기면 충분")의 전제를 지키는 방법은 **경계에서 먼저 좁히는 것**이다.

## 범위 — tick 경로만

OKF vision 조립은 `tenant_id=""` 이고 `graph_runs` 행이 없다(검토 X-7). run 컨텍스트가 없으니
이 경계를 씌울 수 없다 — 조립 센서가 그 경로까지 요구하면 vision 인입이 깨진다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from src.infrastructure.kernel.policy_hook import ToolPolicyViolation


def _result_ref(value: str | None) -> str | None:
    if value is None:
        return None
    return f"tool-result:sha256:{sha256(value.encode()).hexdigest()}"


@dataclass
class TracingToolExecutor:
    """도구 실행 경계를 감싸 `tool.call`·`guardrail.block` 을 낸다."""

    inner: Any
    tracer: Any
    context_for: Any

    def execute(
        self,
        call: Any,
        policy: Any,
        handler: Callable[[Mapping[str, Any]], Any],
    ) -> Any:
        ctx = self.context_for(call)
        key = getattr(call, "tool_call_id", "unknown")
        try:
            result = self.inner.execute(call, policy, handler)
        except ToolPolicyViolation as exc:
            # 🔒 거부는 발화가 아니다 — `tool.call` 없이 차단만 남긴다. 사유는 닫힌 어휘의
            #    코드만 싣는다. 거부 문장은 도구 이름 같은 값을 담을 수 있어 싣지 않는다.
            self._emit(
                ctx,
                "guardrail.block",
                f"tool:{key}:denied",
                termination_reason=exc.reason_code,
            )
            raise
        except Exception:
            # 실행 중 실패 — 발화는 있었으므로 둘 다 남긴다.
            self._emit(ctx, "tool.call", f"tool:{key}:call")
            self._emit(ctx, "guardrail.block", f"tool:{key}:failed")
            raise
        self._emit(
            ctx,
            "tool.call",
            f"tool:{key}:call",
            payload_ref=_result_ref(getattr(result, "payload_ref", None)),
        )
        if not result.success:
            self._emit(ctx, "guardrail.block", f"tool:{key}:failed")
        return result

    def _emit(self, ctx: Any, event_name: str, logical_key: str, **kwargs: Any) -> None:
        """봉쇄된 발화만 쓴다 — 관측이 도구 실행을 죽이지 않는다(SC-7)."""
        self.tracer.record_guarded(ctx, event_name, logical_key, **kwargs)
