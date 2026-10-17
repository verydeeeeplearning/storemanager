"""도너 subagent가 부모의 권위를 물려받지 못한다 — Phase 3.4 C4.

PLAN: PLAN_45 Phase 3.4 (C4) · PLAN_27 §5 Task 7 (SubagentRuntimeManifest)

도너 문서가 직접 말한다: "여기 넣은 것이 Analyst가 할 수 있는 전부다." 즉 **도구 목록이
곧 권위 경계**인데, 그 목록을 검사하는 코드가 없었다. 아직 배선되지 않은 지금이 봉인할
때다 — 배선된 뒤에 막으려면 이미 나간 실행을 되돌려야 한다.

실측(2026-08-14, `deepagents==0.7.5`)으로 확인한 **구조적 격리**:

- subagent `create_agent_kwargs` = `system_prompt`·`tools`·`middleware`·`name`·
  `response_format`(+`state_schema`)뿐 → **checkpointer·store가 없다**. 독립 영속 불가.
- `SubAgent` TypedDict에 `subagents` 필드가 **없다** → 자식이 손자를 못 만든다(깊이 ≤ 2).

이건 핀 고정된 의존성이 주는 보장이라 업그레이드가 조용히 깰 수 있다. 그래서 **회귀
센서로 고정**한다 — 여기서 깨지면 격리 전제가 무너진 것이다.

⚠️ 도너 도구 8종(`retrieve_*`·`emit_signal`·`execute`·`draft`)은 **canonical 도구
레지스트리 밖**이다(실측: `web_search`만 등록). 그래서 R-tier·quota·감사가 붙지 않는다.
권위 자체는 접합부(executor_seam·notifier_seam)와 도너 ReviewGate가 잡지만, 레지스트리
편입은 별도 결정 사항이다(PLAN_45 §7).
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import SubagentPolicyError
from src.infrastructure.agents.subagent_authority import (
    EFFECT_BEARING_TOOLS,
    seal_subagent,
)


class _Tool:
    def __init__(self, name: str) -> None:
        self.name = name


def _spec(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "name": "analyst",
        "description": "판정 후보 생성",
        "system_prompt": "…",
        "tools": [_Tool("retrieve_store_profile"), _Tool("retrieve_criteria")],
        "model": "deepseek:deepseek-chat",
    }
    base.update(kw)
    return base


def test_a_read_only_subagent_passes_the_seal() -> None:
    spec = _spec()

    assert seal_subagent(spec)["name"] == "analyst"


@pytest.mark.security
@pytest.mark.parametrize("tool_name", sorted(EFFECT_BEARING_TOOLS))
def test_effect_bearing_tools_are_never_delegated_to_a_subagent(tool_name: str) -> None:
    """🔒 외부효과 도구는 subagent에 내려가지 않는다.

    부모는 승인·outbox 경계를 지고 있다. 자식에게 집행 도구를 주면 그 경계가 자식에게
    복제되는 것이 아니라 **사라진다** — 자식은 승인 stager도 outbox도 모른다.
    """
    with pytest.raises(SubagentPolicyError, match=tool_name):
        seal_subagent(_spec(tools=[_Tool("retrieve_criteria"), _Tool(tool_name)]))


@pytest.mark.security
def test_a_registered_tool_above_r1_is_refused() -> None:
    """🔒 canonical 레지스트리에 있는 도구는 R0/R1까지만 내려간다."""
    with pytest.raises(SubagentPolicyError, match="R2"):
        seal_subagent(_spec(tools=[_Tool("schedule_validate")]))  # domain/R2


def test_a_registered_r1_tool_is_allowed() -> None:
    """대조군 — 등록된 저위험 도구는 통과한다(web_search=R1)."""
    assert seal_subagent(_spec(tools=[_Tool("web_search")]))


@pytest.mark.security
@pytest.mark.parametrize(
    "tool_name",
    [
        "emit_signal",  # notify/R2, 효과 '없음'. 점주에게 알림을 낸다.
        "draft",  # domain/R1, 효과 '없음'. 초안을 만든다.
        "draft_grant_match",  # domain/R2, 효과 '없음'.
        "notify_in_app",  # notify/R2, 효과 '없음'.
        "propose_schedule",  # domain/R2, 효과 '없음'.
    ],
)
def test_a_tool_that_writes_or_notifies_is_refused_even_without_an_external_effect(
    tool_name: str,
) -> None:
    """🔒 하위 에이전트는 조사 전용이다 (0.4 A5, 주 세션 결정 2026-10-08).

    외부 효과 분류(받는 사람 기준)는 '사람 승인이 필요한가'를 정하는 기준이다. 점주에게 가는 앱 안
    알림이나 내부 초안은 승인이 필요 없어 효과가 '없음'이지만, 상태를 바꾸거나 알림을 내므로 하위
    에이전트에게 주지 않는다. 이름을 손으로 더하지 않고 범주·등급 규칙이 막는다.
    """
    from src.infrastructure.agents.external_effects import effect_of

    effect = effect_of(tool_name)
    assert effect is not None
    assert not effect.requires_approval

    with pytest.raises(SubagentPolicyError, match=tool_name):
        seal_subagent(_spec(tools=[_Tool(tool_name)]))


@pytest.mark.security
def test_an_unregistered_tool_is_treated_as_having_an_effect() -> None:
    """🔒 등록부에 없는 이름(런타임 MCP 도구 등)은 효과가 있는 것으로 보고 주지 않는다."""
    with pytest.raises(SubagentPolicyError, match="등록부"):
        seal_subagent(_spec(tools=[_Tool("mcp__vendor__send_message")]))


@pytest.mark.security
def test_the_approval_rule_stands_without_the_tier_and_category_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 읽기 범주이고 R1 이하인 도구라도 등록부가 외부 효과를 선언하면 내려가지 않는다.

    지금 등록부에서는 외부 효과 도구가 모두 등급이나 범주로도 걸러지므로, 이 규칙을 지워도 다른
    시험은 초록이다. 등록부가 읽기 도구에 효과를 더하는 날 이 규칙이 홀로 막아야 한다.
    """
    from src.domain.interfaces.ports import ExternalEffect
    from src.infrastructure.agents import subagent_authority

    assert seal_subagent(_spec(tools=[_Tool("retrieve_criteria")])), "대조군: 지금은 통과한다"
    real = subagent_authority.effect_of
    monkeypatch.setattr(
        subagent_authority,
        "effect_of",
        lambda name: ExternalEffect.SEND if name == "retrieve_criteria" else real(name),
    )

    with pytest.raises(SubagentPolicyError, match="retrieve_criteria"):
        seal_subagent(_spec(tools=[_Tool("retrieve_criteria")]))


_DELEGABLE_TOOLS = frozenset(
    {
        "check_manual_submission",
        "grant_api_fetch",
        "manager_document_search",  # P71-F053: 읽기 전용. 조립은 하위 에이전트에 주지 않는다.
        "manager_grant_context",
        "manager_margin_evidence",
        "manager_schedule_context",
        "manager_store_query",  # P71-Q87: 읽기 전용. 조립은 하위 에이전트에 주지 않는다.
        "memory_query",
        "mcp_search",
        "okf_search",
        "okf_view",
        "retrieve_case_history",
        "retrieve_criteria",
        "retrieve_external_notice",
        "retrieve_owner_operations",
        "retrieve_store_profile",
        "review_labor_calculation",
        "session_search",
        "state_query",
        "web_search",
    }
)


@pytest.mark.security
def test_the_set_of_tools_a_subagent_may_receive_is_exactly_the_read_tools() -> None:
    """🔒 하위 에이전트가 받을 수 있는 도구 전체를 한 번에 고정한다.

    규칙(등록부, 효과 '없음', 등급 R1 이하, 읽기 범주)이 계산한 집합이 아래 표와 같아야 한다.
    새 도구가 등록부에 오르면 이 시험이 빨개져 하위 에이전트에게 줄지를 사람이 정하게 한다.
    규칙을 따라 돌지 않고 표를 따로 적은 것은 규칙 자체가 틀렸을 때 시험도 같이 틀리는 일을
    막기 위해서다.
    """
    from src.infrastructure.agents.external_effects import registered_tool_effects

    accepted: set[str] = set()
    for name in registered_tool_effects():
        try:
            seal_subagent(_spec(tools=[_Tool(name)]))
        except SubagentPolicyError:
            continue
        accepted.add(name)

    assert accepted == _DELEGABLE_TOOLS


@pytest.mark.security
def test_inventory_case_context_stays_with_the_bound_parent() -> None:
    with pytest.raises(SubagentPolicyError, match="parent's current Case"):
        seal_subagent(_spec(tools=[_Tool("manager_inventory_context")]))


@pytest.mark.security
@pytest.mark.parametrize("key", ["checkpointer", "store", "subagents", "runnable"])
def test_authority_carrying_keys_are_refused(key: str) -> None:
    """🔒 격리를 깨는 키가 spec에 실리면 거부한다.

    `deepagents==0.7.5`는 이 키들을 subagent에 넘기지 않는다. 미래 버전이 지원하게 되면
    누군가 무심코 실을 수 있고, 그 순간 자식이 독립 영속·손자 생성을 갖는다.
    """
    with pytest.raises(SubagentPolicyError, match=key):
        seal_subagent(_spec(**{key: object()}))


@pytest.mark.security
def test_a_subagent_without_tools_is_refused() -> None:
    """도구 목록이 없으면 권위 경계를 판정할 수 없다 — 통과시키지 않는다."""
    spec = _spec()
    del spec["tools"]

    with pytest.raises(SubagentPolicyError, match="tools"):
        seal_subagent(spec)


# ─────────────────────────────────────────────────────────────────────────────
# 구조적 격리 회귀 센서 — 핀 고정된 deepagents가 주는 보장을 붙잡아 둔다.
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.security
def test_deepagents_does_not_give_subagents_a_checkpointer_or_store() -> None:
    """🔒 자식은 독립 영속을 갖지 않는다 — 부모 스코프 밖에 상태를 남길 수 없다."""
    import inspect

    from deepagents.middleware import subagents as sa

    source = inspect.getsource(sa)
    start = source.index("create_agent_kwargs: dict[str, Any] = {")
    kwargs_block = source[start : source.index("return create_agent(model, **create_agent_kwargs)")]

    assert "checkpointer" not in kwargs_block
    assert '"store"' not in kwargs_block


@pytest.mark.security
def test_a_subagent_cannot_declare_its_own_subagents() -> None:
    """🔒 손자가 없다 — 깊이는 구조적으로 2를 넘지 못한다(요구 depth≤3 충족)."""
    from deepagents.middleware.subagents import SubAgent

    assert "subagents" not in getattr(SubAgent, "__annotations__", {})


@pytest.mark.security
def test_donor_scope_resolution_aborts_without_a_parent_runtime() -> None:
    """🔒 부모 런타임 없이 호출되면 조용히 넘어가지 않고 중단한다."""
    from src.domain.agents.errors import TenantScopeViolationError
    from src.infrastructure.agents.context import resolve_store_id

    with pytest.raises(TenantScopeViolationError):
        resolve_store_id(None)


# ─────────────────────────────────────────────────────────────────────────────
# 봉인은 조립 지점에 있다 — 호출자가 기억해야 하는 규칙은 언젠가 잊힌다.
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.security
def test_the_analyst_builder_seals_its_own_spec() -> None:
    """🔒 `build_analyst`에 집행 도구를 넘기면 거기서 막힌다.

    ⚠️ 도구 이름을 **상수로** 넘긴다. 예전에는 `_Tool("execute")` 리터럴이었고,
       2026-08-26 에 도구가 `agent_execute` 로 개명되자 이 테스트는 **더 이상 존재하지
       않는 도구**를 넘기며 초록이 됐다 — 미등록 도구는 tier 를 몰라 fail-open 으로
       빠지기 때문이다(`_assert_tool_is_delegable` 의 `spec is None` 가지).
    """
    from src.infrastructure.agents.subagents.analyst import build_analyst
    from src.infrastructure.agents.tools.execute import EXECUTE_TOOL

    with pytest.raises(SubagentPolicyError, match=EXECUTE_TOOL):
        build_analyst(model="deepseek:deepseek-chat", tools=[_Tool(EXECUTE_TOOL)])


@pytest.mark.security
def test_the_searcher_builder_seals_its_own_spec() -> None:
    """🔒 `build_searcher`도 같은 경계를 진다."""
    from src.infrastructure.agents.subagents.searcher import build_searcher

    with pytest.raises(SubagentPolicyError, match="emit_signal"):
        build_searcher(model="deepseek:deepseek-chat", tools=[_Tool("emit_signal")], middleware=[])


def test_the_real_donor_subagents_pass_their_own_seal() -> None:
    """대조군 — 도너가 실제로 쓰는 도구 조합은 봉인을 통과한다.

    통과하지 못하면 봉인이 너무 좁아 도너 엔진을 못 쓰게 만든 것이다.
    """
    from src.infrastructure.agents.config.container import build_container
    from src.infrastructure.agents.subagents.analyst import build_analyst
    from src.infrastructure.agents.subagents.searcher import build_searcher
    from src.infrastructure.agents.tools.search import build_web_search_tool

    container = build_container()

    assert build_analyst(model="deepseek:deepseek-chat", tools=container.retrieval_tools)
    assert build_searcher(
        model="deepseek:deepseek-chat",
        tools=[build_web_search_tool(lambda q, **kw: [])],
        middleware=[],
    )
