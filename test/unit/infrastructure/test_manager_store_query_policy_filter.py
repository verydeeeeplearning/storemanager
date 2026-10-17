"""고정된 테넌트 정책에 매장 조회 도구가 없으면 모델에 도구가 보이지 않는다 (P71-Q87).

기존 테넌트의 `tenant_policies.allowed_tools`에는 새 도구 이름이 없으므로, 보강하기 전까지 이 도구는
조용히 빠진다. 반대로 정책에 있으면 같은 조립에서 모델 요청에 실린다.
"""

from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from test.unit.infrastructure import test_manager_agent_frozen_cap as frozen

TOOL = "manager_store_query"


def _offered_tools(monkeypatch, *, with_tool: bool) -> set[str]:
    names = tuple(n for n in MANAGER_AGENT_TOOL_NAMES if with_tool or n != TOOL)
    monkeypatch.setattr(frozen, "MANAGER_AGENT_TOOL_NAMES", names)
    drive, calls = frozen.composition(
        monkeypatch,
        [
            ("", (frozen.read_skill("read-one"),)),
            ("", (frozen.read_skill("read-two"),)),
            ("상한 뒤 호출되면 안 되는 답변입니다.", ()),
        ],
        frozen_cap=2,
    )
    drive()
    return {tool["function"]["name"] for tool in calls[0]["tools"]}


def test_a_policy_without_the_tool_does_not_offer_it_and_the_run_still_works(monkeypatch):
    assert TOOL not in _offered_tools(monkeypatch, with_tool=False)


def test_a_policy_with_the_tool_offers_it_to_the_model(monkeypatch):
    offered = _offered_tools(monkeypatch, with_tool=True)
    assert TOOL in offered and "manager_document_search" in offered
