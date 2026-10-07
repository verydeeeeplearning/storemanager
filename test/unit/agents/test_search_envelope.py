"""검색 봉투 빌더 — 등급·범주는 **호출자가 고르지 않는다** (PLAN_46 Phase 6.1).

`PolicyBoundSearch`는 `build_call`(tool_name, arguments) -> `ToolCallEnvelope`를 주입받는다.
그 봉투에 `action_risk_tier`·`category`가 들어가고, `ToolPolicyGateway`가 **그 값을 보고**
인가를 판단한다. 즉 봉투를 만드는 쪽이 등급을 정하면 게이트는 자기가 검사할 값을
검사 대상에게서 받는 셈이 된다 — 이번 세션 Phase 7에서 걷어낸 **거짓 권위**와 같은 모양이다.

그래서 빌더는 canonical 레지스트리(`TOOL_SPECS`)에서만 등급·범주·스키마를 읽는다.
삭제된 `notify_boundary.py`(2026-10-07 PLAN_70 에서 제거)가 세웠던 선례다
(`tool_registry.resolve(tool_name, "")`).

멱등키도 여기서 만든다. 같은 질의를 두 번 물으면 같은 키가 나와야 감사·중복 판정이
성립한다 — 호출자가 매번 새 키를 지어내면 그 판정이 무력해진다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.agents.search_seam import WEB_SEARCH_TOOL, ServerOwnedSearchCall
from src.infrastructure.kernel.policy_hook import TOOL_SPECS


class _Identity:
    tenant_id = "t-1"
    run_id = "run-1"
    trace_id = "trace-1"


class _Policy:
    policy_version = "pv-1"


class _Ctx:
    identity = _Identity()
    policy = _Policy()


def _builder() -> ServerOwnedSearchCall:
    return ServerOwnedSearchCall(ctx=_Ctx())


class TestTierComesFromTheRegistry:
    def test_web_search_tier_matches_the_canonical_spec(self) -> None:
        call = _builder()(WEB_SEARCH_TOOL, {"query": "소상공인 지원금", "max_results": 3})
        assert call.action_risk_tier is TOOL_SPECS[WEB_SEARCH_TOOL].action_risk_tier

    def test_web_search_is_r1(self) -> None:
        """R1이어야 `seal_subagent`(위임 상한 R1)가 searcher에게 이 툴을 줄 수 있다.

        R2로 올리면 검색 subagent가 검색 툴을 못 받아 설계가 성립하지 않는다.
        """
        assert TOOL_SPECS[WEB_SEARCH_TOOL].action_risk_tier is ActionRiskTier.R1

    def test_category_and_schema_ref_come_from_the_spec(self) -> None:
        spec = TOOL_SPECS[WEB_SEARCH_TOOL]
        call = _builder()(WEB_SEARCH_TOOL, {"query": "q", "max_results": 1})
        assert (call.category, call.args_schema_ref) == (spec.category, spec.args_schema_ref)

    def test_unregistered_tool_is_refused(self) -> None:
        """🚨 레지스트리에 없는 이름으로 봉투를 만들 수 없다.

        만들 수 있으면 등급을 지어낼 수 있고, 게이트는 지어낸 값을 검사하게 된다.
        """
        with pytest.raises(InvalidValue, match="canonical"):
            _builder()("search_the_web_but_sneaky", {"query": "q"})


class TestIdentityAndPolicyAreBound:
    def test_identity_is_the_runs_own(self) -> None:
        call = _builder()(WEB_SEARCH_TOOL, {"query": "q"})
        assert call.identity is _Ctx.identity

    def test_policy_version_comes_from_the_frozen_policy(self) -> None:
        call = _builder()(WEB_SEARCH_TOOL, {"query": "q"})
        assert call.policy_version == "pv-1"

    def test_arguments_are_carried_verbatim(self) -> None:
        args = {"query": "야간 영업 신고", "max_results": 2}
        assert dict(_builder()(WEB_SEARCH_TOOL, args).arguments) == args


class TestIdempotency:
    def test_same_query_yields_the_same_key(self) -> None:
        first = _builder()(WEB_SEARCH_TOOL, {"query": "q", "max_results": 2})
        second = _builder()(WEB_SEARCH_TOOL, {"query": "q", "max_results": 2})
        assert first.idempotency_key == second.idempotency_key

    def test_different_query_yields_a_different_key(self) -> None:
        first = _builder()(WEB_SEARCH_TOOL, {"query": "a"})
        second = _builder()(WEB_SEARCH_TOOL, {"query": "b"})
        assert first.idempotency_key != second.idempotency_key

    def test_key_is_scoped_to_the_run(self) -> None:
        """다른 run의 같은 질의가 같은 키를 갖지 않는다 — 멱등이 run을 넘어 새면 안 된다."""

        class _OtherRun(_Ctx):
            identity = type("I", (), {"tenant_id": "t-1", "run_id": "run-2", "trace_id": "x"})()

        mine = _builder()(WEB_SEARCH_TOOL, {"query": "q"})
        theirs = ServerOwnedSearchCall(ctx=_OtherRun())(WEB_SEARCH_TOOL, {"query": "q"})
        assert mine.idempotency_key != theirs.idempotency_key

    def test_tool_call_id_is_bound_to_the_idempotency_key(self) -> None:
        call = _builder()(WEB_SEARCH_TOOL, {"query": "q"})
        assert call.tool_call_id and call.tool_call_id != call.idempotency_key


class TestArgumentsAreNotSilentlyDropped:
    def test_non_mapping_arguments_are_refused(self) -> None:
        with pytest.raises(InvalidValue):
            _builder()(WEB_SEARCH_TOOL, "query=q")  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad", [None, 3])
    def test_non_string_tool_name_is_refused(self, bad: Any) -> None:
        with pytest.raises(InvalidValue):
            _builder()(bad, {"query": "q"})
