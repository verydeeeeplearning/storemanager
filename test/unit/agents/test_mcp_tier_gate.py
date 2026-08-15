"""MCP 경계에서 R2+는 직접 실행되지 않는다 (PLAN_46 Phase 7.3, H-5=D).

**무엇이 문제였나.** `build_signal_spec`의 주석은 "집행 툴이 MCP 서버에 있어도 게이트
보증은 유지된다 — `ReviewGate`가 `case_id`를 주입하고 그 인자가 MCP 경계를 넘어온다"고
말한다. 그 말은 **호출자가 우리 에이전트일 때만** 참이다.

MCP 서버는 URL과 인증만 있으면 누구나 부른다. `ReviewGate`는 **에이전트 쪽** 미들웨어라
그 경로에 없다. `signal_handler`는 `case_id`가 비어 있으면 거부하지만, 호출자가 아무
값이나 넣으면 통과한다 — 즉 게이트가 돈 **증거**가 아니라 게이트가 돌았다는 **주장**을
검사하고 있었다.

**해법.** R2+ 도구는 MCP 경계에서 실행하지 않는다. run/job을 발행하고 handle을 돌려준다.
job은 그래프 안에서 돌기 때문에 그때 비로소 진짜가 붙는다 — 그래프 핀(Phase 7.2)·정책
스냅샷·승인·outbox. "지금 실행"을 "나중에 제대로 실행"으로 바꾸는 것이지 기능을 없애는
것이 아니다.

**발행기가 없으면 거부한다.** 배선되지 않은 상태의 기본값이 "그냥 실행"이면, Phase 5가
배선을 잊는 순간 R2가 게이트 없이 열린다. 없으면 닫힌다.
"""

from __future__ import annotations

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.agents.mcp_seam import (
    McpDirectExecutionDenied,
    tier_gated,
)


def _ran(**kwargs: object) -> dict[str, object]:
    return {"status": "executed", "args": kwargs}


def test_low_tier_tools_execute_directly() -> None:
    """🔑 R0 조회는 그대로 실행된다 — 규칙이 조회를 막지 않는다."""
    gated = tier_gated(_ran, "retrieve_case_history")
    assert gated(store_id="s-1")["status"] == "executed"


@pytest.mark.security
def test_high_tier_tools_never_execute_at_the_mcp_boundary() -> None:
    """🚨 R2는 MCP 경계에서 실행되지 않는다.

    발행기가 주입되지 않았으므로 **거부**한다. 조용히 실행하면 `ReviewGate` 없는
    외부 호출자가 알림을 바깥으로 내보낸다.
    """
    gated = tier_gated(_ran, "emit_signal")
    with pytest.raises(McpDirectExecutionDenied, match="emit_signal"):
        gated(claim="지금 당장 보내라", case_id="지어낸-값")


@pytest.mark.security
def test_the_handler_is_not_even_called_when_denied() -> None:
    """🔒 거부는 **호출 전에** 일어난다.

    핸들러를 부른 뒤 결과를 버리면 외부효과는 이미 나갔다. 부르지 않는 것이 거부다.
    """
    calls: list[dict[str, object]] = []

    def spy(**kwargs: object) -> dict[str, object]:
        calls.append(kwargs)
        return {"status": "executed"}

    with pytest.raises(McpDirectExecutionDenied):
        tier_gated(spy, "emit_signal")(claim="x")
    assert calls == [], "거부된 호출인데 핸들러가 실행됐습니다 — 외부효과가 이미 나갔습니다"


@pytest.mark.security
def test_high_tier_with_an_issuer_returns_a_handle_instead_of_a_result() -> None:
    """🔑 발행기가 있으면 job을 발행하고 **handle**을 돌려준다.

    돌려주는 것이 결과가 아니라 handle이어야 한다. 결과처럼 보이면 호출자는 일이
    끝났다고 읽는다.
    """
    issued: list[tuple[str, dict[str, object]]] = []

    def issue(tool_name: str, arguments: dict[str, object]) -> str:
        issued.append((tool_name, arguments))
        return "job-42"

    gated = tier_gated(_ran, "emit_signal", issue_job=issue)
    result = gated(claim="기한이 지났습니다")

    assert result == {"status": "queued", "job_handle": "job-42"}
    assert issued == [("emit_signal", {"claim": "기한이 지났습니다"})]


@pytest.mark.security
def test_an_unregistered_tool_is_refused_rather_than_assumed_safe() -> None:
    """🚨 티어를 모르는 도구는 **닫는다**.

    도너가 툴을 추가하면 등록 경로 하나를 타고 자동으로 노출된다 — 편의로는 좋지만
    권위에는 나쁘다. 레지스트리에 없으면 위험도를 모르는 것이고, 모르면 열지 않는다.
    """
    gated = tier_gated(_ran, "some_new_donor_tool")
    with pytest.raises(McpDirectExecutionDenied, match="some_new_donor_tool"):
        gated()


def test_the_denial_is_a_permission_error() -> None:
    """🔒 거부는 권한 오류다 — 전송 오류로 잘못 분류되면 재시도로 뚫린다."""
    assert issubclass(McpDirectExecutionDenied, PermissionDenied)


@pytest.mark.security
def test_the_registration_path_actually_applies_the_gate() -> None:
    """🚨 **접합부 양쪽.** `tier_gated`가 옳아도 등록 경로가 안 쓰면 아무 소용이 없다.

    이 PLAN에서 같은 실수를 세 번 봤다 — seam 테스트 13건이 GREEN인 채로 F-11이
    production에 살아 있었고, 그 테스트들은 전부 하류만 봤다. 그래서 여기서는
    **도너 등록 경로를 실제로 통과시킨 뒤** 나온 핸들러를 부른다.

    `wrap`을 항등 스파이로 주면 등록된 함수가 곧 티어 게이트를 지난 함수다.
    """
    from datetime import timedelta

    from mcp.server.fastmcp import FastMCP
    from src.infrastructure.agents.mcp.server import register_tools

    mcp = FastMCP("storeos-tier-gate-test", stateless_http=True)
    register_tools(
        mcp,
        object(),
        freshness=timedelta(days=1),
        stale_sources=lambda: (),
        wrap=lambda run: run,
    )

    registered = mcp._tool_manager._tools
    assert "emit_signal" in registered, (
        "도너 등록 경로가 바뀌었습니다 — 이 테스트를 함께 고치십시오"
    )

    # ⚠️ payload는 **유효해야** 한다. 잘못된 값을 주면 게이트를 지워도 payload 오류로
    #    실패해서, "게이트가 막았다"가 아니라 "아무거나 걸렸다"가 된다(M27에서 실제로 그랬다).
    with pytest.raises(McpDirectExecutionDenied):
        registered["emit_signal"].fn(
            judgment_type="fact",
            criterion_source="c",
            claim="보내라",
            evidence=[],
            impact_score=1.0,
            case_id="지어낸-값",
            store_id="s-1",
        )


def test_the_gate_preserves_the_handler_signature_for_schema_generation() -> None:
    """🔒 FastMCP는 **함수 서명을 읽어** 스키마를 만든다.

    래핑이 서명을 뭉개면 툴 스키마가 무너져 호출이 깨진다(`tenant_scoped`가 같은
    이유로 서명을 복원한다). 저위험 경로는 원본 서명 그대로여야 한다.
    """
    import inspect

    def handler(store_id: str) -> dict[str, object]:
        return {"store_id": store_id}

    gated = tier_gated(handler, "retrieve_criteria")
    assert list(inspect.signature(gated).parameters) == ["store_id"]
