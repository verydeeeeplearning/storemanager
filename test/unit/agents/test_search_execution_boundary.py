"""검색은 **준비된 호출**로 나가고 결과가 감사에 남는다 (PLAN_46 Phase 6.1).

착지 당시 `PolicyBoundSearch`는 `authorize` → `execute`를 따로 불렀다. 그 조합에
구멍이 둘 있었다:

1. **frozen bytes를 버린다.** `authorize`는 `prepare(call, policy).decision`만 꺼낸다.
   `prepare`의 docstring은 "sync handler가 받아도 되는 **정확한 canonical bytes를
   freeze**한다"고 말하는데, 그 freeze된 인자를 쓰지 않고 원본 `call`로 실행했다.
   게이트웨이의 sanitizer가 무엇을 걷어내든 그 결과가 버려진다.

2. **감사 기록이 없다.** `record_result`가 이 경로에서 한 번도 불리지 않았다.
   질의가 밖으로 나가는 것이 이 도구의 고유 위험인데, 나간 기록이 남지 않았다.

`PolicyBoundExecutor.execute(call, policy, handler)`가 이미 두 문제를 다 푼 자리다 —
prepare → EXECUTE_SYNC 확인 → frozen 인자로 handler 1회 → 결과 1건 기록.
접합부는 그 경계를 **재구현하지 않고 통과한다.**
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ToolResult
from src.infrastructure.agents.search_seam import PolicyBoundSearch, ServerOwnedSearchCall


class _Identity:
    tenant_id = "t-1"
    run_id = "run-1"
    trace_id = "trace-1"


class _Policy:
    policy_version = "pv-1"


class _Ctx:
    identity = _Identity()
    policy = _Policy()


def _Result(payload: Any) -> ToolResult:  # noqa: N802
    """실 `ToolResult`를 쓴다 — 접합부가 `replace()`로 호출에 결속하므로 dataclass여야 한다."""
    return ToolResult(tool_call_id="", success=True, trusted_projection={"hits": payload})


class _RecordingBoundary:
    """`PolicyBoundExecutor.execute` 자리. frozen 인자를 handler에 넘긴 것처럼 흉내낸다."""

    def __init__(self, *, frozen: dict[str, Any] | None = None, deny: str | None = None) -> None:
        self.frozen = frozen
        self.deny = deny
        self.calls: list[tuple[Any, Any]] = []
        self.handler_saw: list[dict[str, Any]] = []

    def __call__(self, call: Any, policy: Any, handler: Any) -> Any:
        self.calls.append((call, policy))
        if self.deny:
            raise InvalidValue(self.deny)
        arguments = self.frozen if self.frozen is not None else dict(call.arguments)
        self.handler_saw.append(arguments)
        return handler(arguments)


def _seam(boundary: _RecordingBoundary, hits: Any = ("hit",)) -> PolicyBoundSearch:
    return PolicyBoundSearch(
        ctx=_Ctx(),
        scope=object(),
        run=boundary,
        build_call=ServerOwnedSearchCall(ctx=_Ctx()),
        handler=lambda _args: _Result(hits),
    )


class TestSearchGoesThroughTheBoundary:
    def test_search_calls_the_bounded_executor_exactly_once(self) -> None:
        boundary = _RecordingBoundary()
        _seam(boundary).search("소상공인 지원금", max_results=3)
        assert len(boundary.calls) == 1

    def test_the_boundary_receives_the_frozen_policy(self) -> None:
        boundary = _RecordingBoundary()
        _seam(boundary).search("q")
        assert boundary.calls[0][1] is _Ctx.policy

    def test_the_envelope_carries_the_registry_tier(self) -> None:
        boundary = _RecordingBoundary()
        _seam(boundary).search("q")
        call = boundary.calls[0][0]
        assert call.tool_name == "web_search"
        assert call.action_risk_tier.value == "R1"


class TestFrozenArgumentsReachTheHandler:
    def test_handler_sees_the_prepared_arguments_not_the_originals(self) -> None:
        """🚨 게이트웨이가 걷어낸 결과가 handler에 도달해야 한다.

        원본으로 실행하면 sanitizer가 무엇을 했든 무의미해진다.
        """
        boundary = _RecordingBoundary(frozen={"query": "SANITIZED", "max_results": 3})
        _seam(boundary).search("원본 질의", max_results=3)
        assert boundary.handler_saw == [{"query": "SANITIZED", "max_results": 3}]


class TestDenialStopsTheCall:
    def test_denied_search_does_not_reach_the_handler(self) -> None:
        boundary = _RecordingBoundary(deny="web_search denied by policy")
        with pytest.raises(InvalidValue, match="denied"):
            _seam(boundary).search("q")
        assert boundary.handler_saw == []


class TestInputGuardsStillApply:
    def test_identity_bearing_query_never_reaches_the_boundary(self) -> None:
        # 중첩 방어 — 도너 미들웨어가 빠져도 여기서 막힌다.
        boundary = _RecordingBoundary()
        with pytest.raises(InvalidValue, match="identity"):
            _seam(boundary).search("우리가게 사업자번호 123-45-67890 지원금")
        assert boundary.calls == []

    def test_empty_query_is_refused(self) -> None:
        boundary = _RecordingBoundary()
        with pytest.raises(InvalidValue):
            _seam(boundary).search("   ")
        assert boundary.calls == []

    def test_max_results_is_capped(self) -> None:
        boundary = _RecordingBoundary()
        _seam(boundary).search("q", max_results=999)
        assert boundary.calls[0][0].arguments["max_results"] <= 10
