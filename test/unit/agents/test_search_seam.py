"""도너 외부 검색이 도구 정책을 우회하지 못한다 — Phase 2.4 접합 센서.

PLAN: PLAN_45 Phase 2.4 · PLAN_27 Tool Gateway syscall 경계

Tavily는 **신규 외부 도구**다. 질의가 밖으로 나가므로 두 가지를 고정한다:

1. `ToolPolicyGateway` 인가 없이는 **실행에 도달하지 않는다**
2. 매장 식별정보가 담긴 질의는 **나가기 전에** 막힌다(도너 미들웨어와 중첩 방어)
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier, ToolDecision
from src.infrastructure.agents.search_seam import WEB_SEARCH_TOOL, PolicyBoundSearch
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway

from test.builders import make_run_context, make_tool_call


class _Executor:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, Any, Any]] = []

    def __call__(self, call: Any, scope: Any, *, context: Any, decision: Any) -> str:
        self.calls.append((call, decision, context))
        return "hits"


def _seam(
    executor: _Executor,
    *,
    decision: ToolDecision | None = None,
    ctx: Any = None,
) -> PolicyBoundSearch:
    ctx = ctx or make_run_context(allowed_tools={WEB_SEARCH_TOOL: "R1"})
    authorize = (
        (lambda _c, _p: decision) if decision is not None else StaticToolPolicyGateway().authorize
    )
    return PolicyBoundSearch(
        ctx=ctx,
        scope=object(),
        authorize=authorize,
        execute=executor,
        build_call=lambda name, args: make_tool_call(
            name, category="driver", tier=ActionRiskTier.R1, arguments=args
        ),
    )


def test_authorized_search_reaches_the_executor() -> None:
    executor = _Executor()

    assert _seam(executor).search("지원금 공고 최신", max_results=3) == "hits"

    call, decision, _ctx = executor.calls[0]
    assert call.tool_name == WEB_SEARCH_TOOL
    assert decision.kind == "EXECUTE_SYNC"
    assert call.arguments["max_results"] == 3


@pytest.mark.security
@pytest.mark.parametrize(
    "kind",
    ["DENY", "STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL", "DEGRADE"],
)
def test_unauthorized_search_never_reaches_the_executor(kind: str) -> None:
    """🔒 인가가 EXECUTE_SYNC이 아니면 외부로 나가지 않는다."""
    executor = _Executor()
    seam = _seam(executor, decision=ToolDecision(kind=kind, reason="test"))  # type: ignore[arg-type]

    with pytest.raises(InvalidValue, match="not authorized"):
        seam.search("질의")

    assert executor.calls == []


@pytest.mark.security
def test_tool_absent_from_policy_is_denied_by_the_real_gateway() -> None:
    """정책에 없는 도구는 실 게이트웨이가 거부한다 — 접합부가 우회하지 않는다."""
    executor = _Executor()
    ctx = make_run_context(allowed_tools={})  # web_search 미허용

    with pytest.raises(InvalidValue, match="not authorized"):
        _seam(executor, ctx=ctx).search("질의")

    assert executor.calls == []


@pytest.mark.security
@pytest.mark.parametrize(
    "query",
    [
        "우리 매장 사업자번호 123-45-67890 관련 공고",
        "점주 연락처 010-1234-5678 로 오는 지원금",
        "hong@example.com 으로 접수된 건",
    ],
    ids=["biz_no", "phone", "email"],
)
def test_identity_bearing_queries_are_blocked_before_egress(query: str) -> None:
    """🔒 질의는 외부로 나간다 — 식별정보가 실리면 나가기 전에 막는다.

    도너 `QueryMaskingMiddleware`가 1차 방어지만, 그것이 빠져도 새지 않도록 중첩한다.
    """
    executor = _Executor()

    with pytest.raises(InvalidValue, match="identity data"):
        _seam(executor).search(query)

    assert executor.calls == []


@pytest.mark.parametrize(
    "query", ["", "   ", None, 123, "가" * 500], ids=["empty", "blank", "none", "int", "too_long"]
)
def test_malformed_query_fails_closed(query: object) -> None:
    executor = _Executor()

    with pytest.raises(InvalidValue):
        _seam(executor).search(query)  # type: ignore[arg-type]

    assert executor.calls == []


@pytest.mark.parametrize("max_results", [0, -1, "3", True, None])
def test_malformed_max_results_fails_closed(max_results: object) -> None:
    executor = _Executor()

    with pytest.raises(InvalidValue, match="max_results"):
        _seam(executor).search("질의", max_results=max_results)  # type: ignore[arg-type]

    assert executor.calls == []


def test_max_results_is_capped_server_side() -> None:
    """모델이 큰 수를 넣어도 서버 상한을 넘지 못한다."""
    executor = _Executor()

    _seam(executor).search("질의", max_results=9999)

    assert executor.calls[0][0].arguments["max_results"] == 10
