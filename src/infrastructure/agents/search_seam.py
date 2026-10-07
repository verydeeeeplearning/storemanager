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

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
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
    run: Any
    """`PolicyBoundExecutor.execute(call, policy, handler)` 자리 — **하나의 sync 경계**.

    🔒 `authorize` + 별도 `execute` 조합을 쓰지 않는다(2026-08-15 시정). 그 조합은
    `prepare(...).decision`만 꺼내 **frozen canonical bytes를 버리고** 원본으로 실행했고,
    `record_result`가 불리지 않아 외부로 나간 호출의 감사 기록이 남지 않았다.
    `PolicyBoundExecutor`가 prepare → EXECUTE_SYNC 확인 → frozen 인자로 1회 실행 →
    결과 1건 기록을 이미 원자적으로 한다. 그 경계를 재구현하지 않고 통과한다.
    """
    build_call: Any
    """(tool_name, arguments) -> ToolCallEnvelope. 서버소유 봉투 조립을 주입한다."""
    handler: Any
    """frozen 인자를 받아 실제 검색을 수행한다(`Mapping -> ToolResult`)."""

    def search(self, query: str, *, max_results: int = 5) -> Any:
        """도너 `SearchPort.search` 시그니처. **인가를 통과해야만** 실행된다."""
        arguments = {
            "query": self._safe_query(query),
            "max_results": self._bounded_results(max_results),
        }
        call = self.build_call(WEB_SEARCH_TOOL, arguments)

        def bound(prepared_arguments: Any) -> Any:
            """결과를 **이 호출에** 결속한다.

            `PolicyBoundExecutor`는 `result.tool_call_id != prepared.call.tool_call_id`면
            거부한다(결속되지 않은 결과는 어느 호출의 것인지 알 수 없으므로). handler는
            인자만 받으므로 id를 알 방법이 없다 — 결속은 봉투를 만든 이쪽의 몫이다.
            """
            return replace(self.handler(prepared_arguments), tool_call_id=call.tool_call_id)

        result = self.run(call, self.ctx.policy, bound)
        # `trusted_projection`만 돌려준다 — `ToolResult` 계약이 "sanitized, schema-pinned
        # data only; raw remote output stays quarantined by ref"라고 못박는다. 웹 검색
        # 결과는 **신뢰할 수 없는 외부 콘텐츠**라 이 구분이 특히 중요하다.
        return result.trusted_projection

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


def _stable_digest(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class ServerOwnedSearchCall:
    """`PolicyBoundSearch.build_call` 자리 — `(tool_name, arguments) -> ToolCallEnvelope`.

    🔒 **등급·범주를 호출자가 고르지 않는다.** 봉투의 `action_risk_tier`를 게이트가 보고
    인가를 판단하므로, 봉투를 만드는 쪽이 등급을 정하면 게이트는 자기가 검사할 값을
    검사 대상에게서 받는 셈이 된다 — Phase 7이 걷어낸 거짓 권위와 같은 모양이다.
    그래서 canonical 레지스트리(`TOOL_SPECS`)에서만 읽는다.

    삭제된 `notify_boundary.py`(2026-10-07 PLAN_70 에서 제거)가 세운 선례를 따른다 — 거기도
    `tool_registry.resolve`로 spec을 얻어 봉투를 채웠다. 손으로 `category="driver"`를
    적으면 두 번째 출처가 되고, 레지스트리가 바뀔 때 조용히 어긋난다.

    멱등키는 (tenant, run, 도구, 인자)로 만든다. 같은 run 안의 같은 질의는 같은 키여야
    감사·중복 판정이 성립하고, run이 다르면 달라야 멱등이 run 경계를 넘지 않는다.
    """

    ctx: RunContext

    def __call__(self, tool_name: object, arguments: object) -> Any:
        from src.domain.interfaces.ports import ToolCallEnvelope
        from src.infrastructure.kernel.policy_hook import TOOL_SPECS

        if not isinstance(tool_name, str) or not tool_name.strip():
            raise InvalidValue("tool name must be a non-empty string")
        if not isinstance(arguments, Mapping):
            raise InvalidValue(f"tool arguments must be a mapping, got {type(arguments).__name__}")

        spec = TOOL_SPECS.get(tool_name)
        if spec is None:
            raise InvalidValue(
                f"{tool_name!r} is not in the canonical tool registry — "
                "등급을 지어낸 봉투는 게이트를 무의미하게 만든다"
            )

        identity = self.ctx.identity
        args = dict(arguments)
        idempotency_key = ":".join(
            (
                "search",
                str(identity.tenant_id),
                str(identity.run_id),
                tool_name,
                _stable_digest(args)[:32],
            )
        )
        return ToolCallEnvelope(
            tool_call_id=f"search:{_stable_digest([identity.run_id, idempotency_key])[:16]}",
            identity=identity,
            tool_name=spec.name,
            category=spec.category,
            action_risk_tier=spec.action_risk_tier,
            args_schema_ref=spec.args_schema_ref,
            arguments=args,
            idempotency_key=idempotency_key,
            policy_version=self.ctx.policy.policy_version,
            input_schema_hash=spec.input_schema_hash,
        )
