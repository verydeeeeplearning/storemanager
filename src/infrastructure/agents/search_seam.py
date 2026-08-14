"""도너 `SearchPort`(Tavily)를 Store OS 도구 정책 경계에 결속하는 접합부.

PLAN: PLAN_45 Phase 2.4 · PLAN_27 Tool Gateway syscall 경계

**왜 그대로 못 붙이나.** 도너 `SearchPort.search(query, max_results)`는 포트 뒤에서 바로
외부로 나간다. Store OS에서 외부 도구는 **`ToolPolicyGateway` 인가 없이 실행될 수 없다** —
등급(R0–R4)·quota·감사가 전부 그 경계에 있다.

`web_search`를 canonical 레지스트리에 `driver`/R1로 등록했다(`policy_hook`).
`grant_api_fetch`와 같은 등급이다 — 외부 조회지만 되돌릴 수 없는 부작용은 없다.

**질의가 밖으로 나간다**는 점이 이 도구의 고유 위험이다. 도너 `QueryMaskingMiddleware`가
매장 식별정보를 가리지만, 그 미들웨어가 빠져도 새지 않도록 여기서 **한 번 더** 살균한다
(골격 `sanitize_model_data`). 중첩 방어다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RunContext
from src.domain.services.safe_model_data import (
    contains_sensitive_identity_data,
    sanitize_model_text,
)

WEB_SEARCH_TOOL = "web_search"

_MAX_QUERY_LEN = 400
_MAX_RESULTS_CAP = 10


@dataclass(frozen=True)
class PolicyBoundSearch:
    """인가 없이는 외부 검색이 나가지 않는 검색 접합부."""

    ctx: RunContext
    scope: Any
    authorize: Any
    """`ToolPolicyGateway.authorize(call, policy) -> ToolDecision` 자리."""
    execute: Any
    """인가된 호출을 실제로 수행하는 실행기(`ToolExecutionRegistry.execute` 자리)."""
    build_call: Any
    """(tool_name, arguments) -> ToolCallEnvelope. 서버소유 봉투 조립을 주입한다."""

    def search(self, query: str, *, max_results: int = 5) -> Any:
        """도너 `SearchPort.search` 시그니처. **인가를 통과해야만** 실행된다."""
        arguments = {
            "query": self._safe_query(query),
            "max_results": self._bounded_results(max_results),
        }
        call = self.build_call(WEB_SEARCH_TOOL, arguments)
        decision = self.authorize(call, self.ctx.policy)
        if getattr(decision, "kind", None) != "EXECUTE_SYNC":
            raise InvalidValue(
                f"web_search not authorized ({getattr(decision, 'kind', 'unknown')}) — "
                f"{getattr(decision, 'reason', '')}"
            )
        return self.execute(call, self.scope, context=self.ctx, decision=decision)

    def _safe_query(self, query: object) -> str:
        if not isinstance(query, str) or not query.strip():
            raise InvalidValue("search query must be a non-empty string")
        if len(query) > _MAX_QUERY_LEN:
            raise InvalidValue("search query exceeds its bounded input limit")
        # 도너 미들웨어가 빠져도 식별정보가 밖으로 나가지 않도록 여기서 한 번 더 막는다.
        normalized = sanitize_model_text(query)
        if contains_sensitive_identity_data(normalized):
            raise InvalidValue("search query carries store identity data — 외부 유출 차단")
        return normalized

    @staticmethod
    def _bounded_results(max_results: object) -> int:
        if not isinstance(max_results, int) or isinstance(max_results, bool) or max_results < 1:
            raise InvalidValue("search max_results must be a positive integer")
        return min(max_results, _MAX_RESULTS_CAP)
